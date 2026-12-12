"""Generate and replay A5 with the pinned AMEP linkage checker, offline."""
from argparse import ArgumentParser
from copy import deepcopy
from hashlib import sha1
from importlib.util import module_from_spec, spec_from_file_location
from itertools import count
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import NAMESPACE_URL, uuid5

from cryptography.exceptions import InvalidSignature

from sanction_gate_ref import amep_statement as sg
from sanction_gate_ref.gate import AUTH, Gate, require
from sanction_gate_ref.transport import fixture_action


HERE = Path(__file__).resolve().parent
CHECKER_BLOB = "f9e1dc23c1243a992b523fab4931926b90d8d466"
URI = "https://example.org/TEST/a5/"
MEMBER = "x-sg-withdrawal-receipt"


def last_receipt(view):
    return view["artifacts"][0]["parts"][-1]["data"]


def generate(directory):
    clock = [100]
    serial = count()
    action = fixture_action()
    with TemporaryDirectory() as temp:
        gate = Gate(Path(temp) / "test.sqlite", clock=lambda: clock[0])
        with patch("sanction_gate_ref.gate.uid",
                   side_effect=lambda: str(uuid5(NAMESPACE_URL, f"sg-a5-TEST/{next(serial)}"))):
            gate.propose(action, "ctx-TEST", "task-TEST-record")
            issuance = last_receipt(gate.approve_fixture("task-TEST-record", ttl=900))
            clock[0] = 120
            withdrawn_view = gate.withdraw_fixture("task-TEST-record")
            withdrawal = last_receipt(withdrawn_view)
            clock[0] = 190
            gate.propose(action, "ctx-TEST", "task-TEST-record-successor")
            reissuance = last_receipt(gate.approve_fixture("task-TEST-record-successor", ttl=600))
        require(withdrawn_view["status"]["state"] == AUTH and not gate.effects(), "unexpected TEST effect")
    directory.mkdir(parents=True, exist_ok=True)
    for name, receipt in {"issuance": issuance, "withdrawal": withdrawal, "reissuance": reissuance}.items():
        (directory / f"{name}.json").write_bytes(sg.rfc8785.dumps(receipt))


def signed_ref(target, receipt=None):
    body = {"kind": "revocation", "id": "withdrawal-TEST-s1",
            "target": target, "t": 120, "reason": "sanction-withdrawn"}
    if receipt is not None:
        body[MEMBER] = {"uri": URI + "withdrawal.json", "sha256": sg.sha(receipt)}
    return sg.sign_test(body, sg.TEST_STEWARD)


def corrupt_signature(receipt):
    copy = deepcopy(receipt)
    sig = copy["proof"]["sig"]
    copy["proof"]["sig"] = ("1" if sig[0] == "0" else "0") + sig[1:]
    before, after = sg.rfc8785.dumps(receipt), sg.rfc8785.dumps(copy)
    require(len(before) == len(after) and sum(a != b for a, b in zip(before, after)) == 1,
            "expected exactly one changed byte")
    return copy


def signature_ok(receipt):
    try:
        sg.verify_receipt(receipt)
    except InvalidSignature:
        return False
    return True


def projection(receipt, receipt_id, *, supersedes=None):
    body = {k: v for k, v in receipt.items() if k != "proof"}
    body.update(receiptId=receipt_id, proposal_hash=receipt["proposalHash"],
                sanction_id=receipt["sanctions"][0]["sanctionRef"])
    if supersedes is not None:
        body.update(basis="withdrawn", supersedes=supersedes, prevReceipt=supersedes)
    return sg.sign_receipt(body)


