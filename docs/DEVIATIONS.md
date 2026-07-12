# Spec Deviations — Week 1

Register of every place the implementation departs from `docs/WEEK1_SPEC.md`,
with evidence and revised requirements. A deviation without evidence is a
shortcut; these are not shortcuts.

---

## D1 — Single-loop PI (spec §5) replaced by cascade control

**Original requirement.** One PI controller from measured reactor temperature
to coolant flow: "PI on T manipulating q_c, anti-windup, MV clamps", with
acceptance criteria: hold the design point under noise; track ±5 K setpoint
steps with < 2 K overshoot; reject a +5 K feed-temperature step with ≤ 3 K
peak deviation.

**Status: infeasible.** The requirement fails structurally, not for lack of
tuning effort.

**Evidence (reproduce with `python scripts/single_pi_infeasibility.py`,
results in `out/single_pi_infeasibility.json`):**

1. *Formal linear check.* Linearise the plant at the verified design point
   (eigenvalues +3.10, −0.62, −3.69 /min), discretise under zero-order hold
   at the 0.1-min control period, and close a discrete PI loop on T matching
   `control/pi.py` exactly (away from clamps). Over a grid of
   K_c ∈ [−1, −2000] (L/min)/K × τ_I ∈ [0.2, 100] min, plus the P-only
   limit, the **minimum closed-loop spectral radius is 1.073** (attained at
   K_c = −12.2, τ_I = 2.18). No single-loop PI of the specified structure
   stabilises even the *linearised* plant — the best possible tuning still
   grows every disturbance by 7.3 % per control step, before noise,
   saturation, or nonlinearity are considered.

2. *Nonlinear sweep.* Closed-loop simulation from a +2 K perturbation,
   noiseless: every representative tuning (K_c ∈ {−10, −20, −40, −60},
   P-only and PI) diverges to 116–127 K deviation.

3. *Mechanism.* The divergence is a growing reactor–jacket limit cycle: gain
   strong enough to reverse an excursion overshoots downward, the valve
   saturates at 0, and while coolant is off the jacket heats from 294 K to
   317 K in under a minute — destroying cooling authority for the next
   upswing. Physically, the unstable pole (+3.10 /min) and the jacket lag
   (−3.69 /min) sit at nearly the same frequency: the single loop must push
   its crossover well above the unstable pole while the jacket lag plus ZOH
   delay remove the phase needed to do it.

**Revision.** Cascade control — fast inner PI on T_j manipulating q_c
(K_c = −30 (L/min)/K, τ_I = 0.5 min), outer PI on T setting T_j_sp
(K_c = +3.5 K/K, τ_I = 3.0 min), thin PV filters (0.05 min), bumpless
setpoint ramping at 1 K/min, conditional-integration anti-windup in both
loops plus exact-increment external unwinding of the outer integral when the
valve pins. This is the standard industrial architecture for jacketed
exothermic reactors. The measured stability envelope of this design (what
breaks it, and at what value) is in `docs/DESIGN.md` §2.

**Revised acceptance criteria** (all enforced in `tests/test_control.py`):

| # | Criterion (revised) | Was | Why revised |
|---|---|---|---|
| 1 | Hold 350 K: mean error < 0.5 K, std < 1.2 K under noise | same | unchanged |
| 2 | Setpoint **+2 K** ramped at 1 K/min, overshoot < 2 K | +5 K step | +5 K is physically outside cooling authority: holding 355 K leaves ~9 % removal-capacity margin against a locally faster instability; every tuning diverges. See DESIGN §3 |
| 3 | Setpoint **−5 K** ramped at 1 K/min, undershoot < 2 K | −5 K step | steps replaced by ramps — industrial practice for exothermic reactors; the raw step undershoots ~9 K to the low-temperature alarm |
| 4 | Feed +5 K step: peak deviation ≤ 3 K | same | unchanged (passes: 2.10 K) |
| 5 | Anti-windup verified at mechanism level with synthetic signals, plus closed-loop recovery from a +2 K coolant-supply upset | closed-loop saturation demo | on this plant sustained valve saturation *is* the pre-runaway regime; no safe closed-loop windup demo exists (DESIGN §3–4) |

