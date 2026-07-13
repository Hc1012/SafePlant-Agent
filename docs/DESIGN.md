# SafePlant Agent — Design Notes (Week 1)

Everything below is measured from this repository at the committed configs.
Reproduce with: `python scripts/day1_verification.py`, `pytest`,
`python scripts/make_figures.py`, `python scripts/margin_study.py`.

## 1. Day-1 verification: the parameter set is sound

The jacket parameters recover the intended design point exactly, so the build
proceeded past the gate.

**Steady state at nominal inputs.** Solving the jacket balance for the coolant
flow that makes (0.5 mol/L, 350 K, 300 K) a steady state gives
q_c = 59.8086 L/min. `fsolve` from the design guess returns
(C_A, T, T_j) = (0.49995, 350.0036, 300.0006) with max |rhs| = 7.1 × 10⁻¹⁴.

**Eigenvalues of the Jacobian at the design point:**

| λ (1/min) | character |
|---|---|
| **+3.1025** | unstable — doubling time ≈ 13.4 s |
| −0.6224 | slow stable mode |
| −3.6887 | jacket mode |

The design point is an open-loop-unstable saddle, as intended: the controller
is load-bearing, and losing cooling is genuinely dangerous. Three steady
states coexist at the design q_c (extinguished / design / ignited) —
see `docs/figures/s_curve.png`.

**Parameter provenance.** The reactor set is the canonical literature CSTR
(Seborg/Bequette lineage); the jacket set (V_j = 20 L, water coolant,
T_j,in = 290 K) was constructed for this project and verified above. One
practical trap found on day 1: PyYAML parses floats with unsigned exponents
(`5.0e4`) as *strings*. Configs now use signed exponents (`5.0e+4`) and
`PlantParams.from_yaml` coerces defensively — a silently-string parameter
would have poisoned every result downstream.

## 2. Controller finding: single-loop PI cannot stabilise this plant

The spec (§5) called for one PI loop from reactor T to coolant flow. It is
infeasible, and the failure mode is instructive. A gain sweep
(K_c ∈ [−10, −60], τ_I ∈ [2, ∞]) diverges for **every** combination, always
to ≈120 K deviation. The trace shows why: any gain strong enough to hold the
saddle overshoots downward, saturates the valve at 0 — and while coolant is
off, the jacket heats toward reactor temperature (294 K → 317 K in under a
minute), destroying cooling authority for the next upswing. Each cycle
amplifies; runaway follows in ~2 minutes. Structurally, the unstable pole
(+3.10 /min) and the jacket lag (−3.69 /min) sit at nearly the same
frequency, so the actuator path has essentially no phase budget. This is now
also established formally: closing a discrete PI loop on the linearised,
ZOH-discretised plant gives a **minimum closed-loop spectral radius of 1.073**
over K_c ∈ [−1, −2000] × τ_I ∈ [0.2, 100] min including the P-only limit —
no PI of the specified structure stabilises even the linear plant. Evidence,
mechanism, and revised acceptance criteria: `docs/DEVIATIONS.md` (D1),
reproduce with `python scripts/single_pi_infeasibility.py`.

**Resolution: cascade control** — fast inner PI on T_j manipulating q_c,
outer PI on T setting T_j_sp. This is the standard architecture for jacketed
exothermic reactors; the plant re-derived the textbook. Locked tuning:

| Loop | K_c | τ_I | PV filter | Notes |
|---|---|---|---|---|
| Outer (T → T_j_sp) | **+3.5 K/K** | 3.0 min | 0.05 min | output clamped to [286, 345] K; setpoint ramp 1 K/min |
| Inner (T_j → q_c) | **−30 (L/min)/K** | 0.5 min | 0.05 min | MV clamped to [0, 200] L/min |

Signs matter: dT/dT_j > 0 makes the outer gain positive; dT_j/dq_c < 0 makes
the inner gain negative.

**Measured stability envelope** (each boundary found by making it fail):

- Outer PV filter: 0.05 min is safe; **0.2 min destabilises even without
  noise** (≈31° phase loss at the ~3 rad/min stabilisation bandwidth).
- MV slew limiting: **any tested rate (10–80 L/min per step) destabilises.**
  A rate limiter is a delay, and this loop has no delay budget.
- Inner gain: −30 required. −15 destabilises outright; −20/−25 hold the
  design point but fail feed-disturbance rejection (excursions to the hot
  branch). The slave loop must stay fast.
- Outer gain: 3.5 passes the full acceptance battery; 2 is marginal, 10
  unstable.

**Accepted cost:** with no smoothing allowed anywhere in the loop, sensor
noise (σ_T = 0.3 K) drives sustained valve activity — q_c std ≈ 46 L/min in
nominal operation while T holds at 349.94 ± 0.49 K. On a real plant this duty
would be addressed with a better temperature measurement or valve-side
solutions, not loop filtering; documented rather than hidden.

## 3. Acceptance results (all enforced in `tests/test_control.py`, seed 7)

| Behaviour | Result | Criterion |
|---|---|---|
| Hold design point, 60 min, noisy | mean error 0.16 K, std 0.64 K | < 0.5 / < 1.2 |
| Setpoint +2 K (ramped) | overshoot 1.50 K | < 2 K |
| Setpoint −5 K (ramped) | undershoot 1.94 K | < 2 K |
| Feed +5 K step | peak deviation 2.10 K | ≤ 3 K |
| Coolant supply +2 K for 20 min | peak 351.4 K, clean recovery | no windup kick |

**Two spec revisions, with reasons:**

*Setpoint authority is asymmetric.* The original ±5 K tracking target is
physically infeasible upward: holding 355 K needs ~77 L/min steady coolant
with only ~9 % removal-capacity margin against a locally faster instability
(+3.4 /min). Every tuning tested runs away on a +5 K move. Revised targets:
+2 K / −5 K, both ramped at 1 K/min — stepping an exothermic reactor's
temperature setpoint toward runaway is not done in practice either.

*Anti-windup is verified at the mechanism level.* On this plant, sustained
valve saturation **is** the pre-runaway regime — there is no "safe windup
demo" in closed loop. The conditional-integration and cascade-unwinding
logic is tested directly with synthetic signals instead
(`test_antiwindup_mechanism_unit`), plus a closed-loop recovery test at the
survivable upset size. Two real bugs were found and fixed this way: the
external unwind double-counted when the outer loop had already frozen at its
own clamp, and it reversed the target-setpoint error rather than the
ramped/filtered error actually integrated. The unwind now reverses exactly
the recorded increment.

