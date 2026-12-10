# Proposal: bind an AMEP withdrawal to a Sanction Gate receipt

Proposed profile only. AMEP 0.3.28 core does not interpret this field. Keep `target` as the AMEP approval id in the packet. A signed withdrawal may additionally carry a reference to the exact external evidence:

```json
{
  "x-sg-withdrawal-receipt": {
    "uri": "https://example.org/receipts/withdrawal-42.json",
    "sha256": "<64 lowercase hex characters>"
  }
}
```

The reference is inside the AMEP revocation's signed body. The digest is SHA-256 over RFC 8785 JCS of the **entire parsed Sanction Gate receipt**, including its proof, encoded as UTF-8 without a BOM or trailing newline. The URI locates a single immutable JSON receipt. The digest binds the object; URL ownership and HTTP success do not establish the receipt's provenance. Do not hash the response bytes, wrapper, an extracted field, or a rendering.

Verification:

1. Verify the AMEP withdrawal signature, signer standing, target and ordering under §§5.10.2 and 5.12. The external reference contributes a cross-system linkage claim, separate from the AMEP ordering decision.
2. Resolve the authorized URI or use an offline copy. Require one valid I-JSON object, without duplicate members or non-finite numbers. Canonicalize the whole object and compare the computed digest with the signed reference.
3. Verify the Sanction Gate signature under its specified profile and an independently trusted gate key. Test fixtures use the domain separator `SG-TEST-receipt/1` and verify the proof over the canonical receipt body **without** its proof. The outer reference digest includes that proof and therefore binds this exact signed receipt.
4. Check `outcome: open`, the withdrawal basis, and `supersedes`. Resolve and verify the superseded issuance receipt. Check its receipt ID, sanction identity and proposal hash against the withdrawal receipt and the independently established mapping for the AMEP approval named by `target`. A matching digest alone cannot prove those records describe the same decision.
5. Report the linkage independently: verified, contradicted (e.g. digest or target binding differs), or unresolved (e.g. unauthorized fetch, missing issuance receipt or key). Where the application requires the linkage, an unresolved link blocks reliance on that linkage. An optional missing reference does not alter AMEP's native result.

A receipt timestamp is evidence from its signer. A portable ordering claim still requires AMEP's clock bounds, time evidence or the relevant log. Profiles should define the permitted URI resolution policy before enabling network retrieval. TEST keys demonstrate mechanics and carry no claim about human identity.