---

## D2 — Setpoint-tracking acceptance targets (spec §5 criteria)

Covered inside D1's revised criteria table (rows 2–3). Root cause is plant
physics — asymmetric cooling authority — not controller structure.
Quantification in `docs/DESIGN.md` §3.

## D3 — Anti-windup verification method (spec §7, test 3)

Covered inside D1's revised criteria (row 5). The mechanism-level unit test
found and fixed two real bugs in the cascade's external unwinding
(`docs/DESIGN.md` §3), which a passing closed-loop demo would likely have
masked.

## D4 — Week-1 notebooks and fault stubs

`notebooks/01_open_loop.ipynb`, `notebooks/02_closed_loop.ipynb`, and
`safeplant/faults/base.py` (interface stub, implementations in week 2) are
present per the spec skeleton. Scripts under `scripts/` remain the canonical
reproduction path; notebooks are exploration entry points
(`notebooks/README.md`).

---

## D5 — Fault interface: single `apply()` → three no-op hooks (approved)

The week-1 stub exposed one `apply()` method. A sensor bias, a heat-transfer
degradation, and a valve defect enter the control loop at three different
points, and a single method forces a fault to know about all of them. The
interface was revised to three hooks — `on_step`, `transform_measurement`,
`transform_actuation` — each fault overriding exactly one, with the per-step
call order fixed in `faults/base.py` and asserted by tests (DESIGN §8).

This was approved before implementation. It *strengthens* the week-1 safety
posture rather than relaxing it: the interlock is called on true state
between the measurement and actuation hooks, so it provably cannot be blinded
by a sensor fault, and the trip valve bypasses `transform_actuation`, so it
cannot be defeated by a stuck control valve. The one intentional coupling
(F4 acting on physical availability) is documented as such.

## D6 — Confounder bounds reduced from the roadmap (calibration-gated)

The roadmap specified ±10 % C_Af and ±5 K T_f benign confounders. Decision
(b) made these calibration-gated: keep the roadmap value only if the full
seed set stays trip-free, otherwise reduce to the measured safe limit and
document it. Calibration (`scripts/calibrate_confounders.py`, 10 seeds,
sustained worst-case) forced **both positive bounds down**:

- **C_Af +10 % → +4 %.** +10 % trips 10/10 (the week-1 dynamic-margin finding
  predicted this exactly). +5 % still trips 1/10 — not benign. +4 % is
  trip-free. Negative direction (−10 %) is benign and kept.
- **T_f +5 K → +4 K.** +5 K trips 2/10. Note this contradicts the week-1
  single-seed acceptance run (seed 7, which survived): the multi-seed rule
  caught a false pass. +4 K is trip-free. Negative direction (−5 K) is
  benign and kept.

Locked in `configs/confounders.yaml`; the full 120-min schedule is benign
0/10. Bounds may not be widened without re-running calibration.

## D7 — F5 has no severity axis; severe F3 trips are stochastic

Two labelling notes recorded for honesty about what the ground truth means:

- **F5 (analyser freeze)** has no mild/severe distinction under a hold-last
  model — freezing is freezing, and since the controller never reads C_A the
  loop is unaffected regardless of onset time. The two F5 conditions
  (`early`/`late`) differ only in onset (60 vs 90 min) and are labelled via
  the severity slot for dataset balance, not because one is worse.
- **F3 severe (J=40)** trips only 3/10 seeds. The locked-open valve leads to
  a quench-vs-runaway bifurcation that depends on the noise realisation at
  lockup (DESIGN §10). This is a real physical outcome, not a mis-set
  parameter: F3 severe is deliberately the one severe condition whose trip
  label is seed-dependent, and both outcomes are correct ground truth.

## D8 — Fault severity parameters revised from spec predictions (measured)

The Week 2 spec carried `[verify]` predictions for each fault's mild/severe
magnitudes. Three were revised after the calibration sweeps
(`/tmp` verification runs → DESIGN §10); each revision has a measured reason,
and in every case the mild variant is confirmed non-trip (decision c).

