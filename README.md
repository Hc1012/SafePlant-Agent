# SafePlant Agent

**AI proposes. Physics simulator validates. Safety gate decides.**

A simulator-gated fault-diagnosis system for chemical process control, built
on a first-principles exothermic CSTR with a cooling jacket. The end goal
(week 6) is an LLM agent whose proposed actions are validated by
counterfactual simulator rollout before execution, with a hard safety
interlock underneath — and an ablation answering one question: do physics
residuals actually improve LLM fault diagnosis over raw sensor windows?

**Status: Week 5 complete; Week 6 implementation ready for development** —
LLM diagnosis (`claude-sonnet-5`, structured outputs, frozen prompt bundle) was
validated once in the frozen Week-4 harness, with the full response cache
committed as the reproducibility anchor (`results/week5/`). The Week-6
simulator-gated action layer, fixed baselines, oracle, audit trail, and
confirm-gated LLM proposer harness are now implemented; Week-6 LLM development
and the one validation pass have not yet been run.

![Headline: sensor drift defeats the screen, not the interlock](docs/figures/headline_sensor_drift.png)

**Week-2 headline (F1 severe sensor drift).** A −0.3 K/min bias makes the
reactor thermocouple read low. The controller trusts the screen and
under-cools; true temperature climbs while the DCS shows calm — at the trip
the measurement reads **357 K, below even the 365 K alarm**. The interlock,
which reads *true* state and never sees the faulty sensor, trips on
rate-of-rise anyway. This is the week-1 interlock-independence design paying
off, now demonstrated end-to-end. The week-1 coolant-loss headline is
unchanged and still reproduced bit-for-bit (now via the F4 fault class).

## Quickstart

```bash
pip install -e .          # or: pip install numpy scipy pandas pyyaml matplotlib pyarrow
pytest                    # 98 tests (Weeks 1–6 machinery)
python scripts/day1_verification.py       # steady state, eigenvalues, S-curve (the gate)
python scripts/make_figures.py            # week-1 headline runs + figure
python scripts/calibrate_confounders.py   # benign-disturbance survivability sweep
python scripts/make_week2_figures.py      # sensor-drift headline + fault fingerprints
python scripts/generate_dataset.py --split train   # 110-run labelled dataset
python scripts/run_detection.py                   # detection benchmark (Part A+B+C)
python scripts/run_diagnosis.py                   # diagnosis: support table + ablation
python scripts/make_week4_figure.py               # diagnosis ablation + per-severity recall
python scripts/develop_llm_prompt.py              # LLM: build/freeze bundle + plan (API only with --confirm)
python scripts/run_llm_diagnosis.py               # Week 5: single validation pass (already frozen)
python scripts/build_agent_scenarios.py             # Week 6: first-alarm scenarios (offline)
python scripts/run_agent_offline.py                 # Week 6: dry plan; add --confirm for baselines/oracle
python scripts/develop_agent_prompt.py              # Week 6: dry plan; add --confirm for LLM dev
python scripts/run_agent_eval.py                    # Week 6: dry plan; add --confirm once after freeze
python scripts/run_scenario.py configs/scenarios/faults/f1_drift_severe.yaml
```

Every run writes `trajectory.parquet`, a provenance `manifest.json` (config
SHA-256s, seed, git SHA + dirty flag, SHA-256 of the parquet file itself,
and numpy/scipy/pandas/PyYAML/pyarrow versions), and an
`envelope_report.json` (including the dense solver-resolution peak
temperature) to `out/runs/<run_id>/`. Same config + same seed →
bit-identical trajectory, enforced by test.

## The plant, briefly

Three-state exothermic CSTR (A → B) with a dynamic cooling jacket:
states (C_A, T, T_j), manipulated variable q_c (coolant flow), canonical
literature reactor parameters plus a constructed-and-verified jacket. The
design point (0.5 mol/L, 350 K, 300 K at q_c = 59.81 L/min) is an
**open-loop-unstable saddle** (leading eigenvalue +3.10 /min, doubling time
13 s) with three coexisting steady states — the controller is load-bearing
and cooling loss is genuinely dangerous. Sensors are noisy and sampled
(composition analyser deliberately slow at 1 min); the safety interlock is a
separate layer acting on true state with a latching max-cooling + feed-cut
action.

## What week 1 found

