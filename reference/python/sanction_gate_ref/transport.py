"""Loopback server and minimal JSON-RPC client helpers for demo and tests."""
import socket
import threading
import time
import uuid

import httpx
import uvicorn

from .agent import build_app
from .gate import EXT


class LoopbackServer:
    def __init__(self, gate):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        self.port = sock.getsockname()[1]
        sock.close()
        self.url = "http://127.0.0.1:%d/" % self.port
        config = uvicorn.Config(build_app(gate, self.url), host="127.0.0.1",
                                port=self.port, log_level="error", lifespan="off")
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def __enter__(self):
        self.thread.start()
        deadline = time.time() + 10
        while not self.server.started:
            if time.time() > deadline:
                raise RuntimeError("server_not_started")
            time.sleep(0.02)
        return self

    def __exit__(self, *exc):
        self.server.should_exit = True
        self.thread.join(10)


def rpc(url, method, params, extensions=EXT):
    headers = {"A2A-Version": "1.0"}
    if extensions:
        headers["A2A-Extensions"] = extensions
    response = httpx.post(url, timeout=10, headers=headers,
                          json={"jsonrpc": "2.0", "id": str(uuid.uuid4()),
                                "method": method, "params": params})
    body = response.json()
    if "result" in body and response.headers.get("A2A-Extensions") != EXT:
        raise RuntimeError("extension_not_echoed")
    return body


def send(url, operation, action, task=None):
    message = {"messageId": str(uuid.uuid4()), "role": "ROLE_USER",
               "parts": [{"data": {"operation": operation, "action": action}}]}
    if task is not None:
        message["taskId"] = task
    return rpc(url, "SendMessage", {"message": message})


def fixture_action(version=0):
    return {"schema": "local-release/1", "operation": "record-release",
            "target": "release-17", "payload": "artifact-sha256:synthetic",
            "tenant": "demo", "environment": "sandbox", "expectedVersion": version}
