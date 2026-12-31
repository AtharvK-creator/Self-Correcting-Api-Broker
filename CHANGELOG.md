# Release history

## SCAB 2.0.0

- Original SCAB code released under the [MIT License](LICENSE). Third-party components retain their own terms.

- [Response verification](docs/RESPONSE_VERIFICATION.md) checks calendar and pattern constraints before confirming recovery. Uncertain outcomes receive reconciliation guidance and no positive memory credit.
- Sustained-load generator respects both elapsed time and the rolling quota clock after clock corrections. Production limits are unchanged.
- Bounded contract repair, scoped recovery memory, verification and operational controls.
- Next.js console with request timelines, recovery cases, graph inspection and optional synthetic traces.
- PostgreSQL migrations, isolated workshop, test launcher, and deployment checks.
- Synthetic studies and final eligibility audit with no eligible blind trials.
- Node2Vec installation compatibility pin, synchronized package and health versions, and manual opt-in image delivery.

The phase numbers and short hashes below refer to research checkpoints retained privately for provenance. The public version is a single snapshot on the original engineering MVP.

## Research checkpoints

- 877d9af — Phase 16D eligibility audit, zero independent trials.
- fb67851 — Final research protocol and runtime lock.
- cd42ae0 — Accelerated synthetic development comparison.
- e9485dc — Deadline handling, contract repairs and offline evaluation tooling.
- f9ea916 — Frozen independent synthetic validation.
- 4a1d19d — Fresh calibration and execution adapter.
- fefc2c5 — Contract and transfer experiments.
- f4c9948 — Rolling retry window and contract remediation.

See docs/ for the study reports and evidence boundaries.