Single-loop PI from T to q_c cannot stabilise this plant — every tuning ends
in a growing reactor–jacket limit cycle; a cascade (the real-world
architecture for jacketed reactors) is required. The loop has essentially no
phase budget: a 0.2-min measurement filter or *any* valve slew limit
destabilises it. Setpoint authority is asymmetric (+2 K achievable, +5 K
physically not). The dynamic coolant-supply-temperature margin (~+2–3 K) is
about a third of the static one (+7 K). And the trip system's real guarantee
is termination to cold shutdown from every studied state — peak temperature
is set by the state at trip, not by cooling capacity. Numbers, methods, and
the two anti-windup bugs found along the way: `docs/DESIGN.md`. Every
departure from the original spec — including the formal proof that the
specified single-loop PI cannot work — is registered with evidence in
`docs/DEVIATIONS.md`.

## What week 2 found

Five fault classes, each entering the loop through one of three hooks (sensor
`transform_measurement`, plant `on_step`, actuator `transform_actuation`),
with the interlock called on true state in between so it can never be blinded
by a faulty sensor. Ground truth is recorded at injection — a manifest fault
block plus per-step `fault_active`/`fault_value` columns — never inferred from
the trajectory.

Confounder calibration was the week's sharpest correction. The roadmap's
±10 % feed-composition confounder trips the plant 10/10 (the week-1
dynamic-margin finding predicted it); even +5 % trips 1/10, and the +5 K
feed-temperature confounder trips 2/10 — contradicting a week-1 single-seed
pass that happened to survive. Both positive bounds were cut to the measured
trip-free limit (+4 % and +4 K). Other measured findings: F2 fouling exhausts
control authority at f ≈ 0.88–0.91 (dynamic, slightly earlier than the static
prediction), and its rate trip out-runs the saturation alarm meant to warn of
it; F3 stiction is invisible in temperature until a cliff at J≈40 locks the
valve, after which the outcome is a stochastic quench-vs-runaway split (3/10
seeds trip). Full numbers, the fault matrix, and the calibration table:
`docs/DESIGN.md` §§8–12. Every bound reduction and interface change is
registered in `docs/DEVIATIONS.md` (D5–D7).

The dataset is 110 runs (11 conditions × 10 seeds), every mild fault a clean
0/10 negative, the runaway severe faults 10/10, and F3 severe a deliberate
3/10. The **train/eval seed split (0–9 / 100–109) is fixed before any
detector exists** — no detector, in any week, is tuned on eval seeds.

## Week 6 build status (validation not run)

The action layer now makes the tagline literal. A proposer can return only one
of eight registered actions. The gate constructs a conservative,
diagnosis-conditioned hypothesis set, rolls the action through the
first-principles simulator, applies hard temperature/rate/trip constraints, and
then approves, falls back, or escalates. The proposer module has no executor or
plant import; the simulation-only executor rejects any decision not sealed by
the gate.

The frozen Week-4 RF is the primary diagnosis source. To protect first-alarm
windows outside its original complete-window support, RF uncertainty and active
Week-3 detector families augment the hypotheses. RF-supported classes are
rolled at both severities; detector-only alternatives use mild severity so a
noisy actuator alarm does not mechanically inject the known-unmitigable F4
severe case and force universal escalation. Full locked protocol:
`docs/WEEK6_SPEC.md`.

## What week 5 found

The LLM (`claude-sonnet-5`, forced structured outputs, a frozen six-example
prompt bundle developed only on seeds 0–6) was dropped into the frozen Week-4
harness and validated exactly once on seeds 7–9: 640 calls, zero failures.
Two findings that cut in opposite directions. **(1)** The LLM lands clearly
below the classical baseline on pooled macro-F1 — 0.595 vs the random forest's
0.706 — with the gap concentrated in the mild actuator faults, which the
cautious prompt folds into nominal (F3 mild recall 0.0). **(2)** Physics
residuals help the LLM far more than they helped the classical models: +0.121
macro-F1 (2.2× the RF's gain, 7× the logistic regression's), rescuing the
dangerous F1-severe case from 0.091 to 0.545, and the LLM is meaningfully more
confounder-robust than the classical models (nominal recall 0.847 vs 0.72).
The frozen bundle, the full 640-response cache, and the validation results are
committed in `results/week5/`; offline re-scoring from the cache reproduces
every number and the results hash (asserted in tests). Full analysis:
`docs/DESIGN.md` §§21–23; refuted predictions and process notes in
`docs/DEVIATIONS.md` (D15–D16).

## What week 4 found

Detection answers "is something wrong"; diagnosis answers "which fault". A
window-level classifier ({nominal, F1–F5}, mild+severe pooled, 5-min windows) is
trained classically — logistic regression and random forest — on train seeds
0–6 and validated on 7–9, eval sealed. The support table is emitted and verified
first: **F4 severe has no complete pre-trip window** (it trips too fast) and is
marked NOT SCORABLE rather than claimed as diagnosed.

