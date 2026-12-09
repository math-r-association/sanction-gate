# Contributors

Sanction Gate is written by Oleg Frolenko (Association Math.R). Much of what it gets right came from other people: cases from systems they run, careful reviews of the binding, and independent encodings of our questions. Each entry links to the public record. Being listed credits a contribution; it does not imply endorsement of Sanction Gate.

To be added, or to change how you are described, open an issue or a pull request.

## Cases from running systems

- **Heaviside479** (HandoffProbe): the stale-authority case, a sanction that was valid when recorded but is no longer current when the protected effect is about to happen, with the vector *sanction admitted → action held → sanction withdrawn or superseded → same action resumes → zero protected effects* ([A2A #2250](https://github.com/a2aproject/A2A/issues/2250#issuecomment-5764343554), [#2](https://github.com/math-r-association/sanction-gate/issues/2)). The reference implementation tests this case.
- **sunwindy91**: three paired scenarios from an agent-side gate in daily use: a weaker class must not absorb a re-formulated action ([#5](https://github.com/math-r-association/sanction-gate/issues/5)), enforcement absent from the execution path must stay visible as a failure ([#6](https://github.com/math-r-association/sanction-gate/issues/6)), and an allowance must not survive its validity window ([#7](https://github.com/math-r-association/sanction-gate/issues/7)); and the choice to hold back an implementation until the cases were agreed ([A2A #2250](https://github.com/a2aproject/A2A/issues/2250#issuecomment-6092930229)).
- **gomission**: recovery of a single-use allowance after a lost acknowledgement or outcome record, counting dispatch admission rather than only a confirmed effect ([#4](https://github.com/math-r-association/sanction-gate/issues/4), [A2A #2250](https://github.com/a2aproject/A2A/issues/2250#issuecomment-6094899263)).
- **Karim-Akkari**: the superseded-proposal case from a production MCP server in front of an ERP, where a steward approves P1 after the system has accepted P2 as its replacement ([A2A #2250](https://github.com/a2aproject/A2A/issues/2250#issuecomment-7291510143)).

## Reviews of the binding

- **jarrettdustinqq**: grounding the use of `AUTH_REQUIRED` in the A2A in-task authorization rules (§7.6), and two boundaries in the binding: activation precedes sanction handling, and pending is not terminal refusal ([A2A #2250](https://github.com/a2aproject/A2A/issues/2250#issuecomment-5773875634)).
- **chgaowei** (Agent Network Protocol): a correction to how the proposal described ANP, and a proposal to give receipts a portable principal through steward and agent DIDs ([A2A #2250](https://github.com/a2aproject/A2A/issues/2250#issuecomment-5770651920); open as [#3](https://github.com/math-r-association/sanction-gate/issues/3)).

## Independent encodings and runs

- **Staford Titus Selvaraj** (AMEP): encoded our two open-Task cases as signed AMEP packets and ran both AMEP reference verifiers on them, which changed AMEP's statement rule from terminal-state to per-attempt ([A2A #2585](https://github.com/a2aproject/A2A/issues/2585#issuecomment-7538741678), [interop/a2a-open-task](https://github.com/stafordtituss/amep/tree/353911f7fbe0928ecb35e55981b86cf68a841651/interop/a2a-open-task)).
