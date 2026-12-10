"""Project the A3 fixture onto AMEP 0.3.28 without changing the Gate."""
from argparse import ArgumentParser
from copy import deepcopy
import json
from pathlib import Path

from sanction_gate_ref.amep_statement import TEST_STEWARD, sign_test


DIRECTORY = Path(__file__).resolve().parent
A3 = DIRECTORY.parent


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.write_bytes((json.dumps(value, indent=2) + "\n").encode("utf8"))


def resign(record, **changes):
    body = {k: v for k, v in record.items() if k != "proof"}
    return sign_test({**body, **changes}, record["proof"]["kid"])


def project(packet):
    result = deepcopy(packet)
    root, = result["mandates"]
    approval, = result["approvals"]
    result["mandates"] = [resign(root, approval={"by": [TEST_STEWARD]})]
    result["approvals"] = [resign(approval, issued_at=approval["nbf"], spent_at="execution")]
    return result


def with_withdrawal(packet, *, observed_at):
    result = deepcopy(packet)
    approval, = result["approvals"]
    result["revocations"] = [sign_test({
        "kind": "revocation",
        "id": "withdrawal-TEST-s1",
        "target": approval["id"],
        "t": observed_at,
        "reason": "sanction-withdrawn",
    }, TEST_STEWARD)]
    return result


def generate(output):
    output.mkdir(parents=True, exist_ok=True)
    keys = read(A3 / "keys.json")
    for key in keys.values():
        key["clock_skew"] = 2
    write(output / "keys.json", keys)
    names = ["a2-withdrawn", "a3-same-operator", "a4-late-receipt", "a5-resanctioned",
             "a6-withdrawn-approval-reused"]
    a2, a3, a4, a5, a6 = (project(read(A3 / (name + ".json"))) for name in names)
    # Time 120 is the local TEST withdrawal time in A3. Time 199 is a
    # counterfactual report on the steward clock for a call timed 200.
    a2 = with_withdrawal(a2, observed_at=120)
    a4 = with_withdrawal(a4, observed_at=120)
    a3 = with_withdrawal(a3, observed_at=120)
    a6["x-fixture"] = "counterfactual effect under the original approval; no Gate write"
    ordered = with_withdrawal(a6, observed_at=120)
    ambiguous = with_withdrawal(a6, observed_at=199)
    cases = {"a2-withdrawn": a2, "a3-same-operator": a3, "a4-late-receipt": a4,
             "a5-resanctioned": a5, "a6-unrecorded-withdrawal": a6, "a6-ordered": ordered,
             "a6-ordering-unknown": ambiguous}
    for name, packet in cases.items():
        write(output / (name + ".json"), packet)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("output", nargs="?", type=Path, default=DIRECTORY)
    generate(parser.parse_args().output)
