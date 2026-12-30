# SCAB 2.0 • Phase 16D final blind evaluation

**The source audit and technical verification are complete. Blind recovery performance is unmeasured.** The supplied files contain 1,405 agent tasks. The two local reserves contain 593 contract documents. No record met the locked conditions for an independently verifiable broker trial. The [one-time schedule](phase16d/schedule.json) closed with zero eligible jobs, zero broker executions, zero interruptions and zero technical reruns. A recovery percentage, including 0%, would be misleading.

The last independent validation remains **39/180 (21.67%)** for B0 and B5 on the earlier implementation. The accelerated B5 result of 300/340 (88.24%) belongs exclusively to controlled development. The data provide no final estimate of an improvement over validation.

## Freeze and custody

The [preregistration](phase16d/preregistration.md), [144 file hashes and settings](phase16d/freeze.json), [runtime](phase16d/runtime.json) and [fixture isolation receipt](phase16d/isolation.json) were committed at `fb67851145de17b76470e2353729e55b6d1629a9` before final source access. This descends from `cd42ae0` and engineering commit `e9485dc`. The [frozen protocol](PHASE_16D_EVALUATION_PROTOCOL.md) governs this run. The final branch is `codex/phase16d-final`. Its only additions are evaluation reporting, audit utilities and artifacts.

B0 deterministic, B1 exact memory, B2 structural, B3 Node2Vec, B4 hybrid and B5 experimental fusion retained their original settings. No changes to thresholds, ranking, retrieval grants, recovery logic, embeddings or evidence. The two-attempt ceiling, .65 confidence gate, two verified observations, .80 similarity cutoff and disabled provider and learning controls remained in force. Ranking confidence is heuristic. No probability model was fitted. Checksums matched after the audit.

Source files were read locally. The audit used field names and public input projections. It did not evaluate hidden expected values, use gold actions to build requests, execute archive code or send any testing material to a broker, provider or graph. File digests establish local identity and stability. They do not supply independent oracle custody or upstream certification. The compatibility audit and rendering utilities were written after observing input formats. The decision rules and recovery implementation were locked beforehand.

## Eligibility

| Source | Original | Accepted | Rejected | Newly quarantined | Independently eligible |
|---|---:|---:|---:|---:|---:|
| ToolMisuseBench public | 1,200 | 0 | 1,200 | 0 | 0 |
| Tool Errors | 40 | 0 | 40 | 0 | 0 |
| Tau-Bench airline | 50 | 0 | 50 | 0 | 0 |
| Tau-Bench retail | 115 | 0 | 115 | 0 | 0 |
| Reserved provider contracts | 150 | 0 | 150 | 0 | 0 |
| Reserved version contracts | 443 | 0 | 443 | 0 | 0 |
| Other frozen final scenarios located | 0 | 0 | 0 | 0 | 0 |

Rejection means the unit lacks a broker-level trial. Incompatibility takes precedence over overlap flags. No otherwise compatible case remained for quarantine. Previously quarantined Phase 16A documents (616) remain outside the two reserves. The archive's 165 legacy declarations and 520 train/dev tasks were comparison material only. No additional final manifest was found in the checkpoint or project evaluation outputs. Earlier pilot, development, calibration, independent validation and review samples were excluded from the final population.

- **ToolMisuseBench.** 1,200 distinct task IDs across CRUD (324), retrieval (324), files (282) and scheduling (270). There were 207 clean tasks, 795 with one fault and 198 with two. An agent goal, available tool schemas and a conditional failure plan cannot establish which HTTP request failed or the exact acceptable retry and resulting ledger. Choosing a tool call would introduce a new task.
- **Tool Errors.** 40 distinct episode IDs, ten each in invoicing, email, calendar and inventory. Metadata includes nine schema drifts, seven committed timeouts, seven permanent failures, seven transient 500s, six partial successes and four rate limits. A prompt and operation key do not specify a registered wire contract or provide independent side-effect verification. The expected field was excluded from analysis.
- **Tau-Bench.** Static inspection counted Task declarations in the explicit airline and retail test modules. The archive includes agent workflows and domain services, but no pinned translation from the user objective to one failed broker request with an independent two-call oracle. Reference action sequences cannot serve as public inputs. The bundled license header says MIT. Licensing of the standalone JSONL files was not established.
- **API reserves.** The original APIs.guru archive matched the Phase 16A digest. Each reserve reference resolved to archive metadata. These are contract descriptions without observed failures, permitted corrections and independent outcome evidence. Creating new scenarios from them would violate the requested evaluation design.

