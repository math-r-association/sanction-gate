# A5 · pre-run expectations

Frozen before receipt generation and before running the AMEP checker. SG base: `27cc95074266742191b96198be5213af8b29aa75`. AMEP PR head: `92533fec553b8d95c5c982d45cb537a5f69f51b7`. The SG v1 fixture emits its native schema and uses the published TEST-only keys. All URI resolution is offline.

| Case | Profile expectation | Pinned PR code prediction |
|---|---|---|
| `native_matching` | `verified` | `contradicted`, native withdrawal basis is `withdrawal-acknowledged` |
| `native_one_byte` | `contradicted` | `contradicted`, whole-receipt digest mismatch |
| `native_uri_unavailable` | `unresolved` | `unresolved`, reference present but receipt missing |
| `native_no_reference` | `absent` | `absent`, optional member omitted |
| `native_issuance_missing` | `unresolved` | `contradicted`, basis check precedes issuance resolution |
| `native_reissuance_as_withdrawal` | `contradicted` | `contradicted`, receipt is admitted rather than open |
| `control_compatible_schema` | `verified` within the synthetic compatibility control | `verified` |
| `control_signature_not_checked` | `unresolved` | `unresolved` |
| `control_issuance_signature_invalid` | `contradicted` under the proposed full SG-chain check | `verified` if the checker is given only the true withdrawal-signature result |

An inaccessible URI is deliberately kept distinct from an absent optional member. The positive compatibility control is a separately signed synthetic projection, never a replacement for the unmodified native receipt. Signed native issuance, withdrawal and a fresh issuance will be verified with SG's own verifier. The reference digest uses RFC 8785 JCS of the full signed receipt and must match the AMEP checker on all unchanged SG objects. One changed hex character in the withdrawal proof must fail both native signature verification and digest equality. Upstream's own nine committed cases are expected to pass on the pinned code.
