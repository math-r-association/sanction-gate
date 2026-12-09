"""Compare independently saved decisions with the two pinned oracle projections."""
import argparse
import json
from pathlib import Path

FIELDS = ("outcome", "invariant", "blame", "gaps")


def compare(ours, reference):
    count = 0
    differences = []
    for lang in ("python", "javascript"):
        oracle = reference[lang]
        for group in ("packets", "sequences"):
            if set(ours[group]) != set(oracle[group]):
                raise ValueError("case names differ")
            for name, data in ours[group].items():
                seq = group == "sequences"
                rows = data if seq else [data]
                expected = oracle[group][name] if seq else [oracle[group][name]]
                for n, (row, ref) in enumerate(zip(rows, expected, strict=True), 1):
                    result, = ref["results"]
                    actual = {k: row[k] for k in FIELDS}
                    wanted = {k: result[k] for k in FIELDS}
                    for key in ("outcome", "invariant"):
                        if ref["verdict"][key] != actual[key]:
                            differences.append((lang, name, n, "packet verdict " + key))
                    if seq:
                        actual["state_after"] = {"operations_" + k: v for k, v in row["state_after"].items()}
                        wanted["state_after"] = ref["state_after"]
                        if row["step"] != ref["step"]:
                            raise ValueError("step order differs")
                    count += 1
                    differences.extend((lang, name, n, k, actual[k], v) for k, v in wanted.items() if actual[k] != v)
    return count, differences


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("reference", type=Path)
    args = parser.parse_args()
    ours = json.loads(Path(__file__).with_name("results_ours.json").read_bytes())
    checks, diff = compare(ours, json.loads(args.reference.read_bytes()))
    print(f"{checks} row comparisons; {len(diff)} differences")
    for difference in diff:
        print(difference)
    raise SystemExit(bool(diff))
