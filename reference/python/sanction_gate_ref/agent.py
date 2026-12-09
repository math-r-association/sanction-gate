"""Sanction Gate extension on the official A2A Python SDK (a2a-sdk 1.3.0).

The SDK owns transport, task storage and lifecycle. The Gate owns authority:
sanctions, one-use consumption, append-only receipts and the protected effect.
Approval and withdrawal exist only on the in-process operator fixture; no A2A
message can grant, withdraw or reclassify authority.
"""
import asyncio
import sqlite3

from google.protobuf import struct_pb2
from google.protobuf.json_format import MessageToDict, ParseDict
from starlette.applications import Starlette

from a2a.helpers.proto_helpers import get_data_parts
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore, TaskUpdater
from a2a.types import (AgentCapabilities, AgentCard, AgentExtension, AgentInterface,
                       AgentSkill, Artifact, Message, Part, Role, Task, TaskState,
                       TaskStatus)
from a2a.utils.errors import ExtensionSupportRequiredError, InternalError, InvalidParamsError

from .amep_statement import INVOCATION, InvalidInvocation
from .gate import AUTH, DONE, EXT, FAILED, REJECTED, uid, valid_id

STATES = {AUTH: TaskState.TASK_STATE_AUTH_REQUIRED,
          FAILED: TaskState.TASK_STATE_FAILED,
          DONE: TaskState.TASK_STATE_COMPLETED,
          REJECTED: TaskState.TASK_STATE_REJECTED}


def agent_card(url):
    params = struct_pb2.Struct()
    params.update({"maxClass": "R2", "gatedClasses": ["R2"], "authenticityKinds": ["procedural"]})
    return AgentCard(
        name="Sanction Gate reference agent",
        description="Synthetic sandbox release gate. Fixture only; no human identity claim.",
        version="0.1.0",
        supported_interfaces=[AgentInterface(url=url, protocol_binding="JSONRPC", protocol_version="1.0")],
        capabilities=AgentCapabilities(extensions=[AgentExtension(
            uri=EXT, required=True, description="Bounded human authorisation", params=params)]),
        default_input_modes=["application/json"], default_output_modes=["application/json"],
        skills=[AgentSkill(id="record-release", name="Record synthetic release",
                           description="Transactional local fixture", tags=["sandbox"])])


def parse(message):
    """Exactly one DataPart {operation, action}; anything else is refused."""
    if not valid_id(message.message_id) or len(message.parts) != 1:
        raise InvalidParamsError(message="invalid_message")
    for value in (message.task_id, message.context_id):
        if value and not valid_id(value):
            raise InvalidParamsError(message="invalid_message_identifier")
    data = get_data_parts(message.parts)
    if len(data) != 1 or not isinstance(data[0], dict) or set(data[0]) != {"operation", "action"}:
        raise InvalidParamsError(message="invalid_payload")
    action = data[0]["action"]
    if isinstance(action, dict) and isinstance(action.get("expectedVersion"), float):
        number = action["expectedVersion"]  # protobuf Struct carries numbers as doubles
        if number.is_integer():
            action = dict(action, expectedVersion=int(number))
    return data[0]["operation"], action


def view_context(gate, task):
    try:
        return gate.get(task)["contextId"]
    except ValueError:
        return None


class SanctionGateExecutor(AgentExecutor):
    def __init__(self, gate):
        self.gate = gate

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        if EXT not in context.requested_extensions:
            raise ExtensionSupportRequiredError(message="required_extension_missing")
        try:
            operation, action = parse(context.message)
        except InvalidParamsError:
            await self.fail_task(context, "invalid-request-fail-closed")
            raise
        try:
            current = context.current_task
            if current is not None and current.context_id != view_context(self.gate, context.task_id):
                raise InvalidParamsError(message="task_context_mismatch")
            if operation == "propose" and current is None:
                view = await asyncio.to_thread(self.gate.propose, action,
                                               context.context_id, context.task_id)
            elif operation == "execute" and context.current_task is not None:
                metadata = MessageToDict(context.message).get("metadata", {})
                view = await asyncio.to_thread(self.gate.execute, context.task_id, action,
                                               metadata.get(INVOCATION), message_id=context.message.message_id)
            else:
                raise InvalidParamsError(message="unsupported_operation")
        except InvalidInvocation as error:
            raise InvalidParamsError(message=str(error)) from None
        except ValueError as error:
            await self.fail_task(context, "invalid-request-fail-closed")
            raise InvalidParamsError(message=str(error)) from None
        except InvalidParamsError:
            await self.fail_task(context, "invalid-request-fail-closed")
            raise
        except sqlite3.Error:
            await self.fail_task(context, "authority-error-fail-closed")
            raise InternalError(message="authority_unavailable_no_execution_permission") from None
        await self.publish(context, event_queue, view)

    async def fail_task(self, context, basis):
        """The SDK fails the task on any executor error; keep the gate in step."""
        if context.current_task is not None:
            try:
                await asyncio.to_thread(self.gate.fail_closed, context.task_id, basis)
            except (ValueError, sqlite3.Error):
                pass  # unknown task or authority unavailable: nothing was granted here

    async def publish(self, context, event_queue, view):
        status = view["status"]
        # A continuation message may omit contextId: the task's own context governs.
        ctx = view["contextId"]
        message = Message(message_id=uid(), context_id=ctx, task_id=context.task_id,
                          role=Role.ROLE_AGENT, parts=[Part(text=status["message"]["parts"][0]["text"])])
        message.metadata.update(status["message"]["metadata"])
        if context.current_task is None:
            await event_queue.enqueue_event(Task(id=context.task_id, context_id=ctx,
                                                 status=TaskStatus(state=TaskState.TASK_STATE_SUBMITTED)))
        updater = TaskUpdater(event_queue, context.task_id, ctx)
        receipts = view.get("artifacts", [])
        if receipts:
            parts = []
            for item in receipts[0]["parts"]:
                part = Part()
                part.data.struct_value.update(item["data"])
                part.metadata.update(item["metadata"])
                parts.append(part)
            await updater.add_artifact(parts, artifact_id=receipts[0]["artifactId"],
                                       name="sanction-receipts", append=False, last_chunk=True)
        if view.get("metadata"):
            message.metadata.update(view["metadata"])
        await updater.update_status(STATES[status["state"]], message=message, metadata=view.get("metadata"))

    async def cancel(self, context, event_queue):
        raise InvalidParamsError(message="cancel_not_supported")


class EchoActivatedExtension:
    """Echo A2A-Extensions when the client activated this extension."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        requested = b",".join(v for k, v in scope["headers"] if k == b"a2a-extensions").decode()
        active = EXT in {item.strip() for item in requested.split(",")}

        async def wrapped(event):
            if active and event["type"] == "http.response.start":
                event["headers"] = list(event.get("headers", [])) + [(b"a2a-extensions", EXT.encode())]
            await send(event)
        await self.app(scope, receive, wrapped)


def build_app(gate, url):
    card = agent_card(url)
    handler = DefaultRequestHandler(agent_executor=SanctionGateExecutor(gate),
                                    task_store=InMemoryTaskStore(), agent_card=card)
    routes = create_agent_card_routes(card) + create_jsonrpc_routes(handler, rpc_url="/")
    return EchoActivatedExtension(Starlette(routes=routes))
