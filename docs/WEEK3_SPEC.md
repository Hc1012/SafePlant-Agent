# SafePlant Agent — Week 3 Spec (LOCKED)

## The detection layer: classical baseline first, then physics residuals

**AI proposes. Physics simulator validates. Safety gate decides.** Weeks 1–2
built the plant, the safety gate, and a ground-truthed fault dataset. Week 3
builds the first thing that *looks at* that data and says "something is
wrong" — and it does so in the order locked by decision (a): a classical
multivariate-SPC baseline **before** any physics-residual or LLM work, so that
every later method has a number it must beat.

This spec is pre-registered. Each detector carries `[verify]` predictions —
per fault, what it should catch, what it should miss, and the mechanism
reason — fixed **before** implementation, exactly as the Week 2 fault
parameters were. **Predictions are reported as confirmed or refuted; they are
never enforced as passing tests** (correction 1). A genuine miss is a finding,
not a build failure.

Framing note that governs the week. The project's research question is *"do
physics residuals improve LLM fault diagnosis over raw sensor windows?"* Week 3
produces both sides of that eventual comparison — the raw-window statistics
(Part A) and the physics residuals (Part B) — and measures where each wins. The
honest finding we expect, and are pre-registering, is that they are
**complementary**, not redundant. That complementarity is the entire reason the
later ablation is worth running.

---

## 0. Scope, non-goals, and locked policies

