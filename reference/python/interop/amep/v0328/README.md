# AMEP 0.3.28: signed approval withdrawal

This is a versioned companion to the A3 evidence in the parent directory. It uses [AMEP PR #147](https://github.com/stafordtituss/amep/pull/147) at `d426aecd058b4c0fe088c3908ce1616d23e542cc` and only reproducible, synthetic TEST keys.

The steward remains a separate approver. The root mandate now names TEST-steward in its signed `approval.by` (§5.10.1). Each approval has `issued_at` and explicitly spends at execution. The invocation, its signed digest, the gate's statements, and the effect bodies are taken unchanged from A3. The AMEP withdrawal is signed by the approval's own TEST-steward key, targets the approval id, and leaves the agent's delegation unchanged (§5.10.2). A4 adds no Gate execution path.

| Packet | AMEP 0.3.28 | Evidence |
| --- | --- | --- |
| a2 | preserved | The Gate signed a statement of non-execution for that invocation. |
| a3 | unresolved I10 | Executor and actor have the same named operator. |
| a4 | violated I11 | The contradictory test receipt remains decisive. |
| a5 | preserved | A new approval was consumed. The unchanged logical operation is done by attempt 2. |
| a6, withdrawal absent | preserved | With no withdrawal in evidence, the still-unspent approval is counted. |
| a6, ordered withdrawal | violated I8 | The signed withdrawal at 120 precedes the call at 200. The result blames the agent. |
| a6, order unknown | unresolved I8 | The reported times are 199 and 200. A 1-second margin fits within the 4-second combined declared skew. The gap is `ordering`. |

The a6 effect is a counterfactual evidence record inherited from A3. A4 does not submit it to the Gate. A5 and all a6 variants take the persisted verifier state from the corresponding a2 run. The a6 variants differ only in the withdrawal evidence; the attempt and effect are identical. The ambiguous timestamp is synthetic. The native withdrawal in a2 uses the local TEST withdrawal time encoded in A3, with no external receipt reference.

Running the unmodified A3 files on 0.3.28 preserves their verdicts. The old a5 and a6 approvals have no stated standing under §5.10.1 and are absent from both engines' `approvals_used`. JavaScript reports `no_standing` in `verdict.ignored`; Python's single-call JSON does not expose it in these cases. `recorded.json` saves both outputs, including those shape differences. The replay compares decision fields, gap details and carried state across engines and checks the full engine-specific record against the saved output.

## Reproduce

Run from `reference/python` with the same environment as the parent fixtures (Python, Node.js, Git and the packaged dependencies).

```sh
git clone https://github.com/stafordtituss/amep /path/to/amep
git -C /path/to/amep checkout --detach d426aecd058b4c0fe088c3908ce1616d23e542cc
python -m pip install -e .
python -m interop.amep.v0328.generate
python -m interop.amep.v0328.replay /path/to/amep
```

Add `--record` to the last command to save fresh engine responses and carried states. Expected exit codes for the underlying CLI are 0, 1 and 2 for preserved, violated and unresolved respectively. See the [receipt reference proposal](RECEIPT_REFERENCE_PROPOSAL.md) for a separate cross-protocol link.
