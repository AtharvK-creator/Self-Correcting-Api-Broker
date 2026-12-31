# Response verification and reconciliation

A successful HTTP status may arrive after an operation has already committed. A missing or invalid receipt cannot justify replaying that operation. The broker checks the original response and the response to an authorized correction using the same contract.

| Observation | Audit verification | Operator action |
|---|---|---|
| Contract passes and sufficient positive evidence exists | `verified` | Inspect the recorded effect. Only a verified correction may reinforce positive memory. |
| A supported response constraint fails | `response_schema_mismatch` | Treat the receipt as invalid and the remote effect as uncertain. |
| Unsupported constraint, unresolved reference, insufficient evidence or exhausted validation budget | `unconfirmed` | Obtain independent evidence before deciding what happened. |
| HTTP 202 or a recognized pending state | `pending` | Wait for completion or use authorized status polling. |
| Explicit business rejection | `business_failure` | Inspect the rejection. A transport success alone does not override it. |

A failed original verification on 2xx stops at one dispatch. An invalid corrected receipt ends the second attempt without success credit. The API includes a broker message and a `reconciliation_required` flag. Copy the correlation ID, open **Reconciliation** and check the authoritative upstream record. If you lack review access, give the reference to an authorized reviewer. Never use a new correlation ID merely to repeat an uncertain write. Resolution and status polling do not promote recovery memory.

## Supported evidence

The bounded JSON projection checks types, required properties, declared dependencies, enum digests, numeric bounds, lengths, arrays, nested objects and supported composition. Response validation also checks Gregorian calendar dates, offset-bearing times and date-times, canonical hyphenated UUID syntax and signed 32/64-bit integer bounds. The temporal subset requires seconds and rejects leap seconds. Responses declaring only a non-JSON representation remain unconfirmed.

For patterns the importer recognizes one anchored ASCII character class using A-Z, a-z, 0-9 or underscore, with optional +, *, ?, {n} or {n,m} repetition. For example, `^[A-Z]+$` accepts ABC and rejects 123. The broker checks characters and bounds directly. It never runs an arbitrary imported regular expression. Unsupported patterns are recorded as unsupported without storing their literal content. Unresolved or ambiguous schema references cannot be treated as evidence, including under negation.

A version-specific success rule still needs the applicable response schema to pass. Without such a rule a bare required key, an empty array or a missing receipt type is insufficient by itself. Existing explicit Boolean success signals can still confirm responses without a restrictive receipt contract. Where business correctness depends on a specific effect, register an explicit verification rule and use destination-side idempotency.

## Existing installations

No migration or automatic rewrite is included. Legacy projected schemas can carry only an unsupported marker where pattern text was discarded. These cannot validate the original pattern. Review and reimport the authorized contract as a new version to use the supported subset. Review prior positive cases for affected versions against independent receipts before trusting them. A prior success counter cannot prove that a discarded constraint was met.

See [validation](../backend/app/broker/contracts.py), [bounded checks](../backend/app/broker/evidence.py), [import projection](../backend/app/registry/importers.py) and [end-to-end tests](../backend/tests_integration/test_response_evidence.py).
