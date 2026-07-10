# SafePlant Agent — Week 1 Specification

**Simulator-Gated AI Fault Diagnosis for Chemical Process Control**

> AI proposes. Physics simulator validates. Safety gate decides.

Week 1 builds the plant, the controller, the safety envelope, and the run infrastructure. No ML, no LLM, no dashboard. If the plant isn't trustworthy, nothing built on top of it means anything.

---

## 0. Scope, non-goals, and model assumptions

**In scope (week 1):** first-principles CSTR simulator, sensor model with noise, PI temperature control, two-tier safety envelope with a hard interlock, deterministic run logging with provenance manifests, tests, and two headline demonstration runs.

**Explicit non-goals (write these into the README):** pressure/relief dynamics, cascade control, multi-unit flowsheets, reaction networks beyond A→B, economics/optimisation, reinforcement learning, any UI. These are cut deliberately, not forgotten.

**Model assumptions (state them — this is the model card):**

1. Perfectly mixed liquid-phase reactor; constant volume V (level control assumed perfect, so feed flow q is constant and equal to outflow).
2. Single irreversible first-order exothermic reaction A → B.
3. Constant physical properties (ρ, C_p) over the operating range.
4. No vapour phase and no pressure state. Temperature T and its rate of rise are the safety proxies. Say this plainly in the README: in a real reactor, overpressure is the killer; here, T ≥ trip stands in for it.
5. Jacket modelled as a single well-mixed volume (no spatial distribution).

---

## 1. Process model

Three states, one manipulated variable, three disturbance inputs.

**States**

| Symbol | Meaning | Units | Nominal |
|---|---|---|---|
| $C_A$ | Reactant concentration in reactor | mol/L | ≈ 0.5 |
| $T$ | Reactor temperature | K | ≈ 350 |
| $T_j$ | Jacket temperature | K | ≈ 300 |

**Manipulated variable:** coolant flow $q_c$ ∈ [0, 200] L/min (nominal ≈ 60).
**Disturbances:** feed concentration $C_{Af}$, feed temperature $T_f$, coolant supply temperature $T_{j,in}$.

**Equations**

Reaction rate (Arrhenius):

$$k(T) = k_0 \, e^{-E/(RT)}$$

Mass balance on A:

$$\frac{dC_A}{dt} = \frac{q}{V}\left(C_{Af} - C_A\right) - k(T)\,C_A$$

Reactor energy balance:

$$\frac{dT}{dt} = \frac{q}{V}\left(T_f - T\right) + \frac{(-\Delta H_r)}{\rho C_p}\,k(T)\,C_A - \frac{UA}{V \rho C_p}\left(T - T_j\right)$$

Jacket energy balance:

$$\frac{dT_j}{dt} = \frac{q_c}{V_j}\left(T_{j,in} - T_j\right) + \frac{UA}{V_j \rho_j C_{p,j}}\left(T - T_j\right)$$

Sign conventions: $-\Delta H_r > 0$ (exothermic); heat flows reactor → jacket when $T > T_j$.

## 2. Parameters

**Reactor set** — this is the canonical benchmark CSTR used across the process-control literature (Seborg/Bequette lineage). Keep it: it anchors your plant to decades of published dynamics.

| Parameter | Value | Units |
|---|---|---|
| $q$ | 100 | L/min |
| $V$ | 100 | L |
| $C_{Af}$ | 1.0 | mol/L |
| $T_f$ | 350 | K |
| $k_0$ | 7.2 × 10¹⁰ | min⁻¹ |
| $E/R$ | 8750 | K |
| $-\Delta H_r$ | 5.0 × 10⁴ | J/mol |
| $\rho C_p$ | 239 | J/(L·K) |
| $UA$ | 5.0 × 10⁴ | J/(min·K) |

**Jacket set** — constructed for this project, chosen so the classic operating point is recovered exactly. Treat as provisional until you verify (Day 1 task below).

| Parameter | Value | Units |
|---|---|---|
| $V_j$ | 20 | L |
| $\rho_j C_{p,j}$ | 4180 | J/(L·K) (water) |
| $T_{j,in}$ | 290 | K |
| $q_c$ range | [0, 200] | L/min |

