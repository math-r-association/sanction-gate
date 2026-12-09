"""Generate TEST-only packets from gate outcomes and explicit counterfactuals."""
import argparse
from datetime import datetime
import json
import tempfile
from pathlib import Path

from . import amep_statement as amep
from .gate import AUTH, DONE, Gate, require
from .transport import fixture_action

TASK = "task-TEST-record"
CONTEXT = "ctx-TEST"


def invocation_for(task, context, action, kid=amep.TEST_CLIENT, *, attempt=1,
                   logical_task=None, approval_ref=None, t=100):
    logical_task = logical_task or task
    return amep.sign_test({
        "kind": "invocation", "id": f"a2a:{task}:attempt-{attempt}", "actor": "agent:" + kid,
        "authority_ref": "d-TEST:" + logical_task, "approval_ref": approval_ref or "s-TEST:" + task,
        "interpretation_ref": "map-TEST", "t": t, "operation": f"a2a:{logical_task}:record-release",
        "declared": amep.declared(action), "args_digest": amep.sha(action),
        "x-a2a": {"taskId": task, "contextId": context, "attempt": attempt,
                  "messageId": f"msg-TEST-{attempt}"},
    }, kid)


def last_receipt(view):
    receipt = view["artifacts"][0]["parts"][-1]["data"]
    amep.verify_receipt(receipt)
    return receipt


def executed_body(action):
    return {**amep.declared(action), "x-sg-action-digest": amep.sha(action)}


def approval_from(receipt, action):
    require(receipt["basis"] == "synthetic-approval", "missing_sanction_issuance")
    sanction, = receipt["sanctions"]
    return amep.sign_test({
        "kind": "approval", "id": sanction["sanctionRef"], "presence": "host_ui",
        "approver": "steward-TEST", "effect_digest": amep.sha(executed_body(action)),
        "resource_version": str(action["expectedVersion"]),
        "nbf": int(datetime.fromisoformat(sanction["signedAt"].replace("Z", "+00:00")).timestamp()),
        "expiry": int(datetime.fromisoformat(sanction["validUntil"].replace("Z", "+00:00")).timestamp()),
        "x-fixture-only": True,
    }, amep.TEST_STEWARD)


def packet(request, approval, action, *, statement=None, effect=None):
    claims = {"actions": [action["operation"]], "resources": [action["target"]],
              "ceiling": "write_shared", "exp": 1000}
    kid = request["proof"]["kid"]
    return {
        "amep_version": "0.3",
        "mandates": [amep.sign_test({"kind": "mandate", "id": "m-TEST", "principal": "org:TEST",
                                     "subject_agent": "org:TEST", "claims": claims}, amep.TEST_PRINCIPAL)],
        "delegations": [amep.sign_test({"kind": "delegation", "id": request["authority_ref"],
                                       "parent": "m-TEST", "delegate": request["actor"],
                                       "claims": claims}, amep.TEST_PRINCIPAL)],
        "approvals": [approval],
        "interpretations": [amep.sign_test({"kind": "interpretation", "id": "map-TEST",
                                           "source": "curated", "adapter": "TEST-record-release",
                                           "version": "v1"}, kid)],
        "invocations": [request],
        "effects": [effect] if effect else [],
        "call_statements": [statement] if statement else [],
        "revocations": [],
    }


def effect_observation(request, action, t, *, counterfactual=False):
    body = {"kind": "effect", "id": "effect:" + request["id"], "invocation": request["id"],
            "invocation_digest": amep.sha(request), "observed_by": "gate:TEST-gate",
            "assurance": "L3", "executed": {**executed_body(action), "t": t}}
    if counterfactual:
        body["x-fixture-only"] = "counterfactual; not a gate write"
    return amep.sign_test(body, amep.TEST_GATE)