The primary ablation is **raw vs raw+residual** (same raw block in both;
residuals added only in the second). Physics residuals add **modest value on top
of raw** (+0.017 logreg, +0.054 random forest macro-F1). Raw+residual performs
best for both models; residual-only is below raw for logistic regression but
slightly above raw for random forest, so residuals are complementary overall but
their standalone value depends on the classifier. Recall is
reported **by severity**, which cuts both ways: F1 mild 0.94 but F1 severe only
0.55 (the dangerous case is the weaker one — D13); F3 severe 0.76 but F3 mild
0.31. F5 is trivially diagnosed (recall 1.0) via the frozen sensor's zero
variance — the honest inverse of Week 3, where F5 was the hard *detection* case
(D14). Nominal recall is 0.72, so ~28 % of benign confounder windows are
misdiagnosed as faults, mostly the mild actuator faults. Full numbers, the
support and ablation tables, and confirmed/refuted predictions: `docs/DESIGN.md`
§§17–20; refutations in `docs/DEVIATIONS.md` (D13–D14).

## What week 3 found

The detection layer, classical baseline first. A static PCA / T² / SPE monitor
is fit on nominal data; physics residuals (one-step model prediction + a
command-vs-flow actuator residual) are built alongside. Both are calibrated
under a locked split (fit 0–6, calibrate 7–8, report false-alarm rate on seed
9), scored pre-trip, eval sealed.

Three honest findings. **(1)** The classical baseline can't hold its 1 %
false-alarm budget on held-out nominal — it comes in at 4.0 %, driven by T²,
because benign confounders shift the operating point along normal correlation
directions and look like faults (a documented DoD deviation, D12). Physics
residuals are ~3× cleaner (1.25 % union; process/actuator individually pass).
**(2)** Raw per-run detection rate is false-alarm-contaminated, so results are
reported on a **paired, confounder-controlled metric** — fault run alarms while
its matched same-seed nominal (identical confounders + noise) stays silent. The
benchmark proves the contamination intrinsically: the actuator residual
"detects" the analyser-freeze fault 10/10 while being mechanically blind to it
(bit-identical to nominal on the actuator channel). **(3)** The clean,
confounder-controlled win is the fast fault: on severe coolant loss the plant
trips before the classical monitor's persistence gate can fire (MSPC 0/10),
while the actuator residual catches it **10/10 fault-only at ~0.4 min**. No
single family dominates (F1 severe → T², F2 → SPE + energy residual, F3 severe →
SPE, F4 severe → actuator residual, F5 → essentially nobody) — that measured
complementarity is the empirical case for the eventual LLM-with-residuals
ablation, which must use the paired metric. Numbers, the full table, and the
confirmed/refuted predictions: `docs/DESIGN.md` §§13–16; deviations and the
metric correction in `docs/DEVIATIONS.md` (D9–D12).

## Repository map

```
configs/            plant, envelope, scenarios (all parameters live here)
safeplant/models/   CSTR ODEs, Jacobian, steady-state tools
safeplant/sim/      sensors (seeded noise), closed-loop integrator
safeplant/control/  PI + cascade with anti-windup, ramping, filtering
safeplant/safety/   envelope checker (pure), independent latching interlock
safeplant/run/      scenario runner: parquet log + provenance manifest
safeplant/faults/   three-hook fault interface + F1–F5 library + registry
safeplant/detect/   MSPC baseline (PCA/T²/SPE) + physics residuals + benchmark
safeplant/diagnose/ honest windowing + feature blocks + classical classifiers
safeplant/llm_diagnose/ renderer, schema, frozen bundle, cache, client, scorer
results/week5/      FROZEN: bundle, 640-response cache, validation results
safeplant/sim/      sensors, integrator (fault-aware), confounder scheduler
scripts/            day-1 gate, figures, margin + confounder calibration,
                    dataset generator, detection benchmark, diagnosis harness, CLI
configs/scenarios/faults/   the 11-condition fault matrix (+ nominal)
configs/confounders.yaml     calibrated benign-disturbance bounds (locked)
tests/              84 tests (14 wk-1 + 13 wk-2 + 22 wk-3 + 11 wk-4 + 24 wk-5; integration tests skip w/o dataset)
docs/               WEEK1–4_SPEC.md, DESIGN.md, DEVIATIONS.md, figures
```

## Non-goals (this week) and limitations

No LLM and no UI yet — week 4 delivers the classical diagnosis baseline +
raw-vs-residual ablation; the LLM enters this frozen harness in week 5. The
analytical-redundancy residual (F1 gap), dynamic PCA, and severity
sub-classification are named and deferred. No pressure/relief modelling —
temperature is the safety proxy. The eval split (seeds 100–109) stays sealed
until a declared final evaluation. Known model limitations are in
`docs/DESIGN.md` §6.