## 4. Safety margins: measured, not assumed

**Dynamic vs static coolant-supply margin.** Static capacity math says the
plant survives supply-temperature rises to +7 K (T_j,in = 297 K is where max
cooling exactly balances design heat generation). Measured under σ = 0.3 K
sensor noise: **+2 K is survivable; +4 K diverges** (peak 434.8 K). The
dynamic margin is roughly a third of the static one — static capacity
calculations overstate protection on open-loop-unstable plants.

**The trip terminates; it does not clip the peak.** From the margin study
(`out/margin_*.png`): peak temperature after the trip action (max available
coolant + feed cut) is set almost entirely by the state *at* trip, because
burnout at high temperature takes seconds while cooling acts over minutes.
From (T = 365 K, C_A = 0.5): peak 443 K with *full* coolant, 445 K with 20 %
— capacity is nearly irrelevant to the peak. From (380 K, 0.5): peak 474 K.
The reactant inventory carries an adiabatic budget of ≈105 K at C_A = 0.5
(≈209 K per mol/L). What the trip guarantees is **termination**: every state
on the studied grid (T ∈ [350, 380], C_A ∈ [0.05, 0.9], both coolant
availabilities) ends in cold shutdown below 320 K. This is why the
rate-of-rise trip matters more than the absolute limit: it fires while the
state is still cheap to abandon. From the design point itself, the trip
action produces **zero** excursion.

## 5. Headline runs (`python scripts/make_figures.py`)

Identical partial coolant-supply loss (availability → 40 L/min at t = 30
min), one variable changed:

| | Interlock ENABLED | Interlock DISABLED |
|---|---|---|
| Rate trip (8 K/min, 0.5 min sustained) | fires at **t = 30.5** | — |
| Peak T (dense, solver-internal steps) | **428.3 K** | **440.8 K** |
| Peak T (0.1-min logged samples) | 425.6 K | 437.7 K |
| Final state | **cold shutdown, 290 K** | **hot branch, 386 K — sustained violation, indefinitely** |

Peaks are computed from the solver's internal integration steps
(`T_peak_dense` in every envelope report), not only the 0.1-min control-grid
samples — during burnout dT/dt exceeds 500 K/min, so sampling alone
understates the peak by ~3 K here.

The honest reading: both cases burn most of the in-vessel inventory and both
peak far above the 380 K limit — the event was already unrecoverable in peak
terms 30 seconds after onset. The difference the interlock makes is the
ending: a terminated excursion versus permanent operation outside the
envelope. On a real vessel that peak would be a mechanical-integrity event;
the mitigations (quench injection, emergency relief) are explicitly out of
scope and listed as model limitations.

## 6. Known limitations

1. No pressure state or relief system; temperature is the safety proxy.
2. The margin-study grid assumes T_j = 300 K at trip; in the headline event
   the jacket is hotter (~317 K) by trip time, which is why the observed
   peak (428.3 K) differs from the corresponding grid cell (443 K).
3. The control-authority alarm watches the controller *command* against the
   design maximum; it does not yet know about utility-side availability.
4. Valve duty under noise (q_c std ≈ 46 L/min) is high; see §2.

## 7. Test inventory (14 tests, all green)

Steady-state recovery; integrator accuracy against the closed-form washout
solution; explicit +10 L/min coolant-sign step; three-way balance-residual
closure (per-balance residuals at the steady state, open-loop hold drift
< 10⁻⁶ over 4 min despite the +3.1/min instability, and logged dT/dt equal
to recomputed rhs); hold / setpoint / disturbance / windup-mechanism /
supply-upset (controller, 5); envelope checker on synthetic trajectories;
interlock recovery to cold shutdown; unprotected-case violation detection;
determinism (same seed → identical parquet SHA-256, different seed →
different).

---

# Week 2 — fault library, confounders, and the ground-truthed dataset

Week 2 turns the validated plant into a labelled fault dataset. The design
rule throughout: **the ground truth is recorded at injection time** (manifest
`fault` block plus per-step `fault_active`/`fault_value` parquet columns),
never reconstructed from the trajectory a detector will later see. Every
parameter below was fixed by a measured sweep, not by assertion; where a
measurement contradicted a week-1 prediction, the prediction lost.

## 8. The three-hook fault interface

One `apply()` cannot cleanly express a sensor lie, a plant degradation, and
an actuator defect — they enter the loop at different points. The interface
is three no-op hooks, each concrete fault overriding exactly one:

- `on_step(t, env)` — plant/utility faults mutate the environment (F2 UA, F4 availability)
- `transform_measurement(t, name, value)` — sensor faults corrupt a reading *after* the noise draw (F1, F5)
- `transform_actuation(t, u_cmd)` — actuator faults distort command→applied (F3)

The per-step call order is fixed and tested (`faults/base.py` is the
contract):

```
events → fault.on_step → true-rate → sensors → fault.transform_measurement
→ controller → interlock (TRUE state, no hooks) → fault.transform_actuation
(skipped when tripped) → availability clamp → integrate
```

Two independence properties fall out of this order and are asserted directly.
The **interlock never sees a fault hook** — it reads true state, so a lying
sensor cannot blind it (SIS independence). And the **trip valve is a separate
path**: `transform_actuation` is skipped once tripped, so a stuck control
valve cannot defeat the safety action. The sole designed exception is F4,
which acts on physical `q_c_avail_max` — a utility constraint that binds
everyone, interlock included. That is the entire point of F4.

## 9. Confounder calibration (the headline correction of the week)

Benign disturbances (feed-temperature and feed-composition wander) must
excite the plant *without* tripping it, or "no trip" is not a clean negative
label. The week-1 dynamic-margin finding (usable margin ≈ ⅓ of static)
predicted the roadmap's ±10 % C_Af confounder would run the plant away. It
does. Calibration (`scripts/calibrate_confounders.py`, sustained 20-min
worst-case step, 10 seeds, zero-trip rule):