def test_inputs(receipts):
    issued, withdrawn, reissued = (receipts[name] for name in ("issuance", "withdrawal", "reissuance"))
    sanction_id = issued["sanctions"][0]["sanctionRef"]
    new_id = reissued["sanctions"][0]["sanctionRef"]
    require(issued["proposalHash"] == withdrawn["proposalHash"] == reissued["proposalHash"],
            "not the same proposal")
    require(withdrawn["supersedes"] == issued["receiptId"] and withdrawn["outcome"] == "open",
            "invalid native withdrawal")
    require(withdrawn["sanctions"][0]["sanctionRef"] == sanction_id and new_id != sanction_id
            and reissued["outcome"] == "admitted" and reissued["taskId"] != issued["taskId"],
            "invalid fresh sanction on successor")
    mapping = {sanction_id: {"sanction_id": sanction_id, "proposal_hash": issued["proposalHash"]}}
    reference = signed_ref(sanction_id, withdrawn)
    reference_uri = reference[MEMBER]["uri"]
    issuer_id = issued["receiptId"]
    corrupt = corrupt_signature(withdrawn)
    require(not signature_ok(corrupt) and sg.sha(corrupt) != sg.sha(withdrawn),
            "tampering must change whole JCS and invalidate signature")
    compatible_issued = projection(issued, "urn:TEST:a5:projected-issuance")
    projected_id = compatible_issued["receiptId"]
    compatible = projection(withdrawn, "urn:TEST:a5:projected-withdrawal", supersedes=projected_id)
    test_ref = signed_ref(sanction_id, compatible)
    bad_issued = corrupt_signature(compatible_issued)
    require(signature_ok(compatible) and signature_ok(compatible_issued) and not signature_ok(bad_issued),
            "signature controls did not distinguish valid from corrupted issuance")
    return mapping, {
        "native_matching": (reference, {reference_uri: withdrawn, issuer_id: issued}, signature_ok(withdrawn)),
        "native_one_byte": (reference, {reference_uri: corrupt, issuer_id: issued}, signature_ok(corrupt)),
        "native_uri_unavailable": (reference, {issuer_id: issued}, None),
        "native_no_reference": (signed_ref(sanction_id), {issuer_id: issued}, None),
        "native_issuance_missing": (reference, {reference_uri: withdrawn}, signature_ok(withdrawn)),
        "native_reissuance_as_withdrawal": (signed_ref(sanction_id, reissued),
                                            {reference_uri: reissued, issuer_id: issued}, signature_ok(reissued)),
        "control_compatible_schema": (test_ref, {reference_uri: compatible, projected_id: compatible_issued},
                                      signature_ok(compatible)),
        "control_signature_not_checked": (test_ref, {reference_uri: compatible, projected_id: compatible_issued}, None),
        "control_issuance_signature_invalid": (test_ref, {reference_uri: compatible, projected_id: bad_issued},
                                               signature_ok(compatible)),
    }


def signed_ref_proof_ok(record):
    body = {k: v for k, v in record.items() if k != "proof"}
    proof = record["proof"]
    require(proof["kid"] == sg.TEST_STEWARD and proof["alg"] == "Ed25519" and proof["v"] == 2,
            "not the TEST steward fixture")
    sg.TEST_key(sg.TEST_STEWARD).public_key().verify(bytes.fromhex(proof["sig"]),
                                                  b"AMEP-v0.3\0revocation\0" + sg.rfc8785.dumps(body))


def replay(checker_path, fixtures):
    raw = checker_path.read_bytes()
    blob = sha1(f"blob {len(raw)}\0".encode("ascii") + raw).hexdigest()
    require(blob == CHECKER_BLOB, "AMEP checker differs from the pinned PR")
    spec = spec_from_file_location("amep_pr166", checker_path)
    amep = module_from_spec(spec)
    spec.loader.exec_module(amep)
    receipts = {}
    for name in ("issuance", "withdrawal", "reissuance"):
        raw = (fixtures / f"{name}.json").read_bytes()
        receipt = json.loads(raw)
        require(receipt["fixtureOnly"] and receipt["proof"]["kid"] == sg.TEST_GATE
                and signature_ok(receipt), f"SG verification failed: {name}")
        digest = sg.sha(receipt)
        require(raw == sg.rfc8785.dumps(receipt) == amep.canon(receipt)
                and digest == amep.jcs_sha256(receipt), f"JCS or digest mismatch: {name}")
        receipts[name] = receipt
        fields = (receipt["outcome"], receipt["basis"], receipt["sanctions"][0]["sanctionRef"])
        print(f"SG {name}: TEST-gate Ed25519=ok whole-JCS sha256={digest} {' '.join(fields)}")
    mapping, cases = test_inputs(receipts)
    expected = dict(re.findall(r"^\| `(\w+)` \| .*? \| `(\w+)`", (HERE / "EXPECTED.md").read_text(
        encoding="utf-8"), re.M))
    require(expected.keys() == cases.keys(), "preregistered and actual case names differ")
    passed = 0
    for name, (record, resolved, proof_ok) in cases.items():
        signed_ref_proof_ok(record)
        actual = amep.link(record, mapping, resolved, proof_ok)
        match = actual["linkage"] == expected[name]
        passed += match
        print(f"{'ok' if match else 'FAIL'} {name}: {actual['linkage']} | {actual['why']}")
    print(f"{passed}/{len(cases)} A5 cases matched the preregistered PR behaviour")
    print("The TEST AMEP revocation envelope signatures verified; no AMEP core verdict was run.")
    return 0 if passed == len(cases) else 1


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("checker", type=Path)
    parser.add_argument("--fixtures", type=Path, default=HERE / "fixtures")
    parser.add_argument("--generate", action="store_true")
    args = parser.parse_args()
    if args.generate:
        generate(args.fixtures)
    return replay(args.checker, args.fixtures)


if __name__ == "__main__":
    raise SystemExit(main())
