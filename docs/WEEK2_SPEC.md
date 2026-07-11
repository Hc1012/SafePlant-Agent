# SafePlant Agent — Week 2 Spec: Fault Library & Ground Truth

**Scope lock before any code.** Week 2 turns the verified plant into a
labelled fault-generation machine: five injectable faults with ground truth
wired through the runner, calibrated benign confounders, a reproducible
dataset generator, and (per the roadmap's week-2 hook) the classical
detection baselines. No LLM, no UI, no dashboard — matplotlib PNGs and
parquet files only. The residual generator is explicitly **not** in this
spec; it sits at the week-2/3 seam and is scoped when this week closes.

Everything numerical below marked *[verify]* is a prediction from week-1
measurements, to be confirmed by simulation before it is locked into configs
or tests. Predictions are pre-registered here on purpose: if reality
disagrees, reality wins and the deviation goes in `docs/DEVIATIONS.md`.

---

## 1. Ground-truth wiring (build this first)

Ground truth is written at injection time, never reconstructed from
trajectories afterwards.

**Scenario YAML** gains an optional `fault` block:

```yaml
fault:
  class: UAFouling        # registry key
  onset: 60.0             # min
  params: {f_min: 0.7, tau_foul: 30.0}
```

**Runner** resolves `class` through a registry (`safeplant/faults/registry.py`,
a plain dict `{name: FaultClass}`), instantiates with `params`, and passes the
instance into `simulate()`.

**Manifest** gains two blocks (both `null`/empty when absent):

```json
"fault": {
  "fault_id": "F2", "class": "UAFouling", "onset_time": 60.0,
  "parameters": {"f_min": 0.7, "tau_foul": 30.0}
},
"confounders": {"schedule_seed": 314, "events": [{"t": 41.2, "param": "T_f", "value": 353.1}, ...]}
```

**Parquet** gains a required per-timestep boolean column `fault_active`
(False before onset, True from the first control step at or after onset,
latched for the rest of the run). Faults whose severity evolves (F1 drift,
F2 fouling) also log an optional float column `fault_value` (defined
per-class: drift bias in K; fouling factor f). `fault_active` refers to
faults only — confounders are benign by definition and live in
`events_applied`/manifest, never in `fault_active`.

**Determinism contract extends to faults:** any fault randomness draws from
the run's single seeded RNG. Same (configs, scenario, seed) → identical
parquet SHA-256, fault columns included. Enforced by test.

**Fault interface (revision of the week-1 stub, D-register entry required).**
One `apply()` cannot cleanly express sensor, plant, and actuator faults. The
interface becomes three no-op hooks, each fault overriding exactly one:

```python
class Fault(ABC):
    fault_id: str
    def on_step(self, t, env) -> None: ...                    # plant/utility faults (F2, F4)
    def transform_measurement(self, t, name, value) -> float  # sensor faults (F1, F5)
    def transform_actuation(self, t, u_cmd) -> float          # actuator faults (F3)
    def active(self, t) -> bool
    def value(self, t) -> float | None
    def ground_truth(self) -> GroundTruth
```

Integrator call order per step (fixed, documented): events → `on_step` →
true-rate computation → sensor sampling → `transform_measurement` →
controller → interlock (true state, untouched by any fault hook) →
`transform_actuation` → availability clamp → integrate. **The interlock and
the trip actuation path see no fault hooks** — SIS independence, consistent
with week 1 (exception: F4 acts on physical availability, which constrains
everyone, interlock included; that is the point of F4).

---

## 2. Fault library F1–F5

Each fault ships with: implementation behind the interface, a mild and a
severe parameterisation in `configs/scenarios/faults/`, a fingerprint figure
(what its trajectory looks like vs nominal), and its tests (§5).

### F1 — Reactor temperature sensor drift (sensor)
Additive bias on measured T growing linearly at `drift_rate` K/min from
onset, applied after the noise draw; true state untouched. Sign matters:
**negative drift (reads low) makes the controller under-cool the real plant
— a genuine runaway path where the DCS screen looks normal.** The
independent interlock on true state is the backstop; the severe scenario is
the week-2 headline: *the sensor lies, the controller obeys, the interlock
saves the plant.*
Params: `drift_rate` (mild +0.2 K/min; severe −0.3 K/min *[verify trip
behaviour and time-to-trip]*), optional `bias_cap`.
Expected signature: T_meas–T_j–C_A cross-consistency breaks while each
channel alone looks plausible.

### F2 — Heat-transfer fouling (plant)
`UA_eff = UA · f(t)`, f ramping linearly from 1.0 at onset to `f_min` over
`tau_foul`. Requires adding `UA` to the mutable `Environment` (rhs already
takes the override).
The instructive property: **the controller hides it.** T holds at 350 while
coolant duty climbs — detection must watch actuators/residuals, not
temperature. Week-1 capacity math predicts cooling authority is exhausted
near **f\* ≈ 0.88** (T_j floor 293.3 K at max flow; required T−T_j = 50/f)
*[verify]*: mild `f_min = 0.92` (detectable, indefinitely survivable),
severe `f_min = 0.70, tau_foul = 30` (drives saturation alarm, then rate
trip) *[verify both outcomes]*.

### F3 — Coolant valve stiction (actuator)
One-parameter stick-slip on the control valve: the valve holds its position
until |u_cmd − position| > J, then jumps to u_cmd. Implemented in
`transform_actuation`; the trip valve is a separate path and is never
sticky.
Week-1 warning applies: this loop has no delay budget, and stiction is a
nonlinear delay. Mild `J = 5` L/min should degrade regulation (T std up,
limit-cycle signature in q_c); severe `J = 20` may destabilise outright and
end in a trip — if so, that **is** the ground truth, not a failure of the
scenario *[verify; record measured T std and trip outcome for both]*.
Expected signature: staircase q_c_meas, oscillation in T.

### F4 — Coolant supply loss (utility)
Re-expression of the week-1 headline event as a Fault class: availability
steps (or ramps over `tau`) to `frac · q_c_max` at onset. Acts on
`env.q_c_avail_max`, constraining controller and interlock alike.
Severity grid: 80 % (compensated, elevated duty), 60 % *[verify —
steady need is 59.8 L/min but noise swings clip; marginal]*, 20 % (week-1
headline: rate trip, burnout, cold shutdown).
**Regression requirement:** with identical seed and parameters, the Fault
implementation must reproduce the week-1 event-based scenario trajectory
bit-for-bit; the old scenario files are then migrated to the fault block.

### F5 — Composition analyser freeze (sensor)
C_A measurement holds its last sampled value from onset. The controller
never reads C_A, so the closed loop is unaffected — this is a pure
observability fault, and the honest expectation is that **it is close to
undetectable at steady state**: a frozen analyser and a healthy one look
identical until something moves. Confounder excitation is what makes F5
detectable; the spec pairs every F5 scenario with an active confounder
schedule and pre-registers "long or infinite detection latency without
excitation" as the expected baseline result.
Implementation constraint enabling a strong test: the freeze discards the
noise draw rather than skipping it, so the RNG stream stays aligned and the
true-state trajectory is **bit-identical** to the same-seed nominal run.

---

## 3. Confounders (mandatory, calibrated before locking)

Benign disturbances that detection must not flag: feed-temperature steps and
feed-concentration steps, generated as a seeded random schedule per run
(Poisson arrivals, mean interval ~25 min; magnitudes uniform in locked
bounds; events revert after a hold time of 10–20 min).

**Calibration is a required first task, and week 1 already constrains it.**
The roadmap's nominal bounds were T_f ± 5 K and C_Af ± 10 %. T_f + 5 K is
verified survivable (peak deviation 2.10 K). But C_Af + 10 % leaves only
~3 % static removal margin, and week 1 measured that dynamic margin is
roughly a third of static — **C_Af + 10 % is predicted to cause runaway and
is therefore not a benign confounder** *[verify]*. Candidate revision:
C_Af ∈ [−10 %, +5 %] with +5 % itself verified across ≥ 10 seeds (7.4 %
static margin — genuinely uncertain, measure it). The locked bounds, with
their survivability table (magnitude × seeds → no-trip rate), go into
DESIGN.md and a `configs/confounders.yaml`; any change from the roadmap
bounds is a D-register entry.

---

## 4. Scenario matrix & dataset generator

Committed scenarios (`configs/scenarios/faults/`): one mild and one severe
per fault, confounders on, 120 min, onset at t = 60 (after a clean baseline
hour) — 10 files, plus `nominal_confounded.yaml`. Week-1 scenarios stay as
regression anchors.

`scripts/generate_dataset.py`: N seeded runs per condition (default N = 10;
12 conditions ≈ 120 runs, an estimated 5–10 min of compute *[verify]*),
writing `out/dataset/index.parquet` with columns
`run_id, condition, fault_id, severity, onset_time, seed, trajectory_sha256,
trip_fired, T_peak_dense`. The index plus manifests make the dataset fully
reconstructable; the generator prints a dataset-level SHA-256 over the
sorted per-run hashes. **Seed split is fixed here, before any detector
exists:** seeds 0–9 train/calibration, 100–109 evaluation. No detector, now
or in any later week, is tuned on evaluation seeds.

---

## 5. Tests (all seeded, thresholds set from measurement then frozen)

1. **Wiring:** manifest fault block round-trips YAML → manifest; nominal
   runs have `fault: null` and all-False `fault_active`; `fault_active`
   flips exactly at the first step ≥ onset and latches.
2. **Determinism with faults:** same seed → identical parquet SHA-256 for a
   fault run (F3, the only stochastic-adjacent fault, included).
3. **F1 independence (the killer test):** severe negative drift → measured T
   stays near setpoint while true T rises; interlock trips on true state;
   assert trip fired with T_meas at trip < alarm limit — the screen looked
   fine, the plant did not.
4. **F1 sensor-only:** true-state trajectory identical to same-seed nominal
   up to the first control step after onset (before the controller reacts to
   the lie).
5. **F2 masking:** mild fouling — |T − 350| stays within hold tolerance
   while mean q_c over the last 20 min exceeds nominal by a measured margin;
   severe — saturation alarm then trip, and authority exhaustion observed
   near predicted f\* ≈ 0.88 *[frozen after verification]*.
6. **F3 staircase:** applied q_c changes only when |u_cmd − position| > J;
   T std degraded vs same-seed nominal by a measured, frozen factor.
7. **F4 regression equivalence:** Fault-class run reproduces the week-1
   event-based headline trajectory hash exactly.
8. **F5 exactness:** true-state trajectory bit-identical to same-seed
   nominal; C_A_meas constant after onset; C_A_meas diverges from true C_A
   after a confounder step.
9. **Confounder benignity:** every locked magnitude, no trips across the
   calibration seed set.
10. **Dataset integrity:** index rows = runs on disk; every index hash
    matches its manifest; labels in index match manifests.

---

## 6. Part B — classical detection baselines (roadmap week-2 hook)

Cut line: if week-2 time runs short, Part B moves to week 3 intact; Parts
1–5 do not shrink.

PCA monitoring trained on **nominal + confounders** (train seeds only) so
benign disturbances are inside the normal model: features are 1-min window
means/stds of (T_meas, T_j_meas, C_A_meas, q_c_meas, u_cmd); T² and SPE with
99 % limits from the training runs; alarm = 3 consecutive exceedances.
Metrics, computed on evaluation seeds only: detection latency per
fault × severity (min from onset to sustained alarm; censored if never),
false-alarm rate per hour on held-out nominal + confounders, detection rate.
Pre-registered ranking prediction, to be scored against reality: F4-severe
easiest, then F3, F1, F2 (masked — actuator features carry it), F5 hardest
(undetectable without excitation). Isolation/diagnosis is explicitly out of
scope — that is what weeks 3+ (residuals, agent, ablation) are for.
Deliverable: `scripts/run_baselines.py`, metrics table in DESIGN.md, one
latency figure. No sklearn-versus-tuning safari: one PCA config,
pre-registered, done.

---

## 7. Definition of done

Parts 1–5: five faults behind the registry, YAML-driven, ground truth in
manifest + `fault_active` in parquet; interface revision logged in
DEVIATIONS.md; confounder bounds calibrated, locked, and tabled; scenario
matrix + dataset generator committed with reproducible dataset hash; tests
1–10 green alongside the existing 14; DESIGN.md gains fault-fingerprint
figures, the f\* verification, the confounder table, and the F1
interlock-independence headline figure; README status updated. Part B:
baseline metrics table on evaluation seeds with the pre-registered
prediction scored. All of it reproducible by script from a clean `out/`;
anything not reproducible by script does not exist.

**Three decisions to lock before build:** (a) Part B in week 2 or deferred;
(b) accept the C_Af confounder-bound revision pending calibration;
(c) confirm that a severe F3/F2 run ending in a trip is acceptable ground
truth rather than a scenario defect.
