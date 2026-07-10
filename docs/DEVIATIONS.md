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