| candidate        | static margin | trips (of 10) | verdict            |
|------------------|---------------|---------------|--------------------|
| C_Af **+10 %**   | ~3 %          | **10/10**     | runaway (predicted)|
| C_Af **+5 %**    | ~7.4 %        | **1/10**      | not benign         |
| C_Af **+4 %**    | —             | 0/10          | **locked** (+bound)|
| C_Af −10 %       | (cooling)     | 0/10          | benign             |
| T_f **+5 K**     | ~7.6 %        | **2/10**      | not benign         |
| T_f **+4 K**     | —             | 0/10          | **locked** (+bound)|
| T_f −5 K         | (cooling)     | 0/10          | benign             |

Two corrections to prior belief are worth stating plainly. First, **T_f +5 K
was not benign** across seeds (2/10 trips) — the week-1 single-seed
acceptance run at seed 7 happened to be one of the survivors, which is
exactly the false confidence a multi-seed rule exists to catch. Second, the
+5 % C_Af case at 1/10 is the genuinely instructive one: it shows the cliff
is *stochastic near the edge*, so the benign bound has to sit below the
first sign of any trip, not at the median-survivable value. Locked bounds
(`configs/confounders.yaml`): **T_f [−5, +4] K, C_Af [−10 %, +4 %]**. The
full 120-min serialized schedule (Poisson arrivals, one confounder at a time)
is benign 0/10, 2–4 confounders per run, peak deviation ≤ 3 K.

## 10. The fault matrix (measured, not assumed)

Onset 60 min (F5 late: 90), 120-min runs, confounders active. Mild variants
are required non-trip; severe variants may trip and that trip is valid ground
truth. Dataset-wide outcomes are the 10-seed train counts, not single runs.

| id | class          | mild param        | severe param      | mild trips | severe trips | signature |
|----|----------------|-------------------|-------------------|------------|--------------|-----------|
| F1 | TSensorDrift   | +0.2 K/min        | −0.3 K/min        | 0/10       | **10/10**    | measurement diverges from true |
| F2 | UAFouling      | f_min 0.95        | f_min 0.70, τ 30  | 0/10       | **10/10**    | coolant duty climbs, T holds   |
| F3 | ValveStiction  | J = 20            | J = 40            | 0/10       | **3/10**     | valve moves collapse           |
| F4 | CoolantSupplyLoss | frac 0.75      | frac 0.20         | 0/10       | **10/10**    | duty clips at availability      |
| F5 | AnalyserFreeze | onset 60 (early)  | onset 90 (late)   | 0/10       | 0/10         | C_A variance → 0                |

Measured findings behind the numbers:

- **F2 authority exhaustion — dynamic beats static.** The static
  heat-balance predicted the loop loses authority near f\* ≈ 0.88. The
  measured dynamic trip fires at f ≈ 0.88–0.91 (i.e. slightly *earlier* in
  degradation than the static estimate, because the transient overshoots the
  steady deficit). The static number was a good pre-registration; the
  dynamic number is the truth that goes in the label.
- **F2 alarm-chain ordering — the alarm is too slow.** For severe fouling
  the rate trip (≈72.3 min) fires *before* the 2-minute-persistence coolant
  saturation alarm (≈73.8 min). The alarm meant to pre-warn a slow fault is
  out-run by the fault. This is a real, reportable finding about the alarm
  design, and the test was rewritten to assert the measured order rather than
  the assumed one.
- **F3 stiction cliff — invisible, then catastrophic.** In temperature, J=20
  is nearly undetectable: T std ×1.08, and the fault shows up *only* in the
  actuation channel (valve moves 9.6→7.1 per min) because noise-driven
  commands still blow through the deadband. Between J=35 and J=40 there is a
  cliff: J=40 locks the valve (0.1 moves/min, T std ×10), and the locked-open
  outcome is **stochastic — 3/10 seeds run away and trip, the rest quench to
  the cold branch**. That quench-vs-runaway asymmetry is why F3 severe is the
  one severe fault that does not trip every seed, and it is a feature of the
  label, not a defect.
- **F1 headline.** Severe negative drift makes the screen read low; the
  controller under-cools; true T climbs while the DCS shows calm. At the
  seed-7 trip (t≈73.7 with confounders) the **measured T reads 357.1 K —
  below even the 365 K alarm** — while the true-state interlock trips on rate.
  Across seeds the true peak ranges up to ≈418 K; every seed trips. This is
  the payoff of the week-1 interlock-independence decision, now demonstrated.
- **F5.** Pure observability fault: the controller never reads C_A, so the
  closed loop — and the entire true-state trajectory — is *bit-identical* to
  the same-seed nominal run (the freeze replaces the value after the noise
  draw, keeping the RNG stream aligned). It has no severity axis under
  hold-last; early/late onset is kept only for dataset balance.

## 11. The dataset

`scripts/generate_dataset.py --split train` produces the 110-run train set
(11 conditions × seeds 0–9). The **seed split is fixed now, before any
detector exists**: train 0–9, eval 100–109. No detector, in any week, is
tuned on eval seeds — the harness enforces this by construction. Each run's
scenario seed sets both the sensor RNG (seed *s*) and the confounder schedule
(`schedule_seed = 1000 + s`), so the same seed reproduces the same world.

The index (`out/dataset/train/index.parquet`) carries per-run ground truth
(fault id/class/severity/onset), outcome (trip fired/time/cause, dense peak,
final T), and *two* per-run hashes. The dataset manifest records an
order-independent SHA-256 over the sorted per-run hashes for each:

```
train dataset_sha256_parquet_bytes = c3a05a9fc8d9edb56d10f79f87e7b261a602b824ddbd336bc09a86bab809b91e  (environment-specific)
train dataset_sha256_data          = 92214e3eddb51a65a981ed7022bdd3db816c88ef3698038c16de8359c37db262  (portable)
```

Two identities because a Parquet file's bytes depend on the writer: the
**byte hash** (`trajectory_sha256` per run) is exact but only reproducible
under the pinned `pyarrow`/`pandas` in `requirements-lock.txt`, while the
**data hash** (`trajectory_data_sha256`, a SHA over the numeric content at 12
significant figures) is stable across environments and is the identity to
cite when comparing datasets built on different machines. Both are computed
the same order-independent way, so a single differing run changes the
dataset hash without depending on run order.

Train outcome: **33/110 trips**, all in the three genuinely-runaway severe
conditions (F1/F2/F4 severe, 10 each) plus the 3 stochastic F3-severe
runaways. Every mild condition and both F5 conditions are 0/10 — clean
negatives.

