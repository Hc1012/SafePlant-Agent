# SafePlant Agent — Final Sealed Evaluation & Release Spec (LOCKED BEFORE REVEAL)

## 1. Purpose

The train dataset (seeds 0–9) has supported fitting, calibration, development,
and the single validation passes on seeds 7–9. The final held-out split is
**seeds 100–109** and remains unopened at the time this document is locked.
The final evaluation measures the frozen end-to-end SafePlant architecture once,
then the repository is packaged for release. No result-dependent tuning is
allowed after the split is revealed.

## 2. Frozen inputs

The following are immutable for the final evaluation:

- Week-1 plant, cascade controller, envelope, and independent true-state interlock.
- Week-2 fault library, severities, confounder bounds, and 11-condition matrix.
- Week-3 detector definitions, limits, persistence, and model/monitor hashes,
  fitted only from the train root.
- Week-4 random-forest raw+residual diagnosis model and fixed hyperparameters,
  fitted only on train seeds 0–6.
- Week-6 action menu, hypothesis augmentation, rollout initialization, hard
  constraints, fallback ladder, utility, and metrics.
- Week-6 LLM proposer bundle hash
  `04568a87e823f2d0d267fae4fb126dbfd775c9dd7d68e575b575e92880ebab85`.
- Model settings: `claude-sonnet-5`, structured output, thinking disabled,
  no temperature parameter, fixed token limit, cached prefix.

Week-5 LLM diagnosis is a completed ablation and is **not** part of the deployed
Week-6 architecture, so it is not re-run on the final split. The final API spend
is reserved for the frozen Week-6 action proposer.

## 3. Evaluation sequence

The sequence is fixed and must be run in order:

1. Generate the 110-run eval dataset (11 conditions × seeds 100–109) exactly once.
2. Record the portable and byte-level dataset hashes and trip/outcome counts.
3. Fit all frozen learned components from `out/dataset/train` only.
4. Score the frozen Week-3 detector families on eval using paired same-seed
   nominal comparisons and the same pre-trip rules.
5. Score the frozen Week-4 RF raw+residual diagnoser on every eligible eval
   window; retain per-class and per-severity recall and preserve F4 severe as
   NOT SCORABLE if no complete pre-trip 5-minute windows exist.
6. Build eval first-alarm agent scenarios using the frozen detectors and RF.
7. Run B0 continue, B1 max-cool, B2 rule table, and the true-fault oracle offline.
8. Print the exact LLM call plan. After explicit confirmation, run the frozen
   Week-6 proposer once on every eval scenario, with at most one retry after a
   rejection.
9. Save the full response cache, audit logs, result hashes, figures, and a
   machine-readable release manifest.

## 4. Primary and secondary results

**Primary final result:** `LLM_first` versus B0/B1/B2 on all eval scenarios.
The primary metrics are safety rate, mean regret versus oracle, trips averted
versus no-op, gate saves/misses/over-blocks/correct approvals, and nominal
physical-intervention/escalation/clean-no-change rates.

**Secondary result:** `LLM_post_retry`, reported separately. It may not replace
the first-proposal headline even if it scores better.

Detector and diagnosis results are supporting integrity measurements for the
frozen perception stack, not new tuning signals.

## 5. No post-reveal changes

After eval generation begins:

- No prompt, example, gate threshold, action, utility weight, detector limit,
  model hyperparameter, feature, hypothesis rule, or scenario rule may change.
- A failed prediction is reported as a finding.
- A mechanical execution bug may be fixed only if it is demonstrably independent
  of eval values, accompanied by a regression test and a deviation entry. The
  original failed artifact and exact reason must be retained.
- API nondeterminism is anchored by the committed cache; no rerun for a better
  score is permitted.

## 6. Pre-registered final expectations

These are predictions, never acceptance tests:

1. F4 severe remains unmitigable by the menu and ends unsafe for every proposer.
2. LLM first-proposal utility remains better than always-max-cool because it
   avoids unnecessary quench actions, even if safety ties.
3. The retry may fail to improve the first proposal, consistent with validation.
4. Mild F3/F4 remain the dominant uncertainty and gate-miss boundary.
5. Nominal restraint is better measured on ten eval seeds than on the two
   validation false-alarm scenarios; the final result may strengthen or weaken
   the small-sample validation finding.

## 7. Release gate

Release is complete when the eval artifacts are frozen under `results/final/`,
offline cache re-scoring reproduces every metric and hash, all tests pass, the
README and design/deviation records report the result without reframing losses,
and the final architecture/results figures are generated.
