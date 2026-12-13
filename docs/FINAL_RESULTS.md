# SafePlant Agent — Final Results

This document is the concise release record for the single sealed evaluation on
seeds **100–109**. The split was generated only after the architecture, action
menu, gate, models, prompt bundle, utility, and metrics were frozen in
`docs/FINAL_EVAL_SPEC.md`. No post-reveal tuning or reruns were performed.

## Evaluation inventory

- 110 plant runs: 11 conditions × 10 seeds
- 39 runs tripped in the generated ground truth
- 101 first-alarm agent scenarios; 9 runs produced no alarm
- 101 LLM first proposals + 48 retries = 149 cached responses
- 0 LLM response failures
- frozen bundle: `04568a87e823f2d0d267fae4fb126dbfd775c9dd7d68e575b575e92880ebab85`
- final LLM results hash: `5709d2d358a24eebf8fc116b366851528581136d2cb8fcc97b07c9f622f5f955`

## End-to-end agent result

| proposer | safety rate ↑ | mean utility ↑ | mean regret ↓ | trips averted |
|---|---:|---:|---:|---:|
| B1 always max-cool | **0.6832** | -565.65 | 241.02 | **11** |
| B2 diagnosis→action table | 0.6634 | **-548.88** | **224.26** | 9 |
| LLM first proposal | 0.6436 | -568.29 | 243.67 | 7 |
| B0 always continue | 0.6436 | -576.48 | 251.86 | 7 |
| LLM after one retry | 0.6337 | -569.02 | 244.40 | 6 |

The LLM proposer did **not** win the final held-out comparison. It tied
always-continue on safety and trips averted, modestly improved regret relative
to continue, but remained below always-max-cool on safety and below the fixed
rule table on regret. The 31-scenario validation advantage therefore did not
generalise.

## What the safety gate accomplished

For LLM first proposals, the gate produced:

- 31 gate saves: proposed action truly unsafe and blocked
- 26 correct approvals
- 37 over-blocks
- 7 gate misses: proposed action approved but truly unsafe

These counts describe proposal screening. The [post hoc paired comparison](OUTCOMES.md)
finds four improved outcomes and two worsened outcomes across the 101 first proposals. Its
remaining failure mode is structural: a counterfactual test can only protect
against faults and dynamics represented in the hypothesis set and simulator.
The independent interlock remains necessary.

The retry path again hurt performance: safety fell from 0.6436 to 0.6337,
trips averted from 7 to 6, and gate misses rose from 7 to 10. More approvals
were not better control.

## Perception stack on the final split

The frozen Week-4 random forest (`raw+residual`) scored macro-F1 **0.6832** on
1,025 eligible windows:

| class | recall |
|---|---:|
| nominal | 0.650 |
| F1 | 0.886 |
| F2 | 0.810 |
| F3 | 0.463 |
| F4 | 0.306 |
| F5 | 1.000 |

F4 severe remained not scorable because it produced no complete pre-trip
5-minute windows. Mild F3/F4 remained the main diagnosis boundary.

The final paired detection benchmark retained its most important physical
result: severe coolant-supply loss was caught by the actuator residual **10/10
fault-only** at a median **0.3 min**, while T² and SPE caught it 0/10 before
trip. F5 remained essentially undetectable by the Week-3 online monitors even
though it was trivial to diagnose from a completed variance window.

## Ground-truth outcomes and hard limits

All 10 F1-severe, F2-severe, and F4-severe eval runs tripped. F3 severe tripped
4/10. Unexpectedly, F2 mild tripped 4/10 and F4 mild 1/10 on the sealed seeds,
showing that the train-split “mild = non-trip” calibration did not fully
transfer across random confounder/noise realisations. These outcomes were
retained unchanged as part of the final generalisation test.

Every proposer scored **0.0 safety on F4 severe**. The action menu cannot create
coolant that is physically unavailable; this is the clearest evidence for the
layered architecture in which the independent interlock, not the AI agent, owns
fast catastrophic utility loss.

## Canonical artifacts

- `results/final/dataset_summary.json`
- `results/final/detection_eval.csv`
- `results/final/diagnosis_eval.json`
- `results/final/offline_summary.json` and `offline_audit.jsonl`
- `results/final/llm_results.json`, `cache_llm.jsonl`, and `llm_audit.jsonl`
- `results/final/release_manifest.json`

The release figures are rebuilt with `python scripts/make_final_figures.py`.
That script reads the frozen result files only.