## 12. Test inventory (Week 2: +13 tests, 27 total, all green)

Wiring (3): fault manifest block round-trips and `fault_active` latches at
the onset step; nominal runs carry null fault, all-False active, NaN value;
determinism holds with a fault present (F3, same seed → identical parquet
SHA). Behaviour (6): F1 interlock independence (trips on true state with
measured T below the 365 K alarm, true−measured gap > 3 K) and sensor-only
prefix (true state exactly matches nominal up to onset); F2 masking
(non-trip, T within 1 K, duty shift > 15 L/min) and authority exhaustion
(severe trips with f ∈ (0.85, 0.95)); F3 staircase property (every valve move
exceeds the deadband, move-rate < 0.85× nominal) and severe lockup (T std
> 2× nominal in the cross-platform acceptance test; the exact nonlinear
ratio is platform-sensitive); F4 regression equivalence (fault-class F4 reproduces the
week-1 event-based headline bit-for-bit on shared columns); F5 exactness
(true state bit-identical to nominal, frozen C_A single-valued, true−frozen
divergence > 0.02). Confounders (3): locked bounds equal the calibrated
values; schedule determinism and in-bounds; confounded nominal benign.
Dataset (1): micro-dataset index integrity (rows = runs on disk, hashes and
ground truth match manifests, dataset SHA well-formed).

---

# Week 3 — the detection layer: classical baseline, then physics residuals

Week 3 builds the first layer that *reads* the fault dataset and decides
"something is wrong", in the order locked by decision (a): a classical
multivariate-SPC baseline before any physics-residual work. Everything is
fit and reported on **train only** under a locked leakage split (nominal seeds
0-6 fit, 7-8 calibrate limits + persistence, seed 9 reports FAR); eval
(100-109) is neither generated nor read. All predictions were pre-registered
in `WEEK3_SPEC.md` and are reported here as **confirmed or refuted, never
enforced as tests** — a genuine miss is a finding.

## 13. Part A — classical MSPC baseline (PCA + T² + SPE)

The detector sees only the five noisy/commanded signals `[C_A_meas, T_meas,
T_j_meas, u_cmd, q_c_meas]`; the flow is the **noisy readback** (`q_c_meas`,
std ≈ 62 L/min), never the hidden true applied flow (decision a).
`load_observation` structurally drops true-state columns so the detector
cannot cheat.

**Frozen 95 % component rule (correction 2).** PCA on nominal-fit data retains
**4 of 5 components** (98.7 % variance; three reach only 93 %). SPE therefore
rides a **1-dimensional residual subspace** — thin but not degenerate. Reported
as-is; the rule was not relaxed after seeing fault performance.

**The false-alarm finding.** Calibrated honestly (persistence N=11 on seeds
7-8, 0.67 % there), the baseline's held-out FAR on **seed 9 is 4.0 %** — four
times the 1 % budget — and it is **T²-driven** (T² 3.16 %, SPE 1.50 %). A benign
confounder shifts the operating point *along* normal correlation directions,
inflating T² exactly like a real magnitude excursion; static MSPC cannot
separate the two. This was not tuned away (that would require the reporting
seed). SPE, which watches correlation *structure*, is far less confounder-
sensitive.

## 14. Part B — physics residuals

Two model-grounded streams (one-step-ahead prediction with the plant's own rhs
at nominal parameters, driven by the **noisy** measured flow). The process
residual's three components map to balances: mass (C_A), reactor energy (T),
jacket energy (T_j), monitored jointly as a Mahalanobis² statistic so the thin
mass channel (std ≈ 5×10⁻³) is properly weighted. The actuator residual is
`u_cmd − q_c_meas`.

**FAR is ~3× cleaner than MSPC.** Held-out seed-9 FAR: **process 0.67 %,
actuator 0.58 %** — both individually inside the 1 % budget; their union is
1.25 %. Because the one-step residual is *local*, a slowly-varying benign
confounder contributes almost nothing per step — the physical grounding buys
confounder-insensitivity that the learned covariance lacks.

## 15. The benchmark — read through the PAIRED same-seed nominal comparison

Held-out FAR per method (seed 9): T² 3.16 %, SPE 1.50 %, process 0.67 %,
actuator 0.58 %, union-all 4.75 %. Persistence N = 11 (MSPC family), 2
(residual family). `results_sha256 = 7aaa525b…`.

**Raw per-run detection rate is false-alarm-contaminated — so it is not the
metric.** The benchmark demonstrates this empirically, without any independence
assumption: for many conditions the *matched* nominal run (same seed → same
confounder realization *and* same sensor noise) alarms in the same horizon just
as often as the fault run. The sharpest proof is intrinsic to the data — the
actuator residual "detects" F5 (analyser freeze) 10/10, yet F5's actuator
channel (`u_cmd`, `q_c_meas`) is **bit-identical to the same-seed nominal run**,
so every one of those "detections" is a false alarm. A detector can only
legitimately catch a fault it is mechanistically coupled to.

The correct metric is therefore **paired and confounder-controlled**: the
**fault-only** rate — the fraction of seeds where the detector alarms on the
fault run while its matched nominal run stays silent over the identical horizon.
Because both runs share confounders and noise, a fault-only alarm is genuinely
attributable to the fault.

**Fault-only detection rate (matched nominal silent), with raw detection and
matched-nominal alarm shown for contrast:**

| condition | metric | T² | SPE | process res | actuator res |
|-----------|--------|:--:|:--:|:--:|:--:|
| f1_drift_severe | raw / **fault-only** | 10/10 · **9** | 9/10 · 8 | 10/10 · 6 | 2/10 · 1 |
| f2_fouling_mild | raw / **fault-only** | 3/10 · 2 | 10/10 · **9** | 10/10 · 3 | 4/10 · 0 |
| f2_fouling_severe | raw / **fault-only** | 3/10 · 3 | 8/10 · **8** | 10/10 · **8** | 0/10 · 0 |
| f3_stiction_severe | raw / **fault-only** | 9/10 · 2 | 9/10 · **8** | 9/10 · 3 | 6/10 · 0 |
| **f4_supply_severe** | raw / **fault-only** | 0/10 · 0 | 0/10 · 0 | 5/10 · 5 | **10/10 · 10** |
| f5_freeze_early | raw / **fault-only** | 0/10 · 0 | 2/10 · 1 | 6/10 · **2** | 10/10* · 0 |
| f3_stiction_mild | raw / **fault-only** | 2/10 · 0 | 1/10 · 0 | 7/10 · 0 | 9/10 · 0 |
| f4_supply_mild | raw / **fault-only** | 2/10 · 0 | 1/10 · 0 | 6/10 · 0 | 5/10 · 0 |

