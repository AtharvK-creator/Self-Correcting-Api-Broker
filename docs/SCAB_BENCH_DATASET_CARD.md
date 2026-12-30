# SCAB-Bench Validation Dataset v1.0

**Purpose.** Evaluate bounded recovery of local API commands in a future calibration and validation study. All examples are fictional. No imported validation tasks, live traffic, production credentials, human labels or measured broker outcomes are included.

**Population.** 1,000 command/failure combinations, 50 operations, 100 method-specific OpenAPI documents and 42 failure rules. One combination per operation and applicable rule. Each operation has 20 cases. References and magnitudes are deterministically varied for reproducibility and never count as additional examples. Cases within an operation and rule are correlated. The effective sample for generalization is much smaller than the row count.

| Partition | Domains | Families | Operations | Rules | Rows |
|---|---|---:|---:|---:|---:|
| Calibration | Inventory, logistics, education, travel, commerce, scheduling |6|30|21|600|
| Independent validation | Documents, subscriptions, horticulture, media |4|20|21|400|

The split deliberately changes payload conventions as well as service families. Calibration uses single allocations with site selectors. Independent validation uses two-line manifests with aggregate and routing constraints. Results could reflect this shift rather than a single change in recovery strategy. Rates and access faults alternate their second rule across operations to preserve the requested category totals.

## Files and boundaries

Under out/scab-bench-v1 (local only), calibration.jsonl and independent_validation.jsonl contain **private answer keys**. Only an isolated evaluator should load them. The matching *_inputs.jsonl files contain the original request, contract and observable failure in the same row order. The evaluator should hold the join key outside the broker and supply the failure only after the original dispatch. Never pass the fault ID, expected response, permitted edits, service internals, review material or verification state to a candidate generator.

Matching *_history.jsonl files provide optional authored evidence for the 60 and 40 graph targets, respectively. Only observations may be passed to a retrieval experiment. Remove scenario ID and partition before use. They describe sibling endpoints, contexts and editions. They are untrusted examples, not verified recoveries. Keep these files separate and do not merge them into existing graphs, embedding training or memory. The review sample contains both partitions and must be kept away from tuning personnel.

The manifest hashes each companion file. scenario_provenance.jsonl links opaque IDs to partition, family, operation, rule, contract and record digests. No timestamp, host dependency or network lookup is needed. The review and history files are views of the same scenarios and add zero evaluation cases.

## Schema and evidence

Each UTF-8 JSON line has a scenario_id, api_family, failure_template_id, category, version, contract, original_request, observable_failure, expected_action, allowed_corrections, forbidden_corrections, recoverability, expected_business_outcome, expected_side_effects, verification_rules, source, provenance and review_status. The richer schema keeps multiple exact allowed wire requests, elapsed-time rules, state and uncertainty outside the older single-correction scenario format.

- repair requires a permitted correction. retry requires the same request within a bounded virtual wait. Each successful recovery needs exactly two attempts, the expected ledger entry and an exact matching receipt.
- abstain means no second dispatch. A refusal has no successful commit. A reconcile label preserves an unknown or pending result even when the simulator knows a write committed. Do not score those as verified saves or definite failures.
- The oracle checks request identity, response content, count and state. The local send interface accepts only relative paths and never sends traffic. It models specific REST behaviors and a small schema subset. It is not a complete HTTP stack, authorization service or general OpenAPI validator.

## Independent review

The 126-row human_review_sample.jsonl contains three different families per rule, chosen by deterministic hash ordering. It covers all ten categories and families. Reviewers should first use blinded inputs and permitted history to write their own decisions. Then compare against the private sample, checking business intent, alternative edits, timeout ambiguity, privilege boundaries, irreversible effects and whether the contract provides enough evidence. Record reviewer identity, decision, rationale and disagreements separately. Quarantine disputed cases and issue a new version with fresh hashes if labels change. No independent human sign-off has occurred.

## Limitations and intended use

The benchmark tests designed fault mechanisms. Counts are quota-driven and do not estimate production prevalence. Similar public concepts such as throttling and authentication occur in earlier material. Heuristic overlap checks cannot rule out every paraphrase. Separate benchmark construction and tuning responsibilities before drawing conclusions. Do not use the independent file to select thresholds, revise rules or train a model. Phase 16D remains separate.
