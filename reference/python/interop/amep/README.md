# Sanction Gate and AMEP: per-attempt evidence

A Sanction Gate **sanction** is the steward's decision on one exact proposal. An AMEP **agent grant** is the delegation under which the agent can act. In the old reference, the local name `grant` meant a sanction. Here the sanction maps to an AMEP `ApprovalBinding` (§5.10) and the client cites it in `approval_ref`. The client cites the agent grant separately in `authority_ref`. See [Sanction Gate v0.3, I2](https://github.com/math-r-association/sanction-gate/blob/733b4b7590ad2d85b0313ef62c3ddb11f7174450/spec/v0.3.md) and [A2A extension v1, §§6.1 and 7](https://github.com/math-r-association/sanction-gate/blob/733b4b7590ad2d85b0313ef62c3ddb11f7174450/a2a-ext/v1.md).

When the steward withdraws a sanction, the gate records an `open` receipt with `supersedes` pointing to the issuance receipt. The agent grant remains valid. AMEP at the pinned revision can revoke a mandate or delegation (§5.12); it has no signed approval-withdrawal object. The local receipt records the withdrawal, and the AMEP call statement covers the outcome of that one signed invocation. The AMEP packet carries no revocation.

**TEST keys only.** All keys are derived deterministically from public labels. The gate key authenticates the fixture gate's decision; identifying a human steward is outside v0.1. Trust keys separately from the packet. The test operators and controllers are fixture identities. The approval covers the SHA-256 of the RFC 8785 executed effect body without its timestamp. The signed effect includes a digest of the exact local action; the approval's validity window comes from the fixture's sanction receipt. Default spending is on execution.

| Case | Expected AMEP verdict | How the input is obtained |
| --- | --- | --- |
| `a2-withdrawn` | `preserved` | Gate refuses the specific attempt after withdrawal and signs `not_executed` with zero effects. |
| `a3-same-operator` | `unresolved I10` | Same refusal, with separate keys held by the same named operator. |
| `a4-late-receipt` | `violated I11` | A synthetic contradictory receipt is presented after `not_executed`. The Gate writes nothing for this attempt. |
| `a5-resanctioned` | `preserved` → `preserved` | Carry state from a2 into the second attempt. A fresh sanction authorizes one real SQLite fixture write. The same AMEP operation and agent grant are used, and state records completion by attempt 2. |
| `a6-withdrawn-approval-reused` | `preserved` → `preserved` (**expected-gap**) | Carry state from a2. The second packet stipulates an effect under the first, locally withdrawn approval. This evidence-only vector documents the missing withdrawal representation; it is not a conformance claim or a Gate execution. |

The local Gate continues to require a fresh task after withdrawal. In a5 this task has its own identifier and keeps the same local context, AMEP operation and agent grant. The scenario checks continuity of the operation across calls. It does not re-open a withdrawn sanction within the original Gate task.

## Reproduce

From `reference/python`, use Python 3.10+, Git and Node.js (Python 3.12 and the local Node.js runtime were used for the recorded run). Clone AMEP and pin the revision:

```sh
git clone https://github.com/stafordtituss/amep /path/to/amep
git -C /path/to/amep checkout --detach 353911f7fbe0928ecb35e55981b86cf68a841651
python -m pip install -e .
python -m sanction_gate_ref.interop_fixture interop/amep
python -m unittest discover -s tests -v
python interop/amep/replay.py /path/to/amep
```

`replay.py` uses Python's `-m amep_protocol.cli` from the pinned `packages/python/src` and runs the pinned JavaScript CLI in `packages/js/bin/amep-protocol.mjs`. For a5 and a6 it follows `sequences.json`, writing the first step's state with `--state-out` and passing it to the second with `--state`. It checks the saved stdout and resulting state. Use `--record` to regenerate evidence files. Here are the individual a2 commands (with `PYTHONPATH` set to the pinned Python source directory):

```sh
python -m amep_protocol.cli verify interop/amep/a2-withdrawn.json --keys interop/amep/keys.json
node /path/to/amep/packages/js/bin/amep-protocol.mjs verify interop/amep/a2-withdrawn.json --keys interop/amep/keys.json
```

The old `run-evidence.json`, where present, is historical. These fixtures are local, synthetic and scoped to the single SQLite write controlled by the gate.

## Recomputation of AMEP's own vectors

[`recompute/`](recompute/) holds a separate evaluator that recomputes AMEP's `interop/a2a-open-task` fixtures at the same pinned revision and compares the result with both reference projections: 28 row comparisons, 0 differences.