**In scope (Week 3):** Part A — classical MSPC baseline (PCA + Hotelling *T²* +
*SPE*/*Q*, limits from a nominal false-alarm budget). Part B — physics-residual
generator (one-step-ahead process residuals + a scalar actuator residual).
Part C — a detection benchmark (per-fault detection rate, latency, FAR, and the
method × fault complementarity table), computed on **train only**.

**Locked policies (decisions + corrections):**

- **(a) Observation uses the NOISY measured flow `q_c_meas`, never the hidden
  true `q_c_applied`.** The flow-meter readback exists but is noisy (std ≈ 62
  L/min, comparable to the signal). The true applied flow remains unavailable
  to the detector and is used only inside the simulator. Both the process and
  actuator residuals use `q_c_meas`. This is a deliberately harder, more honest
  input than the exact flow.
- **(b) Static PCA only.** DPCA (lagged/dynamic) stays deferred and named.
- **(c) Three-way nominal train split, fault results never touch thresholds.**
  Nominal train seeds **0–6 fit** (PCA, standardization, residual baselines);
  seeds **7–8 calibrate** the control limits and persistence count N to the FAR
  budget; **seed 9** is used **only** to report the train nominal FAR. No fault
  run influences any threshold.
- **(d) F1 sensor drift is a documented Week 3 detection gap.** Caught by
  neither MSPC nor the one-step residual; owned by the interlock's rate trip.
  The analytical-redundancy residual that would close it is deferred, not built.
- **Correction 1 — predictions reported, not enforced.** No test asserts a
  real-dataset catch. Detector correctness is tested on **synthetic** signals
  with known answers; benchmark output is tested for **integrity**. The
  real-fault catch/miss table lives in DESIGN.md as a confirmed/refuted record.
- **Correction 2 — the 95 % PCA component rule is frozen.** If ≥ 95 % variance
  retains all five components and leaves SPE with a degenerate (near-empty)
  residual subspace, that is **documented honestly as a finding** — the rule is
  not changed after seeing fault performance.
- **Trip truncation.** Detector scoring for every run is truncated at the trip:
  only samples with `t < trip_time` count. Post-trip shutdown samples (the
  slam to 290 K) **never** count as detection — that transient would flatter any
  detector and reflects the interlock acting, not the detector catching a fault.

**Explicitly NOT in scope:** fault classification/diagnosis (this week is "is
there a fault and when", not "which fault"); any LLM; DPCA; the
analytical-redundancy residual; and **any use of the eval split** — seeds
100–109 are neither generated nor read.

---

## 1. What the detector observes

Fixed first, because a detector is only as honest as its input contract. At
each control step *k* the detector sees the logged signals a real DCS historian
would expose:

```
z[k] = [ C_A_meas, T_meas, T_j_meas, u_cmd, q_c_meas ]   (5 signals)
```

- **`u_cmd` and `q_c_meas` both appear.** Healthy, they track (applied = command
  plus measurement noise); F3 (stiction) and F4 (supply loss) make the *command*
  and the *delivered* flow diverge. Including both lets even the classical
  baseline see actuator faults as a broken correlation — a fairer, stronger
  baseline. Because `q_c_meas` is very noisy, that broken correlation is
  partly buried in noise; how much survives is an empirical question the
  benchmark answers.
- **`q_c_applied` (true applied flow) is NOT observed.** It stays in the
  simulator. The detector's actuator residual is therefore `u_cmd − q_c_meas`,
  noise and all.

The detector never sees true state, ground truth, interlock timers, or anything
past the trip. Ground truth (`fault_active`, `fault_id`, `trip_time`) is used
**only** for scoring.

---

## 2. Part A — Classical multivariate SPC baseline (PCA + T² + SPE)

The reference method from the process-monitoring literature (the
Tennessee-Eastman lineage). Unsupervised: it learns the shape of *normal*
operation and flags departures.

**Fit (nominal train seeds 0–6 only).**

1. Assemble the nominal observation matrix from `nominal_confounded` runs,
   seeds 0–6 — every control-step sample of `z[k]`, confounders included, so
   "normal" means normal *with* benign disturbances.
2. Standardize each signal to zero mean / unit variance using **nominal-fit-only**
   statistics; the mean/std vector is part of the frozen model.
3. PCA on the standardized nominal matrix. Retain the smallest number of
   components explaining **≥ 95 % of variance** (rule frozen in advance). The
   retained count is **reported, not tuned** — and per correction 2, if it is 5,
   the degenerate SPE subspace is documented, not patched.

**Two statistics.** *T²* — Mahalanobis distance within the retained-PC subspace
(abnormal magnitude along normal directions). *SPE/Q* — squared residual in the
discarded subspace (broken correlation structure).

**Control limits (the false-alarm budget).** Empirical percentiles of the
nominal statistics (we have ample nominal data and confounder-driven residuals
that need not be Gaussian). Limits set to a pre-registered **per-window FAR ≤
1 %**, calibrated on nominal seeds **7–8**, then frozen. A detection fires when
*T²* or *SPE* exceeds its limit for **≥ N consecutive samples**; N is chosen on
7–8 to hit the FAR budget, then frozen. Seed 9 reports the resulting nominal FAR.

### `[verify]` predictions — Part A (to be confirmed/refuted, not enforced)

| fault | predicted | mechanism |
|-------|-----------|-----------|
| F1 drift (severe) | T² partial, late | slow bias grows standardized-T magnitude only gradually; mild F1 likely under the limit |
| F2 fouling (severe) | SPE catch | T holds while q_c climbs — the T↔q_c correlation breaks (what SPE sees); T² weak |
| F2 fouling (mild) | SPE marginal | same broken correlation, smaller — a real sensitivity test vs the FAR budget |
| F3 stiction (severe) | SPE catch, noise-limited | u_cmd and q_c_meas decouple at lockup, but q_c_meas noise buries part of it |
| F3 stiction (mild) | weak/miss | J=20 barely perturbs the command–flow relationship |
| F4 supply (severe) | T² + SPE catch | large T excursion (T²) and command–flow divergence (SPE) |
| F4 supply (mild) | SPE partial | occasional clipping divergence, noise-limited |
| F5 freeze | **weak/miss** | frozen C_A collapses one signal's variance but breaks no *cross-signal* correlation the controller reacts to — the case Part B should win |

---

## 3. Part B — Physics residuals

Use the first-principles model as the reference instead of a learned
covariance. Two streams, separated so each isolates a fault family.

**Process residual (one-step-ahead prediction):**

```
r_proc[k] = state_meas[k] − f_nominal( state_meas[k−1], u_meas[k−1], Δt )
```

`state_meas = [C_A_meas, T_meas, T_j_meas]`, and the flow input uses
**`q_c_meas`** (decision a). Healthy → zero-mean measurement noise. Because the
model is driven by the measured (noisy) flow, its residual is noisier than an
exact-flow version would be — the honest cost of (a).

**Actuator residual:** `r_act[k] = u_cmd[k] − q_c_meas[k]`. Zero (within noise)
healthy; nonzero when the valve fails to deliver — **F3 or F4, as a class** (not
distinguished; that is a later diagnosis question).

### `[verify]` predictions — Part B (reported, not enforced)

| fault | predicted | mechanism |
|-------|-----------|-----------|
| F1 drift | process residual WEAK (miss mild, marginal severe) | one-step differencing nearly cancels the ramp bias, leaving ≈ `drift_rate·Δt` at the noise floor — the pre-registered gap |
| F2 fouling | energy-balance residual CATCH | model assumes nominal UA; degraded plant UA breaks the predicted energy balance |
| F3 stiction | actuator residual CATCH (noise-limited); process residual miss | divergence is `r_act`; process balance closes on the delivered flow |
| F4 supply | actuator residual CATCH; process residual transient | availability clamp drives `r_act`; process residual stirs during the excursion |
| F5 freeze | **mass-balance residual CATCH (Part B headline)** | measured dC_A/dt ≈ 0 while the model predicts nonzero from T and flows — caught even though T is untouched |

---

## 4. Part C — Detection benchmark and metrics (pre-registered)

All metrics on **train**, ground truth for scoring only, **every run truncated
at its trip** (samples `t ≥ trip_time` discarded before scoring).

**Detection rule.** Per-sample statistic with the frozen N-consecutive
persistence gate. A run is "detected" if the gate fires at any point in
`[onset, trip)`.

**Metrics, per (method, fault condition):** the PRIMARY metric is paired and
confounder-controlled; raw detection is kept only for contrast.

0. **Fault-only rate (PRIMARY)** — fraction of seeds where the detector alarms
   on the fault run while its MATCHED same-seed nominal run (identical
   confounders + noise) stays silent over the identical horizon. This is the
   confounder-controlled signal; raw detection rate is FAR-contaminated (a
   matched nominal often alarms as often as the fault — DEVIATIONS D11).
1. **Detection rate (contrast only)** — fraction of the 10 train seeds detected
   (pre-trip); read alongside the matched-nominal alarm rate, never alone.
2. **Detection latency** — minutes from onset to first sustained detection
   (median + IQR over detected seeds), compared to `trip_time`: *does the
   detector warn before the interlock trips?*
3. **Pre-trip fraction** — for tripping conditions, fraction detected strictly
   before the trip (genuine early warning vs after-the-fact).
4. **False-alarm rate** — per-window flag rate on nominal **seed 9**; the budget
   (≤ 1 %) is the constraint under which all other numbers are earned.

**Deliverable:** a method × fault table (T², SPE, process residual, actuator
residual, and a union detector), each cell detection-rate / median-latency, FAR
alongside. Its pre-registered shape is the complementarity claim: MSPC carries
F2/F3/F4 via broken correlations, weak on F1, **predicted to miss F5**; physics
residuals carry F2 (energy) and **F5 (mass)** and F3/F4 (actuator), **weak on
F1**; **neither catches F1 well** — F1 stays the interlock's job. If the measured
table matches, the central hypothesis is supported on real data before any LLM
work; if not, we learned it early and cheaply.

---

## 5. Leakage discipline (non-negotiable)

- **Fit on nominal seeds 0–6 only.** PCA, standardization, residual baselines.
  No fault run, no eval seed touches a fitted parameter.
- **Calibrate limits + N on nominal seeds 7–8 only.** No fault detection number
  is consulted when setting a threshold.
- **Report FAR on nominal seed 9 only.** A clean held-out nominal seed.
- **Order enforced by the harness:** fit → set limits to FAR budget on 7–8 →
  *then* score faults. Fault results are reported, never fed back into limits.
- **Eval sealed.** Seeds 100–109 neither generated nor read. A structural test
  asserts no eval artifact exists and no fit consumed a fault run.

---

## 6. Tests (Week 3 DoD) — mechanism + integrity, never prediction-enforcement

1. **Fit provenance** — PCA/standardization stats are a deterministic function
   of the nominal fit seeds (0–6); refit reproduces the model hash. Asserts the
   fit matrix came from nominal-only, fit-split-only runs.
2. **Component-count rule** — retained components are exactly those reaching the
   frozen ≥ 95 % rule (whatever number that is, including 5).
3. **FAR measured and reported (not budget-gated)** — the held-out FAR on
   nominal seed 9 is measured and reported correctly per method; the test
   asserts correct measurement/reporting, NOT that every method passes 1 %.
   The combined detectors miss the 1 % DoD (MSPC 4.0 %, residual union 1.25 %;
   process 0.67 % and actuator 0.58 % individually pass) — registered as a
   documented deviation (DEVIATIONS D12), not tuned away.
4. **Synthetic detector sanity (replaces real-catch enforcement)** — on
   constructed inputs with known answers: a pure-noise stream stays below limits
   at ≈ the FAR rate; an injected step in one channel raises SPE; an injected
   command–flow divergence raises the actuator residual; a frozen-channel
   synthetic raises the mass-balance residual. These test the *machinery*, not
   the real faults.
5. **Residual sanity** — on nominal, each process-residual component is
   zero-mean within noise; `r_act` ≈ 0; determinism (same seed → identical
   residual series).
6. **Benchmark-output integrity (replaces real-catch enforcement)** — the
   method × fault table has the expected shape/columns, FAR ≤ budget, every run
   truncated at trip (no scored sample has `t ≥ trip_time`), and the results
   regenerate byte-identically (portable hash).
7. **Leakage guard** — structural: no eval seed in any fit/calibration input; no
   fault run in any threshold input; no eval artifact on disk.

Target: the existing 27 tests stay green, plus these.

---

## 7. Definition of Done

- `safeplant/detect/` — MSPC baseline (Part A), process + actuator residuals
  (Part B), the persistence + trip-truncation scoring rule (Part C), all reading
  the §1 contract.
- One reproduce command (`scripts/run_detection.py --split train`): fit on 0–6,
  calibrate on 7–8, report FAR on 9, score all train faults pre-trip, write the
  method × fault table + per-run detection log + a portable results hash.
- One headline figure: the F5 case — MSPC quiet, mass-balance residual firing.
- DESIGN.md §13+ with the measured table, confirmed/refuted predictions
  (including the 95 %-rule component outcome), and latency-vs-trip; DEVIATIONS.md
  for any prediction that lost; README status → Week 3.
- Eval still sealed; no eval runs generated.

Build order: **Part A first** — the number everything else must beat.
