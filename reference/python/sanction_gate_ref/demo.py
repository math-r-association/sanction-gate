"""Three scenarios over a2a-sdk JSON-RPC: approved, withdrawn, action mismatch."""
import argparse
import copy
import json
import tempfile
from pathlib import Path

from .gate import AUTH, DONE, GATE, REJECTED, Gate, require
from .transport import LoopbackServer, fixture_action, rpc, send


def demo():
    with tempfile.TemporaryDirectory(prefix="sanction-ref-") as folder:
        gate = Gate(Path(folder) / "authority.sqlite")
        evidence = {"scope": "local synthetic example on a2a-sdk; not human authenticity or conformance",
                    "scenarios": []}
        with LoopbackServer(gate) as server:
            url = server.url
            for scenario in ("approved", "withdrawn", "action-mismatch"):
                before = len(gate.effects())
                action = fixture_action(before)
                pending = send(url, "propose", action)["result"]["task"]
                task = pending["id"]
                require(pending["status"]["state"] == AUTH, "pending_state_wrong")
                require(pending["status"]["message"]["metadata"][GATE]["outcome"] == "pending", "pending_outcome_wrong")
                require(len(gate.effects()) == before, "effect_before_approval")
                gate.approve_fixture(task)
                if scenario == "withdrawn":
                    withdrawn = gate.withdraw_fixture(task)
                    require(withdrawn["status"]["message"]["metadata"][GATE]["outcome"] == "open", "withdrawal_outcome_wrong")
                attempted = copy.deepcopy(action)
                if scenario == "action-mismatch":
                    attempted["target"] = "release-18"
                final = send(url, "execute", attempted, task)["result"]["task"]
                observed = rpc(url, "GetTask", {"id": task})["result"]
                expected = {"approved": (DONE, "admitted", "effect-committed"),
                            "withdrawn": (AUTH, "open", "sanction-withdrawn"),
                            "action-mismatch": (REJECTED, "refused", "action-mismatch-policy-denial")}[scenario]
                for result in (final, observed):
                    meta = result["status"]["message"]["metadata"][GATE]
                    require((result["status"]["state"], meta["outcome"], meta["basis"]) == expected,
                            "scenario_semantics_wrong:" + scenario)
                count = sum(r["task"] == task for r in gate.effects())
                require(count == (1 if scenario == "approved" else 0), "scenario_effect_count_wrong")
                evidence["scenarios"].append({"scenario": scenario, "final": observed, "protected_effects": count})
        evidence["resource_effects"] = len(gate.effects())
        return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path)
    args = parser.parse_args()
    result = demo()
    if args.evidence:
        args.evidence.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps([{"scenario": s["scenario"], "state": s["final"]["status"]["state"],
                       "outcome": s["final"]["status"]["message"]["metadata"][GATE]["outcome"],
                       "protected_effects": s["protected_effects"]} for s in result["scenarios"]], indent=2))


if __name__ == "__main__":
    main()
