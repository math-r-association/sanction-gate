The substrate-neutral specification in `spec/` is licensed under **CC BY 4.0**; the separate A2A binding in `a2a-ext/` and the reference implementation in `reference/python/` are licensed under **Apache License 2.0**. No directory's licence applies to another.

# The Sanction Gate

A minimal specification for irreversible actions in mixed human-machine systems, published by Association Math.R, Monthey (VS), Switzerland (CHE-382.094.724).

This repository distributes the documents published at [mathr.ch](https://mathr.ch/). The site is the source of truth for this initial publication.

| Document | Version and status | Licence |
| --- | --- | --- |
| [The Sanction Gate](spec/v0.3.md) | v0.3 - Public Research Draft | [CC BY 4.0](spec/LICENSE-CC-BY-4.0.txt) |
| [A2A extension binding](a2a-ext/v1.md) | v0.1-experimental; extension URI ends in `/v1` | [Apache 2.0](a2a-ext/LICENSE-APACHE-2.0.txt), [NOTICE](a2a-ext/NOTICE) |
| [Reference implementation (Python, a2a-sdk)](reference/python/README.md) | 0.1.0.dev0 - experimental, synthetic operator fixture | [Apache 2.0](reference/python/LICENSE), [NOTICE](reference/python/NOTICE) |

**Errata (11 December 2026):** [corrections and position note to v0.3](spec/ERRATA-v0.3.md). The published v0.3 is unchanged.

**A2A extension proposal:** open for maintainer review — [a2aproject/A2A#2250](https://github.com/a2aproject/A2A/issues/2250).

The standalone specification is a research specification and protocol candidate, not a production standard. The A2A binding is an unofficial, experimental proposal, not endorsed by the A2A project or the Linux Foundation. The reference implementation in `reference/python/` is an experimental, synthetic fixture: it demonstrates the extension's behaviour on the official A2A Python SDK and makes no conformance or human-identity claim.

## Canonical sources and citation

- Specification: https://mathr.ch/spec/sanction-gate/v0.3
- Specification Markdown: https://mathr.ch/spec/sanction-gate/v0.3.md
- DOI linked by the specification page: https://doi.org/10.5281/zenodo.22740215
- A2A extension URI: https://mathr.ch/ext/sanction-gate/v1
- A2A binding Markdown: https://mathr.ch/ext/sanction-gate/v1.md

Where the documents differ, the standalone specification governs the primitive and the binding governs its expression in A2A. Future versions must retain distinct identifiers; do not silently replace an immutable published version.

## Feedback

Questions, objections and falsifying evidence are welcome through repository issues or admin@mathr.ch.

