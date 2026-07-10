# SafePlant Agent

**AI proposes. Physics simulator validates. Safety gate decides.**

A simulator-gated fault-diagnosis system for chemical process control, built
on a first-principles exothermic CSTR with a cooling jacket. The end goal
(week 6) is an LLM agent whose proposed actions are validated by
counterfactual simulator rollout before execution, with a hard safety
interlock underneath — and an ablation answering one question: do physics
residuals actually improve LLM fault diagnosis over raw sensor windows?

**Status: Week 1 complete** — plant, control, and safety foundation.
No LLM, no dashboard, by design (see `docs/WEEK1_SPEC.md` for the plan and
guardrails).

![Headline: coolant loss with vs without interlock](docs/figures/headline_coolant_loss.png)

Identical coolant-supply loss at t = 30 min. With the independent interlock,
the rate-of-rise trip fires 30 seconds after onset and the plant reaches cold
shutdown (290 K). Without it, the plant settles permanently on the ignited
branch at 386 K — a sustained safety-envelope violation. Both cases peak far
above the 380 K trip limit: the trip guarantees **termination**, not peak
clipping. That distinction, quantified, is the week's main safety finding —
see `docs/DESIGN.md`.

## Quickstart

```bash
pip install -e .          # or: pip install numpy scipy pandas pyyaml matplotlib pyarrow
pytest                    # 14 tests, ~12 s
python scripts/day1_verification.py   # steady state, eigenvalues, S-curve (the gate)
python scripts/make_figures.py        # reproduce the two headline runs + figure
python scripts/margin_study.py        # trip-recovery margin grid
python scripts/run_scenario.py configs/scenarios/nominal.yaml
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

## Repository map

```
configs/            plant, envelope, scenarios (all parameters live here)
safeplant/models/   CSTR ODEs, Jacobian, steady-state tools
safeplant/sim/      sensors (seeded noise), closed-loop integrator
safeplant/control/  PI + cascade with anti-windup, ramping, filtering
safeplant/safety/   envelope checker (pure), independent latching interlock
safeplant/run/      scenario runner: parquet log + provenance manifest
scripts/            day-1 gate, headline figures, margin study, CLI
safeplant/faults/   fault interface stub (implementations: week 2)
tests/              14 tests covering the six week-1 spec areas
docs/               WEEK1_SPEC.md, DESIGN.md, DEVIATIONS.md, figures
```

## Non-goals (this week) and limitations

No LLM, no UI, no fault library yet (week 2), no pressure/relief modelling —
temperature is the safety proxy. Valve duty under sensor noise is high and
documented rather than filtered away. Known model limitations are listed in
`docs/DESIGN.md` §6.