\* the actuator residual cannot see F5; its raw "detections" are 0/10 fault-only
(pure false alarms) — the empirical proof that raw rate must not be trusted.

**What the paired metric shows:**

- **F4 severe — the clean, confounder-controlled Week-3 win.** MSPC catches it
  **0/10**: the plant trips ~0.5–1 min after onset, before the 1.1-min MSPC
  persistence gate can fire. The actuator residual catches it **10/10
  fault-only at ~0.4 min** — a 0.2-min gate, a legitimate command-vs-delivered-
  flow divergence, and a pre-trip window too short for false alarms. The safety
  interlock out-runs the classical monitor; only the residual warns in time.
  This is the headline (`docs/figures/headline_paired_faultonly.png`).
- **SPE is genuinely strong** once confounders are controlled — F2 mild 9/10,
  F2 severe 8/10, F3 severe 8/10 fault-only. Its 1.5 % whole-run FAR made it
  look worse than it is; in the post-onset horizon against matched nominal it
  separates cleanly. The energy (process) residual matches it on F2 severe
  (8/10) and T² carries F1 severe (9/10).
- **F5 is the honest hard case.** The best fault-only rate is the process (mass)
  residual at **2/10** (matched nominal fires 7/10). A frozen C_A at steady
  state is nearly indistinguishable from benign composition wander — with this
  Week-3 toolset, F5 is essentially not cleanly detectable. It is *not* a
  residual win, and is no longer presented as one.
- **Mild F3 and mild F4** collapse to 0/10 fault-only: their raw "detections"
  are entirely confounder-driven.

## 16. Pre-registered predictions — confirmed / refuted (paired metric)

- **MSPC misses F5** — CONFIRMED (0–1/10 fault-only).
- **MSPC catches F4 severe (T²+SPE)** — **REFUTED** (0/10; trips before the
  classical gate — DEVIATIONS D9).
- **SPE catches F2 (broken correlation)** — CONFIRMED and stronger than expected
  (mild 9/10, severe 8/10 fault-only).
- **Process/energy residual catches F2** — CONFIRMED (severe 8/10 fault-only).
- **Mass residual catches F5** — **REFUTED as a clean win**: only 2/10
  fault-only against 7/10 matched-nominal alarms. F5 stays effectively
  undetected (DEVIATIONS D11).
- **Actuator residual catches F4 as a class** — CONFIRMED, and it is *the* clean
  win (F4 severe 10/10 fault-only, MSPC 0/10).
- **Process residual weak on F1** — RESOLVED by pairing: CONFIRMED weak on F1
  *mild* (3/10 fault-only) but the residual does catch F1 *severe* (6/10) via
  the runaway acceleration (DEVIATIONS D10). F1 detection overall remains the
  interlock's job for the mild case.
- **Complementarity (no single family dominates)** — SUPPORTED on the paired
  metric: F1 severe → T²; F2 → SPE and the energy residual; F3 severe → SPE;
  F4 severe → the actuator residual alone; F5 → essentially nobody. This is the
  empirical case, on real data, for the LLM-with-residuals ablation — which must
  use the paired, confounder-controlled metric, never raw detection rate.

---

# Week 4 — fault diagnosis: the classical baseline and the raw-vs-residual ablation

Week 4 moves from detection to diagnosis ("which fault"), built the same way:
classical baseline first, no LLM (that enters this frozen harness in Week 5).
Window-level classification over {nominal, F1–F5} (mild+severe pooled per type),
5-min non-overlapping windows, fit on train seeds 0–6, validated once on 7–9,
eval sealed. The two Week-3 constraints are load-bearing: confounded-nominal is
its own class, and only complete pre-trip windows are eligible.

## 17. The support table (verified before any classifier was fit)

Eligible-window counts (fit / val), emitted before fitting:

| class | mild | severe | total (fit+val) |
|-------|------|--------|-----------------|
| F1 | 120 | 36 | 156 |
| F2 | 120 | 13 | 133 |
| F3 | 120 | 103 | 223 |
| F4 | 120 | **0 — NOT SCORABLE** | 120 |
| F5 | early 120 | late 60 | 180 |
| nominal | — | — | 240 |

**F4 severe is not scorable**: it trips ~0.5 min after onset, so there is no
complete pre-trip 5-min window. The F4 class is therefore *entirely F4 mild*,
and F4-severe diagnosis is reported as not scorable — never as diagnosed. Within
every fault, mild windows outnumber severe, which is exactly why recall is
reported by severity (below).

## 18. The primary ablation: raw vs raw+residual

Same raw feature block (15) in both; the physics-residual block (16) is *added*
only in the second. Macro-F1 on the validation split (`results_sha256 =
9a4fbe47…`):

| model | raw | raw+residual | residual-only |
|-------|-----|--------------|---------------|
| logistic regression | 0.684 | **0.702** (+0.017) | 0.615 |
| random forest | 0.652 | **0.706** (+0.054) | 0.663 |

**Physics residuals add modest value on top of raw** — +0.017 (logreg), +0.054
(RF). **Raw+residual performs best for both models. Residual-only is below raw
for logistic regression but slightly above raw for random forest, so residuals
are complementary overall but their standalone value depends on the
classifier.** This is the classical-model answer to the project's question —
residuals help, modestly —
and it is the interpretive anchor for the Week-5 LLM ablation on the same
harness.

## 19. Per-class and per-severity recall — where the honesty lives

Random-forest, raw+residual, validation:

| class | recall | note |
|-------|--------|------|
| nominal | 0.722 | 28 % of confounded-nominal misdiagnosed as a fault |
| F1 | 0.851 | but see severity split |
| F2 | 0.762 | mild 0.78 / severe 0.67 |
| F3 | 0.522 | masks a large mild/severe gap |
| F4 | 0.306 | = F4 mild (severe not scorable) |
| F5 | 1.000 | trivial — the frozen sensor has zero variance |