**Design operating point** (verify, don't trust):

$$\left(C_A, T, T_j\right) \approx (0.5\ \text{mol/L},\ 350\ \text{K},\ 300\ \text{K}), \qquad q_c \approx 59.8\ \text{L/min}$$

Consistency check you can do on paper: $k(350) = 7.2\times10^{10} e^{-25} \approx 1.0$ min⁻¹, so the mass balance gives $C_A = 0.5$; heat generation $= (5\times10^4/239)(1.0)(0.5) \approx 104.6$ K/min, heat removal $= (5\times10^4 / (100 \cdot 239))(350-300) \approx 104.6$ K/min. Balanced.

**Day 1 verification tasks (mandatory):**

1. Solve the steady-state equations numerically (`scipy.optimize.fsolve`) at nominal inputs and confirm the design point.
2. Sweep $q_c$ from 0 to 200 and plot the steady-state locus of T. Expect steady-state multiplicity (the classic S-curve). Save this figure — it goes in the README.
3. Compute the Jacobian at the design point and its eigenvalues. This operating point is expected to sit on the open-loop-unstable branch. **If it does, that is the feature, not a bug**: an unstable design point is why the controller must exist and why losing cooling is genuinely dangerous. If your numbers say otherwise, stop and reconcile before writing another line of code.
4. Record the verified steady state and eigenvalues in `docs/DESIGN.md`. This is your first provenance artifact.

## 3. Sensor model and integration

**Sensors** (all noise from a single seeded RNG):

| Signal | Sample period | Noise σ | Notes |
|---|---|---|---|
| $T$ | 0.1 min | 0.3 K | thermocouple |
| $T_j$ | 0.1 min | 0.3 K | |
| $C_A$ | 1.0 min | 1.5 % of reading | composition analyser — slow on purpose |
| $q_c$ (measured) | 0.1 min | 1 % | flow meter |

Noise is present from day 1. Every downstream claim (PCA limits, residual thresholds, detection delays) is meaningless on noiseless data.

**Integration scheme:** work in minutes as the base time unit (the parameters are per-minute). Discrete control loop with period Δt = 0.1 min; between control samples, integrate the continuous ODEs with `scipy.integrate.solve_ivp` (LSODA or Radau — the dynamics stiffen near runaway) under zero-order hold on $q_c$. Never hand-roll Euler for this plant.

**Determinism:** identical (config, seed) must produce a bit-identical trajectory. This is a test, not an aspiration.

## 4. Safe operating envelope

Two tiers, exactly as a real plant does it: alarms warn the operator (later: the agent); trips act independently of both.

**Trip limits (hard — interlock fires):**

| Condition | Limit | Rationale |
|---|---|---|
| High reactor temperature | $T \geq 380$ K | runaway proxy |
| Rate of rise | $dT/dt \geq 8$ K/min sustained ≥ 0.5 min | runaway onset |

**Alarm limits (soft — logged, later shown to the agent):**

| Condition | Limit |
|---|---|
| T high / low | 365 K / 335 K |
| Quality band | $C_A \notin [0.4, 0.6]$ mol/L |
| Jacket high | $T_j \geq 330$ K |
| Control authority | $q_c$ ≥ 90 % of max for ≥ 2 min |

That last alarm matters: a saturated coolant valve is the leading indicator that the plant is running out of headroom — it will fire before the temperature alarms during fouling, and the diagnosis agent should eventually learn to read it.

**Interlock action on trip:** $q_c \to q_{c,max}$ **and** feed cut ($q \to 0$). Implemented in `safety/interlock.py`, and it must act on *true* state crossing, independent of the controller and (later) of the agent — that independence is the entire safety architecture of the project.

**Week-1 safety-margin study (half a day, and the most chemically interesting task of the week):** from a grid of pre-trip states, fire the interlock and simulate forward. Does the plant always return to a safe cold state, or are there states inside the envelope from which the trip cannot recover (remaining $C_A$ inventory burns off faster than max cooling can remove)? If the 380 K trip is too late anywhere reachable, lower it until it isn't, and document the margin calculation. This paragraph in your README is worth more than any dashboard.

## 5. Baseline controller

PI on reactor temperature, manipulating coolant flow.

**Sign discipline (the classic bug — settle it first):** $\partial T / \partial q_c < 0$. With error defined $e = T_{sp} - T$ and law $u = u_{bias} + K_c e + (K_c/\tau_I)\int e\,dt$, the gain $K_c$ is **negative** (temperature above setpoint → error negative → coolant must increase). Before tuning anything, run a 2-minute open-loop step of +10 L/min in $q_c$ and confirm T falls.

**Tuning procedure:** the design point is expected open-loop unstable, so tune closed-loop. Start P-only with $K_c \approx -2$ (L/min)/K and confirm stabilisation; add integral action with $\tau_I \approx 5$ min; refine. The starting numbers are guesses to be replaced by your step-test results, not gospel.

**Required behaviour (acceptance tests):**

1. Holds the design point indefinitely under sensor noise.
2. Tracks ±5 K setpoint steps with < 2 K overshoot.
3. Rejects a +5 K step in $T_f$ with peak deviation ≤ 3 K.
4. Anti-windup: drive the MV to saturation (e.g., a large $T_{j,in}$ upset), remove the upset, and confirm recovery without integral-windup overshoot. Use a clamped integrator or back-calculation.

MV clamped to [0, 200] L/min. Cascade control and valve dynamics are deliberately out of scope this week (stiction arrives with the fault library and brings valve realism with it).

## 6. Fault library — specification now, implementation week 2

Define the interfaces and ground-truth logging this week so week 2 is pure implementation. Every fault is parameterised by magnitude and onset time, and every run logs `fault_id`, onset, parameters, and a per-timestep active flag. Classes follow the standard sensor / actuator / process / utility taxonomy — diagnosis will be scored per class later.

| ID | Fault | Class | Model | Severity grid | Signature |
|---|---|---|---|---|---|
| F1 | T-sensor drift | sensor | measured T bias ramp, rate r | 0.05 / 0.1 / 0.2 K/min | controller chases the lie; *true* T walks away while the trend looks calm — the insidious one |
| F2 | Jacket fouling | process | $UA(t) = UA_0(1-\varphi(t))$, ramp | φ → 0.2 / 0.35 / 0.5 over 60–180 min | slow drift up in T and $q_c$; authority alarm fires first |
| F3 | Coolant valve stiction | actuator | deadband model: valve moves only when \|command − position\| > d (extend to slip-jump later if wanted) | d = 2 / 5 / 10 L/min | limit cycling — unmistakable once seen |
| F4 | Coolant supply loss | utility | $q_{c,max}$ step to 50/20/0 %, or $T_{j,in}$ step +10–20 K | abrupt | the safety event; interlock's reason to exist |
| F5 | Analyser freeze | sensor | $C_A$ reading held at last value | — | invisible until something consumes $C_A$ measurements |

**Confounders (mandatory, not optional):** feed disturbances — $C_{Af}$ ±10 % steps, $T_f$ ±5 K ramps — present in normal-operation data and in evaluation scenarios. Without them, "diagnosis" degenerates into "anything abnormal is the one fault I injected," and the whole evaluation is fake. This is the single most common way projects in this genre cheat without noticing.

## 7. Repository skeleton

```
safeplant/
├── README.md              # one-liner, scope, non-goals, model card, status, two headline figures
├── pyproject.toml
├── configs/
│   ├── plant_nominal.yaml     # all parameters — never hardcode
│   ├── envelope.yaml          # alarm + trip limits
│   └── scenarios/             # one YAML per runnable scenario
├── safeplant/
│   ├── models/cstr.py         # ODE right-hand side + params dataclass (pure function, no I/O)
│   ├── sim/integrator.py      # ZOH control loop around solve_ivp
│   ├── sim/sensors.py         # sampling, noise, (later) sensor faults
│   ├── control/pi.py          # PI with anti-windup + MV clamps
│   ├── safety/envelope.py     # limit definitions + trajectory checker (pure)
│   ├── safety/interlock.py    # trip logic — independent of controller
│   ├── faults/base.py         # fault interface + ground-truth logging (stubs this week)
│   └── run/scenario.py        # config → simulation → parquet log + manifest
├── scripts/run_scenario.py    # CLI: python scripts/run_scenario.py configs/scenarios/coolant_loss.yaml
├── notebooks/
│   ├── 01_open_loop.ipynb     # S-curve, steady states, eigenvalues, step responses
│   └── 02_closed_loop.ipynb   # controller acceptance runs
├── tests/
└── docs/DESIGN.md             # derivations, verified steady states, margin study
```

**Run manifest (every run, no exceptions):** run id, git SHA, config hash, seed, package versions, timestamps. Logs to parquet. This is the RepoVeritas provenance habit transplanted — day one, not retrofitted.

**Tests (all green = week 1 done):**

1. `test_steady_state` — fsolve residuals < tol at the design point.
2. `test_balance_closure` — noiseless nominal run: model residuals ≈ 0 to machine precision.
3. `test_controller` — sign, stabilisation, disturbance rejection bounds.
4. `test_envelope_checker` — synthetic trajectories, known verdicts.
5. `test_interlock_recovery` — coolant-loss scenario: trip fires, T returns below 365 K, stays there.
6. `test_determinism` — same seed + config → identical trajectory hash.

## 8. Definition of done — end of week 1

- [ ] Steady states verified numerically; S-curve plotted; design-point eigenvalues recorded in DESIGN.md.
- [ ] Plant integrates deterministically with noisy, correctly-sampled sensors; runs logged with manifests.
- [ ] PI controller passes all four acceptance behaviours.
- [ ] Envelope checker + interlock implemented; safety-margin study done and written up.
- [ ] All six tests green; `pytest` clean.
- [ ] **Headline run A:** coolant supply loss *with* interlock — trip fires, plant recovers. One command reproduces it.
- [ ] **Headline run B:** identical event, interlock disabled — envelope violated, temperature runs away. One command.
- [ ] README carries the one-liner, scope, non-goals, model card, both headline figures, and an honest status line ("plant + safety layer only; detection, diagnosis, and the agent gate are not built yet").

Plot A next to Plot B is the week's money shot: the same physics, with and without protection. It is the seed of the eventual failure gallery and the visual argument for why the gate exists.

## 9. Guardrails — how this stays out of dashboard territory

1. **No UI.** Matplotlib PNGs in notebooks. If a Streamlit import appears before week 6, delete the branch.
2. **No LLM code before week 3, no exceptions.** The agent only arrives once the plant, baselines, and residual generator are validated. Skip this gate and the project collapses into a chatbot wearing a hard hat.
3. **Noise from day 1, confounders from day 1 of evaluation design.** See §3 and §6 — these two are what separate a measured system from a rigged demo.
4. **"Digital twin" appears in exactly one sense:** the simulator validating proposed actions before execution (the week-4 gate). Never as a synonym for "dashboard." Define the term once in the README and use it only there.
5. **All parameters live in versioned configs.** A result that can't name its config hash doesn't exist.
6. **Don't trust this document's numbers.** The reactor set is literature-canonical; the jacket set is constructed. Day-1 verification is what makes them yours.

---

## Appendix — residual generator (week 3 preview, so the week-1 design leaves room for it)

The diagnosis ablation ("do physics residuals beat raw sensors?") needs balance residuals computed from *measured* signals:

$$r_{mass} = \frac{q}{V}(C_{Af} - \hat{C}_A) - k(\hat{T})\hat{C}_A - \frac{d\hat{C}_A}{dt}, \qquad r_{energy} = \text{(reactor energy balance, measured)}, \qquad r_{jacket} = \text{(jacket balance, measured)}$$

Under no fault these sit at noise level; under fault, specific residuals deviate in fault-specific directions (fouling shows in the energy balances but not the mass balance; sensor drift shows everywhere the lying sensor is used — that asymmetry is the diagnostic information). Known hard part: estimating derivatives from noisy signals — plan on Savitzky–Golay filtering, and expect to spend real time on window length. Nothing to build this week; just don't design the logging schema in a way that makes computing these painful later.