[Source counts and SHA-256 values](phase16d/dataset_eligibility_report.json) · [Leakage audit](phase16d/leakage_audit.json)

## Independence and contamination

**ToolMisuseBench has strong template exposure.** Against 6,000 training tasks there were zero exact public projection matches, 413 literal instruction matches, 1,195 normalized domain-instruction matches and 1,199 token Jaccard matches at or above .80. All 1,200 matched a training template defined by domain, toolset, difficulty, tool schemas, fault plan and budget. The same 1,200 matched templates in the 900-row dev split. Within the public file, 441 distinct templates account for 759 repeated memberships. This is evidence of shared generation conventions. It does not establish identical hidden answers.

No Tool Errors prompt matched prior ToolMisuseBench text or reached the token threshold. Within Tool Errors, eight rows repeated a normalized prompt and five repeated a metadata template. Tau-Bench had one repeated domain-instruction pair and four repeated normalized templates. Of 165 explicit test tasks, 157 matched legacy domain-instruction pairs and all 165 reached the token threshold against legacy views. None reached it against the archive's retail train/dev instructions. Identical field layout alone is weak evidence.

All six reserved providers were absent from development contracts. The 150 provider documents and 443 version documents had zero matching development record IDs, whole-contract structural signatures or service-version pairs. Within those reserves, 34 and six structural memberships respectively repeated. Of the 443 reserved versions, 314 had a development service sibling, 129 did not. A distinct version digest is not evidence of a later release. The comparisons use hashed projections and public text where comparable. There is no complete cross-format semantic test for paraphrases, shared business concepts or partial route overlap.

Thus familiar-template agent tasks and unfamiliar-family contract references both exist. **Neither group contains an executable broker cohort.** Novelty and compatibility are separate.

## Performance and hypotheses

[Per-source B0–B5 metrics](phase16d/final_evaluation_metrics.json) · [Paired comparisons](phase16d/strategy_comparison.json) · [Graph attribution](phase16d/graph_contribution.json) · [Statistical analysis](phase16d/statistical_analysis.json) · [Exclusions](phase16d/failure_analysis.json)

All final performance cells are unavailable. There are no eligible pairs, independently relevant queries or clusters. No McNemar test, confidence interval, bootstrap, retrieval ranking, probability diagnostic or resource comparison can be computed. The published null fields distinguish absence of evidence from a measured zero. All six hypotheses are inconclusive on final data. See the [research summary](SCAB_RESEARCH_SUMMARY.md).

## Technical verification

| Check | Observed result |
|---|---|
| Backend and integration | 484 passed in 326.39 seconds, 3 deselected |
| Sustained workload | Passed the 122-request, 183-dispatch test including 61 recovered requests |
| Migration verification | Passed on disposable PostgreSQL |
| Deployment checks | Six passed |
| Frontend | Production build, lint and types passed, 18 static pages generated |
| Browser | Local headless Chrome smoke completed with mocked writes, mobile and viewer checks |
| Evaluation isolation | 24 development demo jobs, five write barriers, unchanged snapshots, zero pipeline errors |

The three excluded cases reconstruct independent validation data or its queued-write and broken-stream examples. The Phase 3 archive path was substituted only in a disposable test copy. The demonstration preceded final access and did not contribute performance observations. Both temporary database servers and the loopback preview were stopped. Existing databases and prior checkpoints were preserved. No external deployment, GitHub publication, paid providers or new infrastructure. Additional expenditure was ₹0. Human review remains deferred and synthetic labels remain provisional.

## Publication package

[Figures in SVG and PNG](phase16d/publication_charts/) · [Reproducibility](phase16d/reproducibility_guide.md) · [Demonstration](phase16d/demonstration_guide.md) · [Limitations](phase16d/known_limitations.md)

![Historical recovery and empty final cohort](phase16d/publication_charts/10_evidence.png)

**Stop at Phase 16D.** No additional optimization, synthetic replacement or testing phase was initiated.