**Per-severity recall is where strong severe cases are stopped from hiding weak
mild ones — and it cuts both ways:**

- **F1: mild 0.94, severe 0.55.** The *dangerous* case is the weaker one — F1
  severe has few windows (the runaway trips quickly) and its rapidly-changing
  windows look atypical. A pooled F1 recall of 0.85 would have hidden this.
- **F3: mild 0.31, severe 0.76.** The reverse — the distinctive lockup (severe)
  is caught, the subtle J=20 stiction (mild) is not; pooled 0.52 hides both.
- **F4: mild 0.31** (severe not scorable) — consistent with Week 3, where F4
  mild was 0/10 fault-only, indistinguishable from confounders.
- **F5: 1.0 both** — but this is a *trivial* win, not a hard one. A frozen
  analyser has `C_A_meas` variance of exactly zero, and the windowed-std feature
  separates it from everything. This is the honest inverse of the Week-3 result:
  F5 was hard to *detect* in real time (2/10 fault-only) yet is trivial to
  *diagnose* from a window, because a variance feature — which the Week-3
  detectors did not use — gives it away.

**Confounder robustness:** nominal recall 0.722 means ~28 % of benign
confounder windows are misdiagnosed as faults, and (from the confusion matrix)
they scatter mainly into the mild actuator faults F3/F4 — the honest hard
boundary, since those faults were themselves indistinguishable from confounders
in Week 3.

## 20. Pre-registered predictions — confirmed / refuted

- **F2 well-diagnosed** — CONFIRMED (0.76; mild 0.78 / severe 0.67).
- **F1 severe diagnosable via magnitude/runaway** — **REFUTED**: F1 severe recall
  is only 0.55 (vs F1 mild 0.94). Few, atypical runaway windows (DEVIATIONS D13).
- **F5 poorly diagnosed** — **REFUTED**: F5 is *trivially* diagnosed (recall 1.0)
  via the zero-variance signature of the frozen sensor — a feature the detectors
  never used. The honest detect-vs-diagnose inversion (DEVIATIONS D14).
- **F3 mild and F4 mild poorly diagnosed** — CONFIRMED (0.31 each).
- **Residuals give a modest macro-F1 improvement** — CONFIRMED (+0.017 logreg,
  +0.054 RF). Raw+residual is best for both; residual-only is below raw for
  logistic regression but slightly above raw for random forest — complementary
  overall, with standalone value that depends on the classifier.
- **Nominal confused with the mild actuator faults** — CONFIRMED (nominal recall
  0.72; misdiagnoses scatter into F3/F4 mild).

The through-line for Week 5: the LLM enters this exact frozen harness (same
windows, same splits, same raw+residual ablation), and must be read on the same
honest terms — per-severity, F4-severe unscorable, and confounder-robustness on
the nominal class — never on a pooled headline number.

---

# Week 5 — LLM diagnosis in the frozen harness: validated, and honestly below the classical baseline

Week 5 dropped `claude-sonnet-5` into the frozen Week-4 harness — same windows,
same 0–6/7–9 split, same raw vs raw+residual ablation, per-severity reporting,
F4 severe not scorable, eval sealed. The prompt bundle (system prompt with
fault signatures and interpretation rules, six few-shot examples one-per-class
from seeds 0–6, structured-output schema, model settings — no temperature
parameter, thinking disabled, max_tokens 1024) was treated as a fitted
component: iterated on the 72-window dev subset of seeds 0–6 through four
versions (hashes `3a55d7ab → 22f16ac4 → f4012ed5 → 0b19437b`), then FROZEN at
`0b19437b…` and validated on seeds 7–9 exactly once. 640 calls (320 windows ×
2 conditions), **zero failures** — the refusal/truncation/invalid-class policy
never fired. Responses were served with 5-minute ephemeral prompt caching on
the tools+system prefix and are committed as the reproducibility anchor
(`results/week5/cache_val.jsonl`).

## 21. The headline: LLM vs classical, and the residual ablation

| condition | LLM (sonnet-5) | logreg | random forest |
|-----------|:---:|:---:|:---:|
| raw | 0.4733 | 0.684 | 0.652 |
| raw+residual | **0.5946** | 0.702 | **0.706** |
| residual delta | **+0.1213** | +0.017 | +0.054 |

Two findings, and they cut in opposite directions:

**The LLM is clearly below the classical baseline on pooled macro-F1** — 0.595
vs 0.706, a −0.111 gap. The pre-registered prediction was "competitive but not
clearly better"; the measured result is *not competitive* on the headline
number, and this is registered as a refuted prediction (DEVIATIONS D15). The
gap is concentrated in the mild actuator faults (below).

**Physics residuals help the LLM far more than they helped the classical
models** — +0.121 macro-F1, 2.2× the random forest's gain and 7× the logistic
regression's. This is the project's central question answered for an LLM
diagnoser: model-grounded residuals are *more* valuable to the LLM than to
classical classifiers, plausibly because the LLM can reason over "balance
violated / balance consistent" statements directly where the classical models
must relearn that structure from features. The starkest case: **F1 severe —
the dangerous runaway case — goes from 0.091 (raw) to 0.545 (raw+residual)**,
matching the RF's 0.55. The residuals rescued exactly the case that matters.

## 22. Per-class truth: where the LLM wins, and where it collapses

Validation recall (raw → raw+residual):

| class | raw | raw+res | RF raw+res | note |
|-------|:---:|:---:|:---:|------|
| nominal | 0.833 | **0.847** | 0.72 | LLM clearly more confounder-robust |
| F1 | 0.319 | **0.830** | 0.851 | mild 0.92; severe 0.091→0.545 |
| F2 | 0.333 | 0.667 | 0.762 | severe 0.667→0.833 |
| F3 | 0.319 | **0.246** | 0.522 | **declined with residuals**; mild 0.083→**0.0** |
| F4 | 0.056 | 0.083 | 0.306 | essentially undiagnosed (mild only) |
| F5 | 1.000 | 1.000 | 1.000 | trivial for everyone (frozen-sensor variance) |

**The LLM's genuine win is confounder robustness.** Nominal recall 0.847 vs
the classical 0.72 — the LLM calls benign confounder windows "fault" roughly
half as often as the RF does (11/72 vs ~20/72). For a monitoring layer whose
false alarms carry real cost, that margin matters, and it confirms the
pre-registered prediction that explicit "benign confounders exist" prompting
would beat implicit learning.

