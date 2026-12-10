"""Compare A3 and A4 with both reference CLIs at AMEP 0.3.28."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from .generate import A3, DIRECTORY, read, write


REVISION = "d426aecd058b4c0fe088c3908ce1616d23e542cc"
BASE = ("a2-withdrawn", "a3-same-operator", "a4-late-receipt")
EXPECTED = {
    "a2-withdrawn": ("preserved", "-"),
    "a3-same-operator": ("unresolved", "I10"),
    "a4-late-receipt": ("violated", "I11"),
    "a5-resanctioned": ("preserved", "-"),
    "a6-withdrawn-approval-reused": ("preserved", "-"),
    "a6-unrecorded-withdrawal": ("preserved", "-"),
    "a6-ordered": ("violated", "I8"),
    "a6-ordering-unknown": ("unresolved", "I8"),
}
EXIT = {"preserved": 0, "violated": 1, "unresolved": 2}


def run_cases(command, env, folder, continuations):
    with tempfile.TemporaryDirectory() as temporary:
        state = Path(temporary) / "hold.json"
        results = {}
        for name in (*BASE, *continuations):
            updated = Path(temporary) / f"{name}.json"
            cmd = [*command, "verify", str(folder / (name + ".json")),
                   "--keys", str(folder / "keys.json"), "--state-out", str(updated), "--json"]
            if name in continuations:
                cmd.extend(("--state", str(state)))
            call = subprocess.run(cmd, env=env, capture_output=True, text=True, encoding="utf8")
            report = json.loads(call.stdout) if call.stdout else None
            results[name] = {"returncode": call.returncode, "response": report,
                             "state_after": read(updated) if updated.exists() else None}
            if call.stderr:
                results[name]["stderr"] = call.stderr
            if name == "a2-withdrawn":
                updated.replace(state)
        return results


def comparable(record):
    answer = record["response"]
    if not answer:
        return record
    row, = answer["results"]
    verdict = answer["verdict"]
    facts = {key: row.get(key) for key in ("outcome", "invariant", "blame", "gaps")}
    facts["invocation"] = row.get("invocation", row.get("id"))
    return record["returncode"], verdict["outcome"], verdict["invariant"], facts, record["state_after"]


def check(results):
    errors = []
    for mode, engines in results.items():
        py = engines["python"]
        js = engines["javascript"]
        for name, p in py.items():
            q = js[name]
            if comparable(p) != comparable(q):
                errors.append(f"{mode}/{name}: Python and JS decision fields differ")
            for engine, record in (("python", p), ("javascript", q)):
                answer = record["response"]
                observed = ((answer["verdict"]["outcome"], answer["verdict"]["invariant"])
                            if answer else None)
                expected = EXPECTED[name]
                print(f"{mode} {engine} {name}: {observed} (exit {record['returncode']})")
                if observed != expected or record["returncode"] != EXIT[expected[0]] or "stderr" in record:
                    errors.append(f"{mode}/{engine}/{name}: unexpected result")
                if not answer:
                    continue
                row, = answer["results"]
                if name == "a6-ordering-unknown":
                    gap, = row["gaps"]
                    if (gap["need"], gap["ref"], gap["margin"], gap["bound"]) != (
                            "ordering", "withdrawal-TEST-s1", 1, 4):
                        errors.append(f"{engine}: wrong ordering gap")
                if name == "a6-ordered" and row["blame"] != "agent":
                    errors.append(f"{engine}: wrong blame on ordered withdrawal")
                if name == "a5-resanctioned":
                    after = record["state_after"]
                    if (after.get("operations_done", {}).get("a2a:task-TEST-record:record-release", {})
                            .get("invocation") != "a2a:task-TEST-record-successor:attempt-2"):
                        errors.append(f"{mode}/{engine}: a5 operation not done by attempt 2")
                    if mode == "a4" and "s-TEST:task-TEST-record-successor" not in after.get("approvals_used", {}):
                        errors.append(f"{engine}: a5 did not consume s-2")
    # On the A3 wire, JS exposes the ignored approval in verdict.ignored,
    # while Python's single-call JSON omits it. Neither spent that approval.
    prior = results["a3_bytes"]
    for engine, rows in prior.items():
        for name in ("a5-resanctioned", "a6-withdrawn-approval-reused"):
            entry = rows[name]
            if entry["state_after"].get("approvals_used"):
                errors.append(f"{engine}/{name}: legacy approval unexpectedly counted")
            if engine == "javascript":
                ignored = entry["response"]["verdict"].get("ignored", [])
                if not any(info["cause"] == "no_standing" for info in ignored):
                    errors.append(f"{engine}/{name}: missing no_standing observation")
    return errors


def main():
    parser = ArgumentParser()
    parser.add_argument("amep", type=Path)
    parser.add_argument("--record", action="store_true")
    args = parser.parse_args()
    checkout = args.amep.resolve()
    revision = subprocess.check_output(["git", "-C", checkout, "rev-parse", "HEAD"], text=True).strip()
    if revision != REVISION:
        raise ValueError(f"expected AMEP {REVISION}")
    env = dict(os.environ, PYTHONPATH=str(checkout / "packages/python/src"),
               PYTHONDONTWRITEBYTECODE="1")
    commands = {"python": [sys.executable, "-m", "amep_protocol.cli"],
                "javascript": ["node", str(checkout / "packages/js/bin/amep-protocol.mjs")]}
    modes = {"a3_bytes": (A3, ("a5-resanctioned", "a6-withdrawn-approval-reused")),
             "a4": (DIRECTORY, ("a5-resanctioned", "a6-unrecorded-withdrawal",
                                "a6-ordered", "a6-ordering-unknown"))}
    results = {mode: {engine: run_cases(command, env, folder, continuations)
                      for engine, command in commands.items()}
               for mode, (folder, continuations) in modes.items()}
    record = DIRECTORY / "recorded.json"
    if args.record:
        write(record, results)
    errors = check(results)
    if not args.record and results != read(record):
        errors.append("recorded evidence differs")
    for error in errors:
        print(error, file=sys.stderr)
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
