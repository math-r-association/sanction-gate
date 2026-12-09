"""Sanction Gate authority: SQLite sanctions, receipts and the protected resource.

Transport-independent core ported unchanged in semantics from the local
synthetic example (mathr-node a2a-example, 15 tests). Python 3.10+, stdlib.
Synthetic fixture: no natural-person identity or cryptographic steward binding.
"""
from . import amep_statement as amep

import hashlib
import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

EXT = "https://mathr.ch/ext/sanction-gate/v1"
GATE = EXT + "/gate"
RECEIPT = EXT + "/receipt"
AUTH = "TASK_STATE_AUTH_REQUIRED"
DONE = "TASK_STATE_COMPLETED"
REJECTED = "TASK_STATE_REJECTED"
FAILED = "TASK_STATE_FAILED"
TERMINAL = {DONE, REJECTED, FAILED}


def uid():
    return str(uuid.uuid4())


def stamp(value=None):
    return datetime.fromtimestamp(time.time() if value is None else value,
                                  timezone.utc).isoformat().replace("+00:00", "Z")


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False)


def action_bytes(action):
    """Restricted ASCII/string/integer schema; this is NOT general RFC8785 JCS."""
    fields = {"schema", "operation", "target", "payload", "tenant",
              "environment", "expectedVersion"}
    if not isinstance(action, dict) or set(action) != fields:
        raise ValueError("exact_action_schema_required")
    for key in fields - {"expectedVersion"}:
        value = action[key]
        if type(value) is not str or not value or len(value) > 1024 or not value.isascii():
            raise ValueError("nonempty_ascii_string_required")
    if type(action["expectedVersion"]) is not int or not 0 <= action["expectedVersion"] < 2**53:
        raise ValueError("safe_nonnegative_integer_required")
    if action["schema"] != "local-release/1" or action["operation"] != "record-release":
        raise ValueError("unsupported_action")
    if action["environment"] != "sandbox":
        raise ValueError("sandbox_only")
    return encoded(action).encode("ascii")


def digest(raw):
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def valid_id(value):
    return type(value) is str and 0 < len(value) <= 128


def require(condition, message):
    # Keep demo acceptance checks active under python -O.
    if not condition:
        raise RuntimeError(message)


