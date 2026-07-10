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
