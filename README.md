# SafePlant Agent

**AI proposes. Physics simulator validates. Safety gate decides.**

A simulator-gated fault-diagnosis system for chemical process control, built
on a first-principles exothermic CSTR with a cooling jacket. The end goal
(week 6) is an LLM agent whose proposed actions are validated by
counterfactual simulator rollout before execution, with a hard safety
interlock underneath — and an ablation answering one question: do physics
residuals actually improve LLM fault diagnosis over raw sensor windows?

**Status: Week 3 complete** — the detection layer: a classical multivariate-SPC
baseline (PCA + T² + SPE) and physics-residual monitors, scored into a
method × fault detection benchmark on the train split. Still no LLM, no
dashboard, by design (see `docs/WEEK1_SPEC.md`, `docs/WEEK2_SPEC.md`,
`docs/WEEK3_SPEC.md`).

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
pytest                    # 27 tests, ~18 s
python scripts/day1_verification.py       # steady state, eigenvalues, S-curve (the gate)
python scripts/make_figures.py            # week-1 headline runs + figure
python scripts/calibrate_confounders.py   # benign-disturbance survivability sweep
python scripts/make_week2_figures.py      # sensor-drift headline + fault fingerprints
python scripts/generate_dataset.py --split train   # 110-run labelled dataset
python scripts/run_detection.py                   # detection benchmark (Part A+B+C)
python scripts/make_week3_figure.py               # F5 complementarity headline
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
safeplant/sim/      sensors, integrator (fault-aware), confounder scheduler
scripts/            day-1 gate, figures, margin + confounder calibration,
                    dataset generator, detection benchmark, CLI
configs/scenarios/faults/   the 11-condition fault matrix (+ nominal)
configs/confounders.yaml     calibrated benign-disturbance bounds (locked)
tests/              46 tests (14 week-1 + 13 week-2 + 19 week-3)
docs/               WEEK1_SPEC.md, WEEK2_SPEC.md, WEEK3_SPEC.md, DESIGN.md, DEVIATIONS.md, figures
```

## Non-goals (this week) and limitations

No LLM and no UI yet — week 3 delivers the detection layer (classical baseline
+ physics residuals + benchmark); fault *classification*, the analytical-
redundancy residual that would close the F1 gap, and dynamic PCA are all named
and deferred. No pressure/relief modelling — temperature is the safety proxy.
The eval split (seeds 100–109) stays sealed until a declared final evaluation.
Known model limitations are in `docs/DESIGN.md` §6.