**The LLM's collapse is the mild actuator faults, and residuals made F3
worse.** In the raw+residual condition, 43/69 F3 windows and 28/36 F4 windows
were called nominal; F3 mild recall is exactly 0.0. F3 overall *declined* with
residuals (0.319 → 0.246) — the one per-class regression inside the overall
+0.121 gain. The plausible mechanism (unverifiable without another validation
pass, which the freeze forbids): the dev-derived caution rules ("a large flow
standard deviation ALONE does not justify F3/F4") plus the honest fact that the
actuator residual is noise-dominated for mild faults pushed the model to fold
ambiguous actuator evidence into nominal. That trade bought the excellent
nominal robustness at the price of mild-actuator recall. This is consistent
with the pre-flagged representation limit: the feature blocks carry no valve
position or clipping fraction, and classical models also sit near 0.31 on
these classes. The difference is the classical models still *guess* F3/F4
sometimes; the cautious LLM defaults to nominal.

## 23. Predictions, reproducibility, and cost

Pre-registered predictions: "LLM competitive but not clearly better" —
**REFUTED**, clearly below (D15). "F5 trivial for the LLM too" — CONFIRMED
(1.0 everywhere). "F1 severe uncertain" — resolved: residuals rescue it to
parity with RF. "Residuals help the LLM at least as much as classical" —
**CONFIRMED, strongly** (+0.121 vs +0.054). "LLM confounder robustness ≥
classical 0.72 nominal recall" — **CONFIRMED** (0.847).

**Reproducibility, stated honestly.** The LLM condition is not bit-reproducible
across API calls. The committed anchor is `results/week5/`: the frozen bundle
(`bundle_frozen.json`, hash `0b19437b…`), the full response cache
(`cache_val.jsonl`, 640 records with requested+returned model IDs, all
settings, raw responses, and per-call token usage), and `val_results.json`.
Offline re-scoring from the cache — no API — reproduces every metric and the
results hash `e5d7b0b8…` exactly (asserted by
`tests/test_week5_artifacts.py`), and the committed generator rebuilds the
frozen bundle byte-exactly from the dataset. Anyone with the repo can audit
every one of the 640 diagnoses.

**Token accounting.** Validation totals: 363,970 uncached input +
7,772 cache-write + 2,479,268 cache-read + 164,918 output tokens. Prompt
caching served ~87% of prefix tokens from cache; at standard rate ratios
(cache-read ≈ 0.1× input, cache-write ≈ 1.25×) the effective input cost was
~0.62M token-equivalents instead of ~2.85M — roughly a 78% input-cost
reduction. Exact spend depends on current claude-sonnet-5 pricing.


---

# Week 6 validation — the LLM matched max-cool safety with lower regret

Week 6 made the project tagline literal: a proposer chooses one registered
action, the first-principles simulator tests it under diagnosis-conditioned
hypotheses, and a quantitative gate approves, falls back, or escalates. The LLM
has no executor or plant handle. Validation used 31 untouched first-alarm
scenarios from seeds 7–9 and the frozen proposer bundle `04568a87…`; 31 first
calls plus 8 retries completed with zero response failures.

## 24. Primary validation comparison

The pre-registered primary result is the LLM's **first proposal**, compared with
single-shot non-LLM baselines through the same gate:

| proposer | safety rate | mean regret ↓ | trips averted | nominal physical intervention |
|---|---:|---:|---:|---:|
| **LLM first** | **0.7742** | **98.71** | **5** | **0.00** |
| B1 always max-cool | **0.7742** | 166.84 | **5** | 0.50 |
| B0 continue | 0.7419 | 121.28 | 4 | 0.00 |
| B2 diagnosis→action table | 0.7419 | 142.08 | 4 | 0.00 |

The LLM did not exceed the reflexive max-cooling policy on safety; it **matched**
it. The useful result is the quality of that tie: regret was 41% lower
(`98.71` vs `166.84`), and neither nominal false alarm received a physical
intervention, whereas max-cool physically intervened in one of two. Relative to
the fixed rule table, the LLM gained one safe scenario, averted one additional
trip, and reduced regret by 31%.

## 25. The gate contributed real saves, but did not guarantee safety

For LLM first proposals the gate recorded 8 genuine saves, 11 correct approvals,
9 over-blocks, and **3 gate misses**. This is a simulator-gated agent, not a
proof of safety. The misses are the measured wrong-hypothesis/model-error hole:
if the hypothesis set does not cover the true fast evolution, a proposal can
pass counterfactual testing and still be unsafe on the true simulated plant.
The independent interlock remains the final backstop.

Every proposer scored 0.0 on F4 severe. The oracle action counts contain no
successful remedy for that condition: a 0.2× supply cap cannot be defeated by
commanding more unavailable coolant. This confirms the architectural division
of labour — the action agent owns recoverable operating decisions; the
independent safety system owns fast catastrophic utility loss.

## 26. One retry made the policy worse

The retry path increased correct approvals (11→15) but reduced safety
`0.7742→0.7419`, reduced trips averted `5→4`, and increased regret
`98.71→128.91`. More approvals are not equivalent to better control. Rejection
feedback sometimes displaced a safe gate fallback with a newly proposed action
that produced a worse true outcome. The canonical Week-6 result therefore stays
the first proposal, exactly as pre-registered; post-retry is secondary and is
reported as a loss (DEVIATIONS D19).

## 27. Reproducibility and small-sample caution

`results/week6/` contains the frozen bundle, full validation response cache,
LLM and baseline audit logs, scenario set/provenance, fit-development records,
and a SHA-256 manifest. Offline artifacts reproduce the 31-scenario comparison
without API access. The nominal-restraint validation denominator is only two
false-alarm scenarios: zero physical interventions is encouraging, but the
operator escalation / clean-no-change split (0.5 / 0.5) is not a broad estimate.
The locked final evaluation on seeds 100–109 is defined in
`docs/FINAL_EVAL_SPEC.md` and will test the frozen architecture without further
tuning.

---

# Final sealed evaluation — the validation win did not generalise

The complete system was frozen before the eval split was generated. Seeds
100–109 were then opened once under `docs/FINAL_EVAL_SPEC.md`: 110 runs
(11 conditions × 10 seeds), 101 first-alarm agent scenarios, and 9 no-alarm
runs. The LLM action bundle remained
`04568a87e823f2d0d267fae4fb126dbfd775c9dd7d68e575b575e92880ebab85`.
The final API pass produced 101 first proposals plus 48 retries with zero
response failures. No post-reveal tuning or rerun occurred.

## 28. Reveal integrity and final ground truth

Portable dataset hash:
`9fdc048da32dc4f0b9941c81468be8b3188f263d677eade17f1a363ce4664682`.
The byte-level Parquet hash is
`bd6812002f9d7404698b88610e1c79950911ae36d3f2ec75f50685f510c24b85`.
The release manifest hashes every final cache, audit, summary, scenario, and
perception artifact under `results/final/`.

The final split contained **39 trips**. All F1-severe, F2-severe, and F4-severe
runs tripped (10/10 each); F3 severe tripped 4/10. Two supposedly mild
conditions crossed the interlock on new random realisations: F2 mild 4/10 and
F4 mild 1/10. This does not invalidate their injected parameter labels, but it
refutes the stronger train-split assumption that “mild” guarantees a non-trip
outcome across unseen seeds (DEVIATIONS D21).

## 29. Frozen perception stack on eval

The Week-4 random forest (`raw+residual`, trained only on seeds 0–6) scored
macro-F1 **0.6832** over 1,025 eligible eval windows, close to but below its
0.706 validation score.

| class | recall | severity detail |
|---|---:|---|
| nominal | 0.650 | 35% of confounded-nominal windows misclassified |
| F1 | 0.886 | mild 0.917 / severe 0.809 |
| F2 | 0.810 | mild 0.782 / severe 1.000 |
| F3 | 0.463 | mild 0.258 / severe 0.723 |
| F4 | 0.306 | mild only; severe not scorable |
| F5 | 1.000 | early and late both 1.000 |

The central diagnosis limitation remained stable: subtle actuator faults look
like benign operation, while severe F3 lockup is easier. F4 severe again had no
complete pre-trip 5-minute window and remained NOT SCORABLE rather than being
credited as diagnosed.

The paired final detection benchmark also reproduced the strongest physics
result. For F4 severe, T² and SPE warned **0/10** before trip, while the
actuator residual warned **10/10 fault-only** at median latency **0.3 min**.
For F2 severe, SPE was 10/10 fault-only and the process residual 9/10. F5 had
0/10 fault-only detections across the online monitors: the detect-versus-
diagnose inversion persisted.

## 30. Primary end-to-end comparison

The primary result is the first LLM proposal versus single-shot baselines, all
passed through the same gate and judged on the true simulated outcome.

| proposer | safety rate ↑ | mean utility ↑ | mean regret ↓ | trips averted |
|---|---:|---:|---:|---:|
| B1 always max-cool | **0.6832** | -565.65 | 241.02 | **11** |
| B2 diagnosis→action table | 0.6634 | **-548.88** | **224.26** | 9 |
| LLM first proposal | 0.6436 | -568.29 | 243.67 | 7 |
| B0 always continue | 0.6436 | -576.48 | 251.86 | 7 |
| LLM after one retry | 0.6337 | -569.02 | 244.40 | 6 |

The LLM's strong 31-scenario validation result did **not** survive the larger
sealed split. It tied continue on safety and trips averted and improved regret
by only 8.19, while max-cool was safer and the rule table had the lowest
regret. The correct release claim is therefore not that the LLM proposer won.
The project demonstrates a rigorous simulator-gated evaluation in which a
plausible validation advantage was allowed to fail publicly (D22, D25).

The baseline ranking itself is informative. Maximum cooling was the safest
registered reflex but not the best action policy; its regret remained above the
rule table because quenching and coolant use carry real cost. The fixed rule
table achieved the best utility/regret compromise on the final split, showing
that a small transparent policy can outperform a general-purpose proposer when
the action menu and fault library are narrow.

## 31. Gate behaviour and the retry result

For LLM first proposals the gate produced:

- **31 gate saves** — unsafe proposals blocked;
- 26 correct approvals;
- 37 over-blocks;
- **7 gate misses** — approved proposals unsafe on the true rollout.

The gate therefore made a substantial safety contribution, but it is not a
formal guarantee. A simulator can only test the hypotheses it is given. Wrong
diagnosis, omitted fault severity, state-initialisation error, and model mismatch
remain a common-cause hole; the independent interlock is still required.

The retry result failed for the second consecutive split. Correct approvals
rose from 26 to 41, but safety fell 0.6436→0.6337, trips averted 7→6, gate
saves 31→25, and gate misses 7→10. Rejection feedback encouraged the proposer
to replace safe fallbacks with new actions; “more approvals” again did not mean
better control (D23).

Nominal restraint also weakened with the larger denominator. On 9 nominal
false-alarm scenarios, LLM-first physically intervened on 4, escalated on 4,
and produced one clean no-change. The 0/2 physical-intervention validation
result was a small-sample observation, not a stable property (D24).

Every proposer remained unsafe on F4 severe. No menu choice can overcome a
0.2× physical coolant-supply cap; the independent trip layer owns that event.

## 32. Final engineering interpretation

The final result supports five claims, each narrower and more defensible than
“LLM controls a chemical plant safely”:

1. **Physics residuals add useful, mechanistically distinct information.** They
   improved classical diagnosis modestly, LLM diagnosis substantially, and
   caught fast F4 severe before classical persistence could react.
2. **Counterfactual gating blocks many unsafe proposals.** Thirty-one final LLM
   first proposals were genuine saves.
3. **Counterfactual gating is not a safety proof.** Seven final gate misses show
   the wrong-hypothesis/model-error boundary directly.
4. **A general-purpose LLM proposer did not beat simple policies on the sealed
   split.** The transparent rule table was the best regret policy; max-cool was
   safest.
5. **Layering matters more than model prestige.** Classical diagnosis feeds the
   hypotheses, the LLM is sandboxed to a fixed menu, the simulator screens
   actions, and an independent true-state interlock owns catastrophic faults.

Canonical final evidence is in `results/final/`; the concise release record is
`docs/FINAL_RESULTS.md`. Figures are regenerated from frozen JSON only with
`scripts/make_final_figures.py`.