- **F2 mild `f_min 0.92 → 0.95`.** At f_min = 0.92 the fouling ramp exhausted
  control authority and tripped (measured trip at t ≈ 90.8 min). A mild fault
  must stay non-trip, so f_min was raised to 0.95: 0/10 trips across the train
  seeds, with a clear +26 L/min coolant-duty signature — the fault is still
  plainly present (the controller is working harder), it just no longer
  crosses the trip boundary.
- **F3 `J 5/20 → 20/40`.** The predicted deadbands were near-invisible in
  temperature (J = 5 and J = 20 gave T std ×1.01–1.08) because noise-driven
  commands keep punching through a small deadband; the real behavioural cliff
  — valve lockup — sits at J ≈ 40. The pair was shifted up so that mild = 20
  gives a genuine actuation-only signature (valve moves 9.6 → 7.1 per min, T
  essentially unchanged) and severe = 40 produces the lockup regime (T std
  ×10, stochastic quench-vs-runaway, 3/10 trips). This keeps mild detectable
  yet non-trip and makes severe qualitatively distinct rather than just "more
  of the same".
- **F4 mild `frac 0.80 → 0.75`.** At frac = 0.80 the availability drop was too
  shallow to leave a reliable fingerprint (coolant rarely reached the reduced
  limit). Lowered to frac = 0.75: 0/10 trips, but now the applied flow clips
  at the availability ceiling ~6.6 % of the post-onset window — a visible,
  labelable signature that is still comfortably non-trip.

## D9 — Predicted MSPC catch of F4 severe REFUTED (fast fault trips first)

The Part A prediction was that F4 severe would be caught by T² + SPE (large
excursion + command–flow divergence). Measured: MSPC catches it **0/10**. The
fault trips ~3-12 min after onset, before the classical persistence gate
(N=11 = 1.1 min) can fire — the safety interlock out-runs the monitoring layer.
Only the residual family, with a 0.2-min gate and a legitimate command-vs-flow
signal, warns in time (actuator residual 10/10 at 0.4 min). Registered as a
refuted prediction and, more usefully, as the Week-3 clean complementarity
result: on fast faults the classical baseline is structurally too slow.

## D10 — Predicted "process residual weak on F1" — RESOLVED by pairing

The prediction was that the one-step process residual would be weak on slow
sensor drift (the ramp bias nearly cancels in one-step differencing). The
paired same-seed metric (fault run alarms while matched nominal is silent)
resolves it cleanly: on F1 **mild** the process residual is **3/10 fault-only**
— CONFIRMED weak; on F1 **severe** it is **6/10 fault-only** — a real catch, via
the runaway acceleration (as true T diverges the one-step prediction cannot
keep up, independent of the sensor bias). So the prediction holds for the mild
case and is refuted for the severe case. F1 mild remains the documented Week-3
detection gap owned by the interlock's rate trip (decision d).

## D11 — Raw per-run detection rate is FAR-contaminated; use the paired metric

Registered because it governs how every Week-3 number is read and constrains
the LLM ablation. Raw "fraction of runs with ≥1 pre-trip alarm" is contaminated
by benign-confounder false alarms. The proof is intrinsic and empirical — no
independence assumption: the actuator residual "detects" F5 10/10 while its
actuator channel is **bit-identical to the same-seed nominal run**, and for many
conditions the matched nominal alarms in the same horizon as often as the fault
(e.g. F5 process residual: 6/10 fault vs **7/10 matched nominal**, only 2/10
fault-only). The benchmark therefore reports the **paired, confounder-controlled
fault-only** rate (fault alarms, matched same-seed nominal silent, identical
horizon) as the primary metric; raw detection is kept only for contrast. A
direct consequence is the correction of the F5 result: it is **not** a
mass-residual win (2/10 fault-only), and is no longer presented as one. Any
downstream comparison (the LLM ablation included) must use the paired metric.

