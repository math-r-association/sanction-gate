# Sanction Gate: reference implementation on a2a-sdk

This reference uses a2a-sdk 1.3.0. Run the original and signed-evidence tests with unittest discovery.
The old reference v0 name `grant` means a steward sanction, not an AMEP agent grant.
Licence: Apache License 2.0 (see LICENSE).

This package implements the Sanction Gate A2A extension
(`https://mathr.ch/ext/sanction-gate/v1`) on the official A2A Python SDK.
It is a port of the stdlib-only local example in `../a2a-example`, which used a
hand-written subset of A2A JSON-RPC. The gate semantics are unchanged; transport,
task storage and task lifecycle now belong to the SDK.

## Run

```
python -m venv .venv
.venv\Scripts\activate          # Windows; on Linux/macOS: source .venv/bin/activate
pip install -e .
python -m sanction_gate_ref.demo --evidence run-evidence.json
python -m unittest -v tests.test_reference
```

## What it shows

| Scenario | A2A task state | Gate outcome | Protected effects |
| --- | --- | --- | --- |
| Approved exact action | TASK_STATE_COMPLETED | admitted | 1 |
| Approval withdrawn before execution | TASK_STATE_AUTH_REQUIRED | open | 0 |
| Target changed after approval | TASK_STATE_REJECTED | refused (policy denial) | 0 |

The agent card declares the extension as `required`. A request without the
extension in `A2A-Extensions` is refused with `ExtensionSupportRequiredError`
(-32008) before any gate task exists, and the server echoes the activated
extension in the response header.

Approval and withdrawal exist only on the in-process operator fixture. No A2A
message can grant, withdraw or reclassify authority. A sanction binds the exact
action (schema, operation, target, payload, tenant, environment, expected
resource version); any change after approval is refused. Execution, one-use
consumption, its receipt and the protected effect commit in one SQLite
transaction. Receipts are append-only.

## Layout

| File | Role |
| --- | --- |
| `sanction_gate_ref/gate.py` | Authority: sanctions, receipts, protected resource. Transport-independent. |
| `sanction_gate_ref/agent.py` | `AgentExecutor`, agent card, routes, extension echo middleware. |
| `sanction_gate_ref/transport.py` | Loopback server and minimal JSON-RPC client for demo and tests. |
| `sanction_gate_ref/demo.py` | Three scenarios end to end. |
| `tests/test_reference.py` | 15 ported tests plus one new test. |

## Differences from the stdlib example

1. **Failed requests end the task.** The SDK moves a task to
   `TASK_STATE_FAILED` when the executor raises. A malformed execute request, or
   an authority error during execution, therefore ends the task. To stay in step,
   the gate voids the task's sanction and records one refusal receipt
   (`invalid-request-fail-closed` or `authority-error-fail-closed`). The failed
   effect transaction still rolls back completely. A new proposal is needed.
   The stdlib example kept the task retryable.
2. **Empty identifiers mean absent.** In protobuf JSON an empty string or null
   `taskId`/`contextId` is treated as absent, so such a propose request is a new
   proposal (pending, no effect). Other malformed identifiers are refused.
3. **Concurrent execution is coalesced.** The SDK may deliver one result to
   several concurrent callers on the same task. The invariant tested is exactly
   one protected effect and one `effect-committed` receipt.
4. Numbers inside DataParts travel as protobuf doubles; `expectedVersion` is
   converted back to an integer only when it is integral.

## Limits

The operator confirmation is synthetic and marked `fixtureOnly`. There is no
natural-person identity, no cryptographic steward signature, no caller
authentication or tenant isolation, and no durable receipt delivery
(`dispatchedAt`/`receivedAt` stay null). The SDK task store is in memory; the
gate database is the authority. Hash canonicalisation is a restricted ASCII
compact sorted encoding, not general RFC 8785. Only sandbox record-release
actions are accepted, gated at class R2 by server policy. This is not a
conformance claim and implies no adoption by the A2A project.

Specification: https://mathr.ch/spec/sanction-gate/v0.3 (CC BY 4.0).
Extension binding: https://mathr.ch/ext/sanction-gate/v1 (Apache 2.0).


## Signed AMEP interoperability fixtures

New SQLite receipts carry a deterministic TEST Ed25519 signature. Older stored
receipts retain their original bytes and signatures. Signed invocations identify
a specific attempt and include the local sanction reference. See the
[packets, keys and commands](interop/amep/README.md) for the AMEP projection,
the resanctioned sequence and the expected gap for withdrawal.
