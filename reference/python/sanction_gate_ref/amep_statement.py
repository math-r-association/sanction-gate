"""Signed evidence for the synthetic gate. All keys in this module are PUBLIC TEST fixtures."""
import hashlib
import re

import rfc8785
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

TEST_GATE = "TEST-gate"
TEST_CLIENT = "TEST-client"
TEST_PRINCIPAL = "TEST-principal"
TEST_RUNTIME = "TEST-gate-runtime"
TEST_STEWARD = "TEST-steward"
TEST_ROLES = {
    TEST_GATE: ("observer", "TEST-gate-org"),
    TEST_CLIENT: ("host", "TEST-client-org"),
    TEST_RUNTIME: ("host", "TEST-gate-org"),
    TEST_PRINCIPAL: ("issuer", "TEST-owner-org"),
    TEST_STEWARD: ("approver", "TEST-steward-org"),
}
# Local transport convention pending a published A2A binding URI.
INVOCATION = "https://mathr.ch/ext/sanction-gate/v1/fixture/amep-invocation"
STATEMENTS = "https://mathr.ch/ext/sanction-gate/v1/fixture/amep-statements"


def TEST_key(kid):
    if kid not in TEST_ROLES:
        raise ValueError("unknown_test_key")
    seed = hashlib.sha256(("PUBLIC-TEST-A2-v1/" + kid).encode()).digest()
    return Ed25519PrivateKey.from_private_bytes(seed)


def public_keys():
    return {kid: {"kid": kid, "alg": "Ed25519", "x": TEST_key(kid).public_key().public_bytes_raw().hex(),
                  "roles": [role], "operator": operator, "clock_skew": 0,
                  **({TEST_PRINCIPAL: {"controller": "org:TEST"},
                      TEST_STEWARD: {"controller": "steward-TEST"}}.get(kid, {}))}
            for kid, (role, operator) in TEST_ROLES.items()}


def sha(value):
    return hashlib.sha256(rfc8785.dumps(value)).hexdigest()


def _input(body):
    return b"AMEP-v0.3\0" + body["kind"].encode("ascii") + b"\0" + rfc8785.dumps(body)


def sign_test(body, kid):
    if "proof" in body:
        raise ValueError("already_signed")
    sig = TEST_key(kid).sign(_input(body)).hex()
    return {**body, "proof": {"kid": kid, "alg": "Ed25519", "v": 2, "sig": sig}}


def sign_receipt(body):
    # Domain-separated local receipt, outside AMEP's object vocabulary.
    data = b"SG-TEST-receipt/1\0" + rfc8785.dumps(body)
    return {**body, "proof": {"kid": TEST_GATE, "alg": "Ed25519",
                              "profile": "SG-TEST-receipt/1",
                              "sig": TEST_key(TEST_GATE).sign(data).hex()}}


def verify_receipt(receipt):
    proof = receipt["proof"]
    if (proof["kid"], proof["alg"], proof["profile"]) != (TEST_GATE, "Ed25519", "SG-TEST-receipt/1"):
        raise ValueError("receipt_proof_profile")
    data = {k: v for k, v in receipt.items() if k != "proof"}
    TEST_key(TEST_GATE).public_key().verify(bytes.fromhex(proof["sig"]),
                                             b"SG-TEST-receipt/1\0" + rfc8785.dumps(data))


def declared(action):
    return {"action": action["operation"], "resource": action["target"], "effect": "write_shared"}


class InvalidInvocation(ValueError):
    """The optional evidence envelope was rejected before a gate action."""


def verify_request(request, task, context, action, message_id=None):
    from cryptography.exceptions import InvalidSignature
    try:
        proof = request["proof"]
        kid = proof["kid"]
        wire = request["x-a2a"]
        attempt = wire["attempt"]
        if not (kid in (TEST_CLIENT, TEST_RUNTIME) and proof["alg"] == "Ed25519"
                and proof["v"] == 2 and request["kind"] == "invocation"
                and request["actor"] == "agent:" + kid and request["declared"] == declared(action)
                and re.fullmatch(r"d-TEST:[A-Za-z0-9_-]+", request["authority_ref"])
                and isinstance(request["approval_ref"], str) and request["approval_ref"]
                and request["interpretation_ref"] == "map-TEST"
                and request["args_digest"] == sha(action) and wire["taskId"] == task
                and wire["contextId"] == context and isinstance(wire["messageId"], str) and wire["messageId"]
                and (message_id is None or wire["messageId"] == message_id)
                and type(attempt) in (float, int) and int(attempt) == attempt and attempt >= 1
                and request["id"] == f"a2a:{task}:attempt-{int(attempt)}"
                and request["operation"] == f'a2a:{request["authority_ref"][7:]}:record-release'
                and re.fullmatch(r"[0-9a-f]{128}", proof["sig"])):
            raise InvalidInvocation("invocation_binding")
        TEST_key(kid).public_key().verify(bytes.fromhex(proof["sig"]),
                                          _input({k: v for k, v in request.items() if k != "proof"}))
    except (KeyError, TypeError, InvalidSignature, OverflowError, ValueError) as exc:
        raise InvalidInvocation("invalid_signed_invocation") from exc


def refused_statement(request, t, state, basis):
    return sign_test({"id": "statement:" + request["id"], "kind": "call_statement",
                      "invocation": request["id"], "invocation_digest": sha(request),
                      "args_digest": request["args_digest"], "observed_by": "gate:TEST-gate",
                      "disposition": "not_executed", "effect_count": 0, "t": t,
                      "x-a2a": {**request["x-a2a"], "status": {"state": state, "reason": basis}}},
                     TEST_GATE)
