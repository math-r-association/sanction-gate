# The Sanction Gate: Errata and Position Note to Version 0.3

**Date:** 11 December 2026
**Applies to:** The Sanction Gate, Version 0.3, Public Research Draft (DOI 10.5281/zenodo.22740215)
**Status:** Non-normative note. Version 0.3 remains published unchanged; the corrections below will be incorporated in Version 0.4.
Association Math.R, Monthey (VS), Switzerland, CHE-382.094.724. Licence: CC BY 4.0.

---

Version 0.3 was published to be attacked. Since publication, public review in a2aproject/A2A#2250, the issues opened on this repository, the cross-checks with the Agentic Mandate Evidence Protocol (a2aproject/A2A#2585), and our own survey of related work identified claims that were stronger than the evidence supports. This note records them.

## E1. The scope claim is narrowed

Sections 2 and 11.1 describe bounded human authorisation as a missing primitive and as a gap the wider agent ecosystem has left open. That description is withdrawn.

Several published efforts already define portable, cross-organisational evidence of human authorisation for agent actions: the AP2 Agent Authorization Framework (version 0.2), which provides human-approved mandates, independent verification and verifier-issued receipts, and explicitly anticipates use beyond payments; Verifiable Intent; the experimental OID4VP authorization extension for A2A; the Agentic Mandate Evidence Protocol (AMEP), including its signed withdrawal of approval; and the accept, decline and cancel responses of MCP elicitation.

What this specification contributes is narrower. It contributes **policy semantics** (reversibility classes, the R2 default, structural separation, reservation, the R3 delay and the emergency budget) and a set of **verification semantics**, which Version 0.4 will state as separate verdicts rather than a single result.

## E2. The guarantee is stated precisely

A sanction record is **verifiable evidence of an attributed authorisation event**. It establishes, at most, that an identified issuer attests that a named steward made a recorded decision about an exact proposal at a recorded time. It does not establish that the steward understood the consequences, that the decision was free of pressure, or that the steward's authority was still current when the action took effect. Invariant I12 and Section 9.7 already point in this direction; this note makes the limit explicit for every part of the document.

## E3. The erasure claim in I6 is withdrawn

The sentence in I6 stating that the design *permits an immutable trace to coexist with a right to erasure under the GDPR and the Swiss nLPD* is withdrawn as stated. Steward identifiers, relations, timestamps and hashes of personal content can themselves remain personal data. Compatibility with erasure depends on what a record contains, to whom it is disclosed and how long it is retained; no field layout guarantees it.

Version 0.4 will separate a durable core (proposal commitment, decision class, validity interval and opaque references) from an erasable evidence layer holding identity and supporting evidence. It will use purpose-bound steward identifiers in place of globally stable ones, and chaining scoped to the relying parties that need it in place of a global `prev_receipt`. After erasure, a verifier must report the identity of the steward as unavailable rather than claim full verification.

## E4. Absence of sanction is not a human refusal

Invariant I10 (*silence is refusal*) is correct about effect and imprecise about record. Absence of sanction prevents an action from taking effect: the gate fails closed. It does not create a record that a person refused.

Version 0.4 will reserve `refused` for an explicit decision by a steward, and will record a pending request, a dismissed request, an expired request and a policy denial as distinct outcomes. This resolves the inconsistency between I10 and `outcome: open` raised in this repository (issue #1).

## E5. Currentness is checked at the point of effect

The validity window of I9 does not prevent a sanction withdrawn after it was issued from being used. Version 0.4 will require the executing party to perform the revocation check, the state check and the single-use consumption of the sanction together with the action itself. A withdrawal acknowledged before the action is committed prevents it; a withdrawal after commitment cannot undo it. An implementation whose target system cannot take part in that ordering must declare that it does not prevent stale authority (issue #2).

## E6. Terminology and structure

To avoid collision with established vocabulary, Version 0.4 will use **sanction evidence** where Version 0.3 says *receipt* (AP2 uses *Mandate Receipt* for a different object) and will avoid the term *mandate*.

The A2A binding will be restructured as a self-contained **Sanction Evidence Profile** under the Apache License 2.0, so that it no longer depends normatively on a document under a different licence. This specification will continue as the **policy profile** that produces such evidence. The experimental reference implementation in `reference/python/` makes no conformance or human-identity claim and is not affected by this note.

## E7. Related work

Section 12 omitted the following, which Version 0.4 will discuss: the AP2 Agent Authorization Framework and AP2 version 0.2; Verifiable Intent; the A2A experimental OID4VP authorization extension; the Agentic Mandate Evidence Protocol; MCP elicitation; OAuth 2.0 Rich Authorization Requests (RFC 9396); GNAP (RFC 9635), in particular its discussion of revocation limits; OpenID for Verifiable Presentations; and the W3C Verifiable Credentials Data Model 2.0.

---

Comments and falsifying evidence remain welcome through the repository issues or admin@mathr.ch.