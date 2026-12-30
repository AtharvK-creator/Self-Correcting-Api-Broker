# SCAB research summary

**Research question.** Can contextual evidence improve verified recovery without compromising safety or adding excessive cost? Phase 16D found no independently executable final cases. Final support and refutation sets are empty. All six questions remain open.

| Hypothesis | Historical evidence | Final verdict |
|---|---|---|
| H1 · B5 improves recovery over B0 | Development had 40 B5-only wins and zero B0-only wins among 340 recoverables. Earlier independent validation had identical 39/180 results. | Inconclusive |
| H2 · Verified memory adds recoveries | Twenty of the 40 extra wins used exact local history. The earlier independent inventory had zero matching operations. | Inconclusive |
| H3 · Transfer helps unfamiliar operations | Twenty additional development wins used explicitly granted siblings. The source and target shared a controlled vocabulary. No evidence for unrestricted transfer. | Inconclusive |
| H4 · Node2Vec beats structural retrieval | B2 and B3 each verified 40/340 development recoveries with single matching recipes. That does not establish a ranking advantage or equivalence. | Inconclusive |
| H5 · Precision and abstention survive increased coverage | Development precision was 300/320 for B5 and 260/280 for B0. Both abstained correctly on 160/160 negatives. Earlier validation had one late claim per arm. | Inconclusive |
| H6 · Incremental resource cost | Development P50 was 430.38 ms for B5 and 392.76 ms for B0. The 37.62 ms difference of medians is descriptive. CPU and memory were measured jointly. | Inconclusive |

## What the studies show

Fresh calibration, independent validation and subsequent engineering used different synthetic inventories. The first verified 252/252 recoverable cases per B0 and B5. The second verified 39/180, all retries, with 0/140 command repairs. The engineering study verified 300/340 B5 recoveries, including 260/300 edits. The last result used a new implementation and compatible development conventions. Neither a longitudinal gain nor a real-world performance estimate follows.

The independent limitation is substantive. A correct agent task can require several business operations. The broker judges a specific failed command and at most one correction. Selecting that failed command from a hidden reference sequence would change the experiment.

[Final report](PHASE_16D_FINAL_REPORT.md) · [Historical metrics](accelerated/metrics.json) · [Independent evidence](phase16c3/independent_validation_metrics.json)
