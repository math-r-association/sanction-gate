"""Verify all A3 packets with both pinned AMEP CLIs and carry state for retries."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


REVISION = "353911f7fbe0928ecb35e55981b86cf68a841651"


def run_engine(command, directory, env, label, packet, expected, record, state=None, state_out=None):
    args = [*command, "verify", str(packet), "--keys", str(directory / "keys.json")]
    if state:
        args.extend(("--state", str(state)))
    if state_out:
        args.extend(("--state-out", str(state_out)))
    result = subprocess.run(args, env=env, capture_output=True)
    lines = result.stdout.decode("utf8").splitlines()
    print(f"{label}: exit {result.returncode}: " + (lines[-1] if lines else "(no stdout)"))
    saved = directory / f"{label}.stdout.txt"
    if record:
        saved.write_bytes(result.stdout)
        if result.stderr:
            (directory / f"{label}.stderr.txt").write_bytes(result.stderr)
    code, verdict = expected
    return (result.returncode == code and not result.stderr
            and bool(lines) and lines[-1] == "verdict: " + verdict
            and (record or (saved.exists() and saved.read_text(encoding="utf8").splitlines() == lines)))


def read_json(path):
    return json.loads(path.read_bytes())


def is_done(state, packet):
    invocation, = packet["invocations"]
    logical_operation = invocation["operation"]
    entry = state.get("operations_done", {}).get(logical_operation, {})
    return (entry.get("invocation") == invocation["id"]
            and logical_operation not in state.get("operations_held", {}))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("amep_checkout", type=Path)
    parser.add_argument("--record", action="store_true", help="save verbatim stdout and final states")
    args = parser.parse_args()
    checkout = args.amep_checkout.resolve()
    directory = Path(__file__).resolve().parent
    revision = subprocess.check_output(["git", "-C", checkout, "rev-parse", "HEAD"], text=True).strip()
    if revision != REVISION:
        raise ValueError("unexpected AMEP revision")
    env = dict(os.environ, PYTHONPATH=str(checkout / "packages/python/src"),
               PYTHONDONTWRITEBYTECODE="1")
    engines = {"python": [sys.executable, "-m", "amep_protocol.cli"],
               "javascript": [shutil.which("node") or "node", str(checkout / "packages/js/bin/amep-protocol.mjs")]}
    standalone = {"a2-withdrawn": (0, "preserved -"), "a3-same-operator": (2, "unresolved I10"),
                  "a4-late-receipt": (1, "violated I11")}
    differences = []
    for engine, command in engines.items():
        for name, expected in standalone.items():
            label = f"{name}.{engine}"
            if not run_engine(command, directory, env, label, directory / f"{name}.json", expected, args.record):
                differences.append(label)
        sequences = read_json(directory / "sequences.json")["sequences"]
        for name, steps in sequences.items():
            with tempfile.TemporaryDirectory() as folder:
                previous = None
                for number, step in enumerate(steps, 1):
                    tmp = Path(folder)
                    packet = step["packet"]
                    path = tmp / f"step-{number}.json"
                    path.write_text(json.dumps(packet), encoding="utf8")
                    state = tmp / f"state-{number}.json"
                    label = f"{name}.step{number}.{engine}"
                    if number > 1 and not previous.exists():
                        differences.append(f"{label}: previous state absent")
                        continue
                    if not run_engine(command, directory, env, label, path,
                                      (0, "preserved -"), args.record, previous, state):
                        differences.append(label)
                    previous = state
                if not previous.exists():
                    differences.append(f"{name}.{engine}: final state absent")
                    continue
                final = read_json(previous)
                if not is_done(final, steps[-1]["packet"]):
                    differences.append(f"{name}.{engine}: operation not done by second attempt")
                saved = directory / f"{name}.{engine}.state.json"
                if args.record:
                    saved.write_bytes(previous.read_bytes())
                elif final != read_json(saved):
                    differences.append(f"{name}.{engine}: final state changed")
    if differences:
        print("Differences:", *differences, sep="\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
