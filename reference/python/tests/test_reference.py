"""Port of the 15 local-example tests onto a2a-sdk transport.

Gate-level semantics are asserted unchanged. Where the SDK's protobuf JSON
mapping differs from the hand-written subset, the test says so explicitly.
"""
import copy
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from sanction_gate_ref.demo import demo
from sanction_gate_ref.gate import AUTH, DONE, EXT, GATE, REJECTED, Gate
from sanction_gate_ref.transport import LoopbackServer, fixture_action, rpc, send


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "gate.sqlite"
        self.now = 1000.0
        self.gate = Gate(self.path, clock=lambda: self.now)
        self.server = LoopbackServer(self.gate).__enter__()
        self.url = self.server.url

    def tearDown(self):
        self.server.__exit__(None, None, None)
        self.tmp.cleanup()

    def new(self, action=None):
        action = action or fixture_action(len(self.gate.effects()))
        return send(self.url, "propose", action)["result"]["task"]["id"], action

    def meta(self, task):
        return task["status"]["message"]["metadata"][GATE]

    def gate_tasks(self):
        with self.gate.transaction() as cx:
            return cx.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]

    def test_card_and_required_activation_no_task_created(self):
        card = httpx.get(self.url + ".well-known/agent-card.json").json()
        self.assertTrue(card["capabilities"]["extensions"][0]["required"])
        for extension in ("", EXT.replace("v1", "v2")):
            result = send_with(self.url, extension)
            self.assertEqual(result["error"]["code"], -32008)
        self.assertEqual(self.gate_tasks(), 0)

    def test_pending_has_no_human_refusal_or_effect(self):
        task, action = self.new()
        result = send(self.url, "execute", action, task)["result"]["task"]
        self.assertEqual(result["status"]["state"], AUTH)
        self.assertEqual(self.meta(result)["outcome"], "pending")
        self.assertEqual(self.gate.effects(), [])
        self.assertEqual(result["artifacts"][0]["parts"][0]["data"]["sanctions"], [])

    def test_approved_once_and_restart_retains_history(self):
        task, action = self.new()
        approval = self.gate.approve_fixture(task)
        original = copy.deepcopy(approval["artifacts"][0]["parts"][0])
        result = send(self.url, "execute", action, task)["result"]["task"]
        self.assertEqual(result["status"]["state"], DONE)
        self.assertEqual(len(self.gate.effects()), 1)
        self.assertIn("error", send(self.url, "execute", action, task))
        restarted = Gate(self.path)
        self.assertEqual(len(restarted.effects()), 1)
        self.assertEqual(restarted.get(task)["artifacts"][0]["parts"][0], original)
        self.assertIsNone(original["data"]["effectAt"])
        self.assertIsNotNone(result["artifacts"][0]["parts"][-1]["data"]["effectAt"])

    def test_withdrawal_acknowledged_before_worker_boundary(self):
        task, action = self.new()
        self.gate.approve_fixture(task)
        ready, release = threading.Event(), threading.Event()
        results = []

        def worker():
            ready.set()
            if release.wait(5):
                results.append(send(self.url, "execute", action, task))
        thread = threading.Thread(target=worker)
        thread.start()
        self.assertTrue(ready.wait(5))
        try:
            self.gate.withdraw_fixture(task)
        finally:
            release.set()
            thread.join(10)
        self.assertEqual(self.meta(results[0]["result"]["task"])["outcome"], "open")
        self.assertEqual(self.gate.effects(), [])
        parts = self.gate.get(task)["artifacts"][0]["parts"]
        self.assertEqual([p["data"]["basis"] for p in parts],
                         ["synthetic-approval", "withdrawal-acknowledged", "sanction-withdrawn"])

    def test_each_effect_bearing_field_mismatch_blocks(self):
        for field, value in {"target": "other", "payload": "other", "tenant": "other",
                             "expectedVersion": 12}.items():
            with self.subTest(field=field):
                task, action = self.new()
                self.gate.approve_fixture(task)
                result = send(self.url, "execute", dict(action, **{field: value}), task)["result"]["task"]
                self.assertEqual(result["status"]["state"], REJECTED)
                self.assertEqual(self.meta(result)["basis"], "action-mismatch-policy-denial")
                self.assertIn("error", send(self.url, "execute", action, task))
        for field in ("schema", "operation", "environment"):
            task, action = self.new()
            self.gate.approve_fixture(task)
            self.assertIn("error", send(self.url, "execute", dict(action, **{field: "other"}), task))
        self.assertEqual(self.gate.effects(), [])

    def test_expiry_equality_and_state_precondition(self):
        task, action = self.new()
        self.gate.approve_fixture(task, ttl=1)
        self.now += 1
        result = send(self.url, "execute", action, task)["result"]["task"]
        self.assertEqual(self.meta(result)["outcome"], "lapsed")
        task_a, action_a = self.new()
        task_b, action_b = self.new()
        self.gate.approve_fixture(task_a)
        self.gate.approve_fixture(task_b)
        send(self.url, "execute", action_a, task_a)
        result = send(self.url, "execute", action_b, task_b)["result"]["task"]
        self.assertEqual(self.meta(result)["basis"], "state-precondition-policy-denial")
        self.assertEqual(len(self.gate.effects()), 1)

    def test_agent_cannot_issue_approval_or_change_context(self):
        task, action = self.new()
        self.assertIn("error", send(self.url, "approve", action, task))
        message = {"messageId": "m", "role": "ROLE_USER", "taskId": task, "contextId": "foreign-context",
                   "parts": [{"data": {"operation": "execute", "action": action}}]}
        self.assertIn("error", rpc(self.url, "SendMessage", {"message": message}))
        self.assertEqual(self.gate.effects(), [])

    def test_invalid_identifiers_create_no_task(self):
        # Deviation from the stdlib example: in protobuf JSON an empty string or
        # null for taskId/contextId means "absent", so such a propose is a NEW
        # proposal (pending, no effect), not an error. Every other malformed
        # identifier is still refused before any gate task exists.
        for field in ("messageId", "taskId", "contextId"):
            for value in (False, 0, [], {}, "x" * 129) + (("", None) if field == "messageId" else ()):
                message = {"messageId": "m", "role": "ROLE_USER", "parts": [{"data": {
                    "operation": "propose", "action": fixture_action()}}]}
                message[field] = value
                self.assertIn("error", rpc(self.url, "SendMessage", {"message": message}), (field, value))
        for value in (False, 0, "x" * 129):
            self.assertIn("error", send(self.url, "propose", fixture_action(), value))
        self.assertEqual(self.gate_tasks(), 0)
        self.assertEqual(self.gate.effects(), [])

    def test_demo_acceptance_checks_raise_on_semantic_failure(self):
        real_get = Gate.get

        def incorrect_get(gate, task):
            result = real_get(gate, task)
            if result["status"]["state"] == DONE:
                result["status"]["message"]["metadata"][GATE]["outcome"] = "pending"
            return result
        with patch.object(Gate, "get", incorrect_get):
            with self.assertRaisesRegex(RuntimeError, "scenario_semantics_wrong:approved"):
                demo()

    def test_failed_resource_insert_rolls_back_consumption_and_receipt(self):
        # Deviation: the SDK fails the A2A task on any executor error, so the
        # same task cannot be retried. The failed effect transaction still rolls
        # back completely (no effect, no execution receipt, no consumption);
        # the gate then voids the sanction and records one fail-closed refusal.
        task, action = self.new()
        self.gate.approve_fixture(task)
        before = self.gate.get(task)["artifacts"][0]["parts"]
        with self.gate.transaction() as cx:
            cx.execute("CREATE TRIGGER fail_effect BEFORE INSERT ON effects "
                       "BEGIN SELECT RAISE(ABORT,'fixture-failure'); END")
        self.assertIn("error", send(self.url, "execute", action, task))
        self.assertEqual(self.gate.effects(), [])
        after = self.gate.get(task)["artifacts"][0]["parts"]
        self.assertEqual(after[:len(before)], before)
        self.assertEqual([p["data"]["basis"] for p in after[len(before):]], ["authority-error-fail-closed"])
        with self.gate.transaction() as cx:
            self.assertEqual(cx.execute("SELECT status FROM sanctions WHERE task=?", (task,)).fetchone()[0], "void")
            cx.execute("DROP TRIGGER fail_effect")
        self.assertIn("error", send(self.url, "execute", action, task))
        retry, action = self.new()
        self.gate.approve_fixture(retry)
        self.assertEqual(send(self.url, "execute", action, retry)["result"]["task"]["status"]["state"], DONE)
        self.assertEqual(len(self.gate.effects()), 1)

    def test_malformed_execute_voids_sanction_in_step_with_sdk(self):
        task, action = self.new()
        self.gate.approve_fixture(task)
        self.assertIn("error", send(self.url, "execute", dict(action, payload=""), task))
        self.assertEqual(rpc(self.url, "GetTask", {"id": task})["result"]["status"]["state"], "TASK_STATE_FAILED")
        self.assertEqual(self.gate.get(task)["status"]["state"], "TASK_STATE_FAILED")
        with self.gate.transaction() as cx:
            self.assertEqual(cx.execute("SELECT status FROM sanctions WHERE task=?", (task,)).fetchone()[0], "void")
        with self.assertRaisesRegex(ValueError, "terminal_task"):
            self.gate.execute(task, action)
        self.assertEqual(self.gate.effects(), [])

    def test_concurrent_execute_is_one_use(self):
        task, action = self.new()
        self.gate.approve_fixture(task)
        barrier = threading.Barrier(3)
        results = []

        def worker():
            barrier.wait(timeout=5)
            results.append(send(self.url, "execute", action, task))
        threads = [threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        barrier.wait(timeout=5)
        for thread in threads:
            thread.join(10)
        self.assertEqual(len(results), 2)
        # The SDK may coalesce concurrent messages on one task: every caller
        # then observes the same completed task. The invariant is one effect.
        for result in results:
            if "result" in result:
                self.assertEqual(result["result"]["task"]["status"]["state"], DONE)
        self.assertTrue(any("result" in r for r in results))
        self.assertEqual(len(self.gate.effects()), 1)
        bases = [p["data"]["basis"] for p in self.gate.get(task)["artifacts"][0]["parts"]]
        self.assertEqual(bases.count("effect-committed"), 1)

    def test_execution_before_withdrawal_cannot_rewrite_completed_effect(self):
        task, action = self.new()
        self.gate.approve_fixture(task)
        send(self.url, "execute", action, task)
        with self.assertRaisesRegex(ValueError, "terminal_task"):
            self.gate.withdraw_fixture(task)
        self.assertEqual(self.gate.get(task)["status"]["state"], DONE)
        self.assertEqual(len(self.gate.effects()), 1)

    def test_withdrawal_cannot_relabel_policy_rejected_task(self):
        task, action = self.new()
        self.gate.approve_fixture(task)
        result = send(self.url, "execute", dict(action, target="different"), task)["result"]["task"]
        with self.assertRaisesRegex(ValueError, "terminal_task"):
            self.gate.withdraw_fixture(task)
        self.assertEqual(self.meta(self.gate.get(task)), self.meta(result))
        self.assertEqual(self.gate.effects(), [])

    def test_concurrent_withdrawal_and_execution_observable_order(self):
        task, action = self.new()
        self.gate.approve_fixture(task)
        barrier = threading.Barrier(3)
        results = {}

        def execute():
            barrier.wait(timeout=5)
            results["execute"] = Gate(self.path, clock=lambda: self.now).execute(task, action)

        def withdraw():
            barrier.wait(timeout=5)
            try:
                results["withdraw"] = Gate(self.path, clock=lambda: self.now).withdraw_fixture(task)
            except ValueError as error:
                results["withdraw"] = str(error)
        threads = [threading.Thread(target=execute), threading.Thread(target=withdraw)]
        for thread in threads:
            thread.start()
        barrier.wait(timeout=5)
        for thread in threads:
            thread.join(10)
        self.assertEqual(set(results), {"execute", "withdraw"})
        bases = [p["data"]["basis"] for p in self.gate.get(task)["artifacts"][0]["parts"]]
        if len(self.gate.effects()) == 1:
            self.assertEqual(bases, ["synthetic-approval", "effect-committed"])
            self.assertEqual(results["withdraw"], "terminal_task")
        else:
            self.assertEqual(bases, ["synthetic-approval", "withdrawal-acknowledged", "sanction-withdrawn"])
            self.assertIsInstance(results["withdraw"], dict)

    def test_receipts_append_only_and_unknown_inputs_fail_closed(self):
        task, action = self.new()
        self.gate.approve_fixture(task)
        for sql in ("DELETE FROM receipts", "UPDATE receipts SET body='{}'"):
            with self.assertRaises(sqlite3.IntegrityError):
                with self.gate.transaction() as cx:
                    cx.execute(sql)
        for changed in (dict(action, expectedVersion=True), dict(action, extra="x"),
                        dict(action, payload=""), dict(action, payload="é")):
            self.assertIn("error", send(self.url, "execute", changed, task))
        self.assertIn("error", send(self.url, "execute", action, "unknown"))
        self.assertEqual(self.gate.effects(), [])


def send_with(url, extension):
    message = {"messageId": "m-ext", "role": "ROLE_USER",
               "parts": [{"data": {"operation": "propose", "action": fixture_action()}}]}
    return rpc(url, "SendMessage", {"message": message}, extensions=extension)


if __name__ == "__main__":
    unittest.main(verbosity=2)
