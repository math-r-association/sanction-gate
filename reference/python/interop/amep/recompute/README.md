# Independent recomputation of AMEP `a2a-open-task`

This folder holds a small evaluator written separately from AMEP's verifiers. It recomputes the verdicts of AMEP's `interop/a2a-open-task` fixtures at revision `353911f7fbe0928ecb35e55981b86cf68a841651` and compares them with the two reference projections in that folder's `results.json`.

**Inputs.** The seven packets, `sequences.json` and `keys.json` from the pinned AMEP folder. Semantics come from `spec/amep-v0.2.md` (§§5.8.1, 5.14, 10.5, 10.7, 12), `spec/verify-by-hand.md` and the fixture README. AMEP's generator, `run.mjs` and verifier sources were not used to write this code. The method is independent in implementation only: the fixture README announces the expected outcome classes, so the run was not blind to outcomes.

**Method.** Ed25519 signatures are checked against the external key set and each statement's role. The signed RFC 8785 body without its proof is kept separate from the hash of the full signed invocation. State is tracked per `operation` and per attempt (identifier, digest). `results_ours.json` is the saved output of `recompute.py`; `compare.py` checks it field by field (outcome, invariant, blame, gaps and, for sequences, the state after every step) against both projections.

**Result.** 28 row comparisons (14 rows against Python, 14 against JavaScript), 0 differences.

**What differed on the first pass.** All outcomes, blame assignments and sequence states matched at once. Two field-level differences came from this evaluator and were corrected without changing any outcome:

1. For `preserved` rows it emitted `null` where the spec's marker is `-`.
2. For `c1` its gap `ref` named the invocation; both references name the presented call statement. The gap kind, `call_statement_binding`, matched. §10.5.1 ("object concerned") reads less explicitly than the references on this point, and the references settle it: the gap addresses the presented observation.

## Reproduce

From this folder, with Python 3.10+, `cryptography` and `rfc8785` (both pinned in `reference/python/pyproject.toml`):

```sh
git clone https://github.com/stafordtituss/amep /path/to/amep
git -C /path/to/amep checkout --detach 353911f7fbe0928ecb35e55981b86cf68a841651
python recompute.py /path/to/amep/interop/a2a-open-task > results_ours.json
python compare.py /path/to/amep/interop/a2a-open-task/results.json
```

**Scope.** The evaluator covers the single-call fixtures, keys and evidence shapes published at the pinned revision. It is not a validator for arbitrary AMEP packets. Other invariants, longer chains, clock modes and multiple effects were not checked.
