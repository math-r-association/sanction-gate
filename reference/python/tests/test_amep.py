from contextlib import closing
import copy
import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cryptography.exceptions import InvalidSignature

from sanction_gate_ref import amep_statement as amep
from sanction_gate_ref.gate import Gate
from sanction_gate_ref.interop_fixture import generate, invocation_for
from sanction_gate_ref.transport import LoopbackServer, fixture_action, rpc, send


class SignedEvidenceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "state.sqlite"
        self.now = 100
        self.gate = Gate(self.db, clock=lambda: self.now)
        self.action = fixture_action()

    def task(self):
        task = self.gate.propose(self.action)
        self.gate.approve_fixture(task["id"], ttl=60)
        return task, invocation_for(task["id"], task["contextId"], self.action)

    def test_receipt_domains_and_tamper(self):
        for outcome in ("admitted", "refused", "open", "lapsed"):
            with self.subTest(outcome=outcome):
                task, _ = self.task()
                ident = task["id"]
                if outcome == "refused":
                    self.gate.execute(ident, {**self.action, "target": "other"})
                if outcome == "open":
                    self.gate.withdraw_fixture(ident)
                if outcome == "lapsed":
                    self.now += 70
                    self.gate.execute(ident, self.action)
                receipt = self.gate.get(ident)["artifacts"][0]["parts"][-1]["data"]
                self.assertEqual(receipt["outcome"], outcome)
                amep.verify_receipt(receipt)
                with self.assertRaises(InvalidSignature):
                    amep.verify_receipt({**receipt, "basis": "changed"})

    def test_atomic_replay_and_binding(self):
        task, inv = self.task()
        ident = task["id"]
        self.gate.withdraw_fixture(ident)
        with ThreadPoolExecutor(max_workers=2) as workers:
            views = list(workers.map(lambda _: self.gate.execute(ident, self.action, inv), range(2)))
        self.assertEqual(views[0]["metadata"], views[1]["metadata"])
        statement = views[0]["metadata"][amep.STATEMENTS][inv["id"]]
        self.assertEqual(statement["invocation_digest"], amep.sha(inv))
        self.assertEqual(statement["effect_count"], 0)
        self.assertEqual(len(views[0]["artifacts"][0]["parts"]), 3)
        self.assertEqual(Gate(self.db).get(ident)["metadata"], views[0]["metadata"])
        self.assertFalse(self.gate.effects())
        changed = {k: v for k, v in inv.items() if k != "proof"}
        changed["t"] += 1
        with self.assertRaisesRegex(ValueError, "already_bound"):
            self.gate.execute(ident, self.action, amep.sign_test(changed, amep.TEST_CLIENT))

    def test_invalid_signature_or_payload_cannot_create_statement(self):
        task, inv = self.task()
        self.gate.withdraw_fixture(task["id"])
        bad = copy.deepcopy(inv)
        bad["t"] += 1
        for request, action in [(bad, self.action), (inv, {**self.action, "target": "other"})]:
            with self.assertRaises(ValueError):
                self.gate.execute(task["id"], action, request)
        self.assertNotIn("metadata", self.gate.get(task["id"]))

    def test_no_zero_statement_for_commit_or_missing_approval(self):
        task, inv = self.task()
        self.assertNotIn("metadata", self.gate.execute(task["id"], self.action, inv))
        pending = self.gate.propose(self.action)
        inv = invocation_for(pending["id"], pending["contextId"], self.action)
        self.assertNotIn("metadata", self.gate.execute(pending["id"], self.action, inv))

    def test_wire_delivery(self):
        with LoopbackServer(self.gate) as server:
            task = send(server.url, "propose", self.action)["result"]["task"]
            self.gate.approve_fixture(task["id"])
            self.gate.withdraw_fixture(task["id"])
            inv = invocation_for(task["id"], task["contextId"], self.action)
            msg = {"messageId": inv["x-a2a"]["messageId"], "taskId": task["id"], "role": "ROLE_USER",
                   "metadata": {amep.INVOCATION: inv},
                   "parts": [{"data": {"operation": "execute", "action": self.action}}]}
            result = rpc(server.url, "SendMessage", {"message": msg})["result"]["task"]
            stmt = result["status"]["message"]["metadata"][amep.STATEMENTS][inv["id"]]
            self.assertEqual(stmt["invocation_digest"], amep.sha(inv))
            self.assertFalse(self.gate.effects())

    def test_packets_reproduce(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            generate(output)
            saved = Path(__file__).resolve().parents[1] / "interop" / "amep"
            for path in output.glob("*.json"):
                self.assertEqual(json.loads(path.read_bytes()), json.loads((saved / path.name).read_bytes()))

    def test_legacy_sanctions_migrate_without_rewriting_signed_receipts(self):
        task, inv = self.task()
        ident = task["id"]
        issued = self.gate.get(ident)["artifacts"][0]["parts"][0]["data"]
        with closing(sqlite3.connect(self.db)) as cx, cx:
            cx.execute("ALTER TABLE sanctions RENAME TO grants")
        migrated = Gate(self.db, clock=lambda: self.now)
        view = migrated.withdraw_fixture(ident)
        receipts = [part["data"] for part in view["artifacts"][0]["parts"]]
        self.assertEqual(receipts[0], issued)
        self.assertEqual(receipts[1]["outcome"], "open")
        self.assertEqual(receipts[1]["supersedes"], issued["receiptId"])
        amep.verify_receipt(receipts[1])
        attempted = migrated.execute(ident, self.action, inv)
        self.assertEqual(attempted["status"]["message"]["parts"][0]["text"], "sanction-withdrawn")
        self.assertFalse(migrated.effects())

    def test_approval_ref_cannot_substitute_for_the_current_sanction(self):
        task, _ = self.task()
        inv = invocation_for(task["id"], task["contextId"], self.action, approval_ref="s-TEST:old")
        with self.assertRaisesRegex(ValueError, "approval_ref_mismatch"):
            self.gate.execute(task["id"], self.action, inv)
        self.assertFalse(self.gate.effects())

    def test_sequences_keep_authority_and_operation_but_distinguish_sanctions(self):
        directory = Path(__file__).resolve().parents[1] / "interop" / "amep"
        sequences = json.loads((directory / "sequences.json").read_bytes())["sequences"]
        good = sequences["a5-resanctioned"]
        gap = sequences["a6-withdrawn-approval-reused"]
        initial, second, reuse = [step["packet"] for step in (good[0], good[1], gap[1])]
        self.assertEqual(good[0], gap[0])
        self.assertEqual(initial["delegations"], second["delegations"])
        self.assertTrue(all(not p["revocations"] for p in (initial, second, reuse)))
        self.assertEqual([len(p["effects"]) for p in (initial, second, reuse)], [0, 1, 1])
        a, b, c = (p["invocations"][0] for p in (initial, second, reuse))
        self.assertEqual(a["operation"], b["operation"])
        self.assertNotEqual(a["id"], b["id"])
        self.assertNotEqual(a["approval_ref"], b["approval_ref"])
        self.assertEqual(a["approval_ref"], c["approval_ref"])
        self.assertIn("expected-gap", reuse["x-fixture"])
        for p in (second, reuse):
            approved = p["approvals"][0]
            body = {k: v for k, v in p["effects"][0]["executed"].items() if k != "t"}
            self.assertEqual(approved["effect_digest"], amep.sha(body))