## D12 — FAR-budget miss vs the locked Week-3 DoD (measured, not gated)

The locked Week-3 DoD implied a per-window held-out FAR ≤ 1 %. Measured on the
held-out nominal seed 9, the **combined** detectors do not meet it: **MSPC union
4.0 %** (T²-driven — benign confounders shift the operating point along normal
correlation directions and inflate T²) and **residual union 1.25 %**. The
individual residual monitors do meet it (**process 0.67 %, actuator 0.58 %**).
This is registered as a deviation from the DoD rather than tuned away — tuning
the limits to pass would require the reporting seed, which the locked leakage
discipline forbids. Accordingly the spec and tests were amended to assert that
FAR is **measured and reported correctly**, not that every method passes 1 %
(`test_far_is_measured_and_reported_not_budget_gated`). The over-budget MSPC
FAR is itself a Week-3 finding: static MSPC cannot separate benign confounders
from faults on this plant, which is precisely what motivates the physics
residuals.

## D13 — Predicted "F1 severe well-diagnosed" REFUTED

The Week-4 prediction was that F1 *severe* would be diagnosable via its
magnitude/runaway signature. Measured (RF, raw+residual, validation): F1 severe
recall is **0.55**, well below F1 mild (0.94). The severe runs trip quickly, so
they contribute few eligible windows, and those windows are rapidly-changing
(runaway) and atypical relative to the steady-drift mild windows that dominate
the class. The dangerous case is the harder one to diagnose — surfaced only
because recall is reported by severity (decision b); a pooled F1 recall of 0.85
would have hidden it.

## D14 — Predicted "F5 poorly diagnosed" REFUTED (detect-vs-diagnose inversion)

The prediction (carried from Week 3, where F5 was the hard *detection* case at
2/10 fault-only) was that F5 would be poorly *diagnosed*. Measured: F5 recall is
**1.0** — trivially diagnosed. A frozen analyser holds `C_A_meas` constant, so
its windowed standard deviation is exactly zero, and that single feature
separates F5 from every other class. This is not a contradiction of Week 3 but a
genuine finding about the two tasks and their feature representations: real-time
detection against benign confounders (Week 3) is hard, while classifying a
labelled window is trivial once a variance feature — which the Week-3 detectors
did not use — is available. Registered because it means an F5 "diagnosis win"
must be reported as the trivial variance-collapse result it is, not as evidence
that the harness is strong on observability faults.

## D15 — Predicted "LLM competitive with classical" REFUTED (clearly below)

The Week-5 pre-registered prediction was that the LLM would be "competitive but
not clearly better" than the classical baseline on macro-F1. Measured: LLM
raw+residual 0.5946 vs random-forest raw+residual 0.706 — a −0.111 gap, which
is not competitive. The gap is concentrated in the mild actuator faults (F3
mild recall 0.0, F4 mild 0.083, vs classical ~0.31 on both), where the LLM's
dev-derived caution rules fold ambiguous actuator evidence into nominal; the
LLM meanwhile beats the classical models on confounder robustness (nominal
recall 0.847 vs 0.72) and matches RF on F1 severe once residuals are present.
Registered as refuted rather than reframed: on the pooled headline number the
classical baseline remains the stronger diagnoser, and the Week-6 agent design
takes this into account (the gate's diagnosis input is the classical model, not
the LLM).

## D16 — Frozen bundle finalized locally before freeze; repo generator synced after

Process-transparency record. The bundle actually frozen and validated
(`0b19437b…`) contains a terminology consistency fix in interpretation rules 1
and 3 ("delivered flow" → "measured coolant flow") that was offered in review,
applied locally by the operator BEFORE freezing, and therefore not yet in the
repo's committed generator (which stood at `f4012ed5…`). After validation, the
repo generator was synced to the frozen artifact and verified to regenerate
`0b19437b…` byte-exactly (field-by-field diff confirmed rules 1/3 wording was
the only difference; all six few-shot texts identical). No post-freeze prompt
change occurred: validation ran exactly once against the frozen artifact, and
the sync is documentation catching up to the authority, not the reverse.