class Gate:
    def __init__(self, db, clock=time.time):
        self.db, self.clock = str(db), clock
        with self.transaction() as cx:
            cx.executescript("""
                CREATE TABLE IF NOT EXISTS tasks(
                  id TEXT PRIMARY KEY, context TEXT, action TEXT, hash TEXT,
                  state TEXT, outcome TEXT, basis TEXT);
                CREATE TABLE IF NOT EXISTS receipts(
                  seq INTEGER PRIMARY KEY AUTOINCREMENT, task TEXT, body TEXT);
                CREATE TABLE IF NOT EXISTS signed_attempts(
                  id TEXT PRIMARY KEY, task TEXT NOT NULL, digest TEXT NOT NULL, statement TEXT);
                CREATE TABLE IF NOT EXISTS effects(
                  task TEXT PRIMARY KEY, action TEXT, receipt TEXT);
                CREATE TRIGGER IF NOT EXISTS no_receipt_update BEFORE UPDATE ON receipts
                  BEGIN SELECT RAISE(ABORT, 'append_only'); END;
                CREATE TRIGGER IF NOT EXISTS no_receipt_delete BEFORE DELETE ON receipts
                  BEGIN SELECT RAISE(ABORT, 'append_only'); END;
            """)
        with self.transaction() as cx:
            tables = {row[0] for row in cx.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "grants" in tables and "sanctions" not in tables:
                cx.execute("ALTER TABLE grants RENAME TO sanctions")
            elif "grants" in tables:
                raise ValueError("ambiguous_legacy_sanction_tables")
            else:
                cx.execute("""CREATE TABLE IF NOT EXISTS sanctions(
                    task TEXT PRIMARY KEY, status TEXT, expires REAL, evidence TEXT)""")

    @contextmanager
    def transaction(self):
        cx = sqlite3.connect(self.db, timeout=5, isolation_level=None)
        cx.row_factory = sqlite3.Row
        try:
            cx.execute("BEGIN IMMEDIATE")
            yield cx
            cx.commit()
        except BaseException:
            cx.rollback()
            raise
        finally:
            cx.close()

    def row(self, cx, task):
        row = cx.execute("SELECT * FROM tasks WHERE id=?", (task,)).fetchone()
        if row is None:
            raise ValueError("task_not_found")
        return row

    def receipt(self, cx, row, outcome, basis, effect=False, *, supersedes=None):
        previous = cx.execute("SELECT body FROM receipts WHERE task=? ORDER BY seq DESC LIMIT 1",
                              (row["id"],)).fetchone()
        sanction = cx.execute("SELECT * FROM sanctions WHERE task=?", (row["id"],)).fetchone()
        body = {"receiptId": "urn:sanction-receipt:" + uid(),
                "taskId": row["id"], "proposalHash": row["hash"],
                "class": "R2", "classBasis": "synthetic-policy:gate-local-release",
                "outcome": outcome, "basis": basis, "fixtureOnly": True,
                "sanctions": [] if not sanction else [json.loads(sanction["evidence"])],
                "assembledAt": stamp(self.clock()), "dispatchedAt": None,
                "receivedAt": None, "effectAt": stamp(self.clock()) if effect else None,
                "prevReceipt": json.loads(previous["body"])["receiptId"] if previous else None}
        if supersedes is not None:
            body["supersedes"] = supersedes
        body = amep.sign_receipt(body)
        cx.execute("INSERT INTO receipts(task,body) VALUES(?,?)", (row["id"], encoded(body)))
        cx.execute("UPDATE tasks SET outcome=?, basis=? WHERE id=?", (outcome, basis, row["id"]))
        return body

    def propose(self, action, context=None, task=None):
        raw = action_bytes(action)
        task = task or uid()
        with self.transaction() as cx:
            cx.execute("INSERT INTO tasks VALUES(?,?,?,?,?,?,?)",
                       (task, context or uid(), raw.decode("ascii"), digest(raw), AUTH, "pending", "awaiting-operator"))
        return self.get(task)

    def approve_fixture(self, task, ttl=60, *, sanction_ref=None):
        """Trusted test harness simulates an operator; no natural-person proof."""
        if not 0 < ttl <= 3600:
            raise ValueError("invalid_ttl")
        with self.transaction() as cx:
            row = self.row(cx, task)
            if row["state"] != AUTH or row["outcome"] != "pending":
                raise ValueError("fresh_pending_task_required")
            now = self.clock()
            evidence = {"sanctionRef": sanction_ref or "s-TEST:" + task,
                        "steward": "fixture:operator", "authenticity": "procedural",
                        "evidenceRef": "synthetic:operator-confirmation:" + uid(),
                        "signedAt": stamp(now), "validUntil": stamp(now + ttl),
                        "fixtureOnly": True}
            cx.execute("INSERT INTO sanctions VALUES(?,?,?,?)",
                       (task, "active", now + ttl, encoded(evidence)))
            self.receipt(cx, row, "admitted", "synthetic-approval")
        return self.get(task)

    def withdraw_fixture(self, task):
        with self.transaction() as cx:
            row = self.row(cx, task)
            if row["state"] in TERMINAL:
                raise ValueError("terminal_task")
            changed = cx.execute("UPDATE sanctions SET status='withdrawn' WHERE task=? AND status='active'",
                                 (task,)).rowcount
            if not changed:
                raise ValueError("active_sanction_required")
            # An active sanction always has an issuance receipt. Reference its
            # immutable ID, even if other receipts were recorded afterward.
            issuance = next(json.loads(record["body"]) for record in cx.execute(
                "SELECT body FROM receipts WHERE task=? ORDER BY seq", (task,))
                if json.loads(record["body"])["basis"] == "synthetic-approval")
            self.receipt(cx, row, "open", "withdrawal-acknowledged",
                         supersedes=issuance["receiptId"])
        # Return only after commit: the acknowledgement defines the boundary.
        return self.get(task)

    def execute(self, task, action, invocation=None, *, message_id=None):
        raw = action_bytes(action)
        bound_action = json.loads(raw)
        # Snapshot all evidence before validation to bind exactly the bytes we record.
        request = json.loads(encoded(invocation)) if invocation is not None else None
        with self.transaction() as cx:
            row = self.row(cx, task)
            previous = None
            if request is not None:
                amep.verify_request(request, task, row["context"], bound_action, message_id)
                sanction = cx.execute("SELECT evidence FROM sanctions WHERE task=?", (task,)).fetchone()
                if sanction:
                    sanction_ref = json.loads(sanction["evidence"]).get("sanctionRef", "s-TEST:" + task)
                    if request.get("approval_ref") != sanction_ref:
                        raise amep.InvalidInvocation("approval_ref_mismatch")
                previous = cx.execute("SELECT digest FROM signed_attempts WHERE id=?",
                                      (request["id"],)).fetchone()
                if previous and previous["digest"] != amep.sha(request):
                    raise amep.InvalidInvocation("attempt_id_already_bound")
            if previous is None:
                self._execute_locked(cx, row, task, raw, bound_action)
                if request is not None:
                    final = self.row(cx, task)
                    statement = None
                    if final["outcome"] in {"refused", "lapsed", "open"}:
                        if cx.execute("SELECT 1 FROM effects WHERE task=?", (task,)).fetchone():
                            raise ValueError("cannot_attest_zero_effects")
                        statement = amep.refused_statement(request, int(self.clock()),
                                                           final["state"], final["basis"])
                    cx.execute("INSERT INTO signed_attempts VALUES(?,?,?,?)",
                               (request["id"], task, amep.sha(request),
                                encoded(statement) if statement else None))
        return self.get(task)

    def _execute_locked(self, cx, row, task, raw, bound_action):
        if row["state"] in TERMINAL:
            raise ValueError("terminal_task")
        sanction = cx.execute("SELECT * FROM sanctions WHERE task=?", (task,)).fetchone()
        if digest(raw) != row["hash"]:
            cx.execute("UPDATE tasks SET state=? WHERE id=?", (REJECTED, task))
            self.receipt(cx, row, "refused", "action-mismatch-policy-denial")
        elif sanction is None:
            self.receipt(cx, row, "pending", "awaiting-operator")
        elif sanction["status"] != "active":
            self.receipt(cx, row, "open", "sanction-withdrawn")
        elif self.clock() >= sanction["expires"]:
            self.receipt(cx, row, "lapsed", "sanction-expired")
        elif bound_action["expectedVersion"] != cx.execute("SELECT COUNT(*) FROM effects").fetchone()[0]:
            cx.execute("UPDATE tasks SET state=? WHERE id=?", (REJECTED, task))
            self.receipt(cx, row, "refused", "state-precondition-policy-denial")
        else:
            # Approval receipt already exists. Execution receipt, one-use
            # consumption and RESOURCE EFFECT share this exact transaction.
            receipt = self.receipt(cx, row, "admitted", "effect-committed", effect=True)
            cx.execute("INSERT INTO effects VALUES(?,?,?)", (task, raw.decode("ascii"), receipt["receiptId"]))
            cx.execute("UPDATE sanctions SET status='consumed' WHERE task=?", (task,))
            cx.execute("UPDATE tasks SET state=? WHERE id=?", (DONE, task))

    def fail_closed(self, task, basis):
        """Mirror a transport-level task failure: void any sanction, record refusal.

        Called when the A2A task fails before reaching the gate decision (for
        example a malformed execute request). The task becomes terminal here as
        it does in the SDK, so no sanction can survive the task it belonged to.
        """
        with self.transaction() as cx:
            row = self.row(cx, task)
            if row["state"] in TERMINAL:
                return None
            cx.execute("UPDATE sanctions SET status='void' WHERE task=? AND status='active'", (task,))
            cx.execute("UPDATE tasks SET state=? WHERE id=?", (FAILED, task))
            self.receipt(cx, row, "refused", basis)

    def get(self, task):
        with self.transaction() as cx:
            row = self.row(cx, task)
            receipts = [json.loads(r[0]) for r in cx.execute(
                "SELECT body FROM receipts WHERE task=? ORDER BY seq", (task,))]
            gate = {"class": "R2", "proposalHash": row["hash"],
                    "hashCanon": "local-release/1 restricted ASCII compact sorted JSON",
                    "outcome": row["outcome"], "basis": row["basis"], "fixtureOnly": True}
            message = {"messageId": uid(), "contextId": row["context"], "taskId": task,
                       "role": "ROLE_AGENT", "parts": [{"text": row["basis"]}],
                       "metadata": {GATE: gate}}
            result = {"id": task, "contextId": row["context"],
                      "status": {"state": row["state"], "message": message}}
            statements = [json.loads(r[0]) for r in cx.execute(
                "SELECT statement FROM signed_attempts WHERE task=? AND statement IS NOT NULL ORDER BY rowid",
                (task,))]
            if statements:
                result["metadata"] = {amep.STATEMENTS: {s["invocation"]: s for s in statements}}
            if receipts:
                result["artifacts"] = [{"artifactId": "receipts-" + task,
                    "parts": [{"data": r, "metadata": {RECEIPT: True}} for r in receipts]}]
            return result

    def effects(self):
        with self.transaction() as cx:
            return [dict(r) for r in cx.execute("SELECT * FROM effects ORDER BY rowid")]