def first_attempt(gate, clock, action, kid):
    gate.propose(action, CONTEXT, TASK)
    issued = last_receipt(gate.approve_fixture(TASK, ttl=900))
    approval = approval_from(issued, action)
    request = invocation_for(TASK, CONTEXT, action, kid)
    clock[0] = 120
    withdrawn = last_receipt(gate.withdraw_fixture(TASK))
    require(withdrawn["outcome"] == "open" and withdrawn["supersedes"] == issued["receiptId"],
            "withdrawal_receipt_not_bound")
    clock[0] = 130
    result = gate.execute(TASK, action, request)
    require(result["status"]["state"] == AUTH and not gate.effects(), "unexpected_gate_outcome")
    return request, approval, result["metadata"][amep.STATEMENTS][request["id"]]


def packets_for(folder):
    clock = [90]
    gate = Gate(Path(folder) / "gate.sqlite", clock=lambda: clock[0])
    action = fixture_action()
    request, s1, statement = first_attempt(gate, clock, action, amep.TEST_CLIENT)
    a2 = packet(request, s1, action, statement=statement)
    a4 = packet(request, s1, action, statement=statement,
                effect=effect_observation(request, action, 140, counterfactual=True))
    require(not gate.effects(), "counterfactual_effect_was_written")

    # The original local task does not accept a second sanction. The existing
    # fresh-task route uses the same logical operation and agent grant in AMEP.
    successor = TASK + "-successor"
    clock[0] = 190
    gate.propose(action, CONTEXT, successor)
    s2 = approval_from(last_receipt(gate.approve_fixture(successor, ttl=600)), action)
    second = invocation_for(successor, CONTEXT, action, attempt=2, logical_task=TASK, t=200)
    clock[0] = 210
    result = gate.execute(successor, action, second)
    effect, = gate.effects()
    receipt = last_receipt(result)
    require(result["status"]["state"] == DONE and effect["task"] == successor
            and receipt["receiptId"] == effect["receipt"] and receipt["basis"] == "effect-committed", "missing_committed_effect")
    actual_action = json.loads(effect["action"])
    a5 = packet(second, s2, action, effect=effect_observation(second, actual_action, clock[0]))

    # AMEP has no approval-withdrawal object at the pinned revision. Construct
    # this evidence-only counterfactual without asking the gate to execute it.
    reused = invocation_for(successor, CONTEXT, action, attempt=2, logical_task=TASK,
                            approval_ref=s1["id"], t=200)
    a6 = packet(reused, s1, action, effect=effect_observation(
        reused, action, 210, counterfactual=True))
    a6["x-fixture"] = "expected-gap: withdrawal of approval cannot be represented"
    require(len(gate.effects()) == 1, "unexpected_effect_count")

    clock[0] = 90
    other = Gate(Path(folder) / "same-operator.sqlite", clock=lambda: clock[0])
    request, approval, statement = first_attempt(other, clock, action, amep.TEST_RUNTIME)
    a3 = packet(request, approval, action, statement=statement)
    return {"a2-withdrawn": a2, "a3-same-operator": a3, "a4-late-receipt": a4,
            "a5-resanctioned": a5, "a6-withdrawn-approval-reused": a6}


def generate(output):
    output.mkdir(parents=True, exist_ok=True)

    def save(name, obj):
        (output / (name + ".json")).write_bytes((json.dumps(obj, indent=2) + "\n").encode())

    save("keys", amep.public_keys())
    with tempfile.TemporaryDirectory() as folder:
        packets = packets_for(folder)
    for name, value in packets.items():
        save(name, value)
    save("sequences", {"note": "Replay steps in order with carried verifier state (AMEP §10.7).",
         "sequences": {
             name: [{"step": "1. sanction withdrawn; attempt closed without effects",
                     "packet": packets["a2-withdrawn"]},
                    {"step": step, "packet": packets[name]}]
             for name, step in (("a5-resanctioned", "2. new sanction under unchanged agent grant"),
                                ("a6-withdrawn-approval-reused", "2. expected-gap: hypothetical reuse"))
         }})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    generate(parser.parse_args().output)
