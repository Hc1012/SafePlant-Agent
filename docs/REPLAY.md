# Where could the fallback have helped?

The screen declined 31 first LLM proposals that failed under the recorded fault. Four interventions recovered a pass. For the remaining **27** I asked a narrower question. Did any action in the existing menu pass from that alarm state?

| Recorded condition | No passing action | At least one passing alternative |
| --- | ---: | ---: |
| Sensor drift | 0 | 7 |
| Fouling | 8 | 1 |
| Valve stiction | 0 | 1 |
| Coolant supply | 10 | 0 |
| Total | 18 | 9 |

All nine cases with a passing alternative escalated. The experiment modelled escalation as continuing the controller (A0), with no human intervention. Maximum cooling (A3) passed in all nine. Eight also passed with moderate cooling. This is a **hindsight** result. The screen had uncertain hypotheses and stricter checks. The recorded fault would not have been available to a policy at decision time.

That distinction suggests two different follow-ups. Look at hypothesis coverage and escalation in the seven drift cases. For the ten supply cases, trying a different ranking over this same menu cannot recover a pass from the same simulated state. Neither observation establishes a better prospective policy. That requires fresh cases and a prespecified comparison.

## Reproduce the audit

[Case-level results](fallback-audit.json) · [Original decision counts](OUTCOMES.md) · [Simulator](../safeplant/agent/rollout.py)

From an installed checkout, run these commands at the repository root.

```sh
python -m scripts.build_replay
python -m pytest -q tests/test_replay.py
```

The builder checks the input digests and reruns seven physical actions from the saved decision state. It checks final pass flags and dense peaks (0.01 K tolerance) against the five logged methods on every included scenario. A4 is escalation, physically equivalent to A0 in this study. The diagnostic code uses the original simulator with controller state estimated at the alarm. It makes no model calls and never writes to the evaluation directory.

The seven interactive examples were chosen to illustrate contrasting outcomes. They are separate from the 27-case denominator. The browser draws sampled trajectories with linear interpolation. Time zero is the first alarm. Trips can result from a sustained rate even below 380 K. Temperatures after a trip reflect the simulator's interlock. The display uses absolute kelvin and elapsed minutes. These are educational simulations only.
