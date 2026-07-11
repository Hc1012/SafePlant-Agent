# SafePlant Agent — Week 4 Spec (LOCKED)

> **Locked decisions (as built):** (a) classical diagnosis only, no LLM until
> Week 5 (same frozen harness). (b) fault-type classes {nominal, F1–F5}, mild+
> severe pooled, 5-min non-overlapping windows; the eligible-window **support
> table is emitted and verified before fitting**; **F4 severe is NOT SCORABLE**
> (trips before a complete pre-trip window) and is never claimed as diagnosed;
> **recall is reported by mild/severe** so strong severe cases cannot hide weak
> mild. (c) fit on seeds 0–6, validate once on 7–9, eval sealed. (d) both
> logistic regression and random forest, fixed documented hyperparameters.
> (e) **primary ablation = raw vs raw+residual** (same raw block in both;
> residual block added only in the second); residual-only is a secondary
> result. Results: DESIGN §§17–20, DEVIATIONS D13–D14.


## Fault diagnosis: the classical baseline and the raw-vs-residual ablation harness

**AI proposes. Physics simulator validates. Safety gate decides.** Week 3 built
the *detection* layer — "is something wrong, and when" — and, more importantly,
established the discipline for reading it: a **paired, confounder-controlled**
metric, because raw detection rate is false-alarm-contaminated. Week 4 moves
from detection to **diagnosis** — "*which* fault is it" — and builds it the same
way the whole project is built: **the classical baseline first**, before any
LLM.

This is the week that constructs the scaffold for the project's central
question — *do physics residuals improve fault diagnosis over raw sensor
windows?* — and answers it **for a classical model**, so that when the LLM
enters this harness (Week 5) its result can be interpreted against a known,
non-LLM baseline. Everything is pre-registered: the task, the two feature
representations, the classifiers, the metrics, and per-class predictions are
fixed **before** implementation, and reported as **confirmed or refuted, never
enforced as tests** (the Week 3 rule).

Two Week-3 lessons are carried in as hard constraints, not afterthoughts: (1)
**benign confounders must not be diagnosable as faults** — confounded-nominal is
its own class and the metric does not reward calling a confounder a fault; (2)
**post-trip shutdown samples are excluded** — a window is only labelled with a
fault if that fault is active *and* pre-trip.

---

## 0. Scope, non-goals, and carried-forward constraints

**In scope (Week 4):**

- **The diagnosis task** — window-level multi-class classification over
  {nominal, F1, F2, F3, F4, F5}, on pre-trip windows, with honest labelling.
- **Two matched feature representations** — raw-sensor-window features vs
  physics-residual-window features, extracted over the *same* windows with the
  *same* statistics so the comparison isolates the representation.
- **Classical baseline classifiers** — an interpretable linear model
  (multinomial logistic regression) and a nonlinear ensemble (random forest),
  each trained on each representation. The **ablation** is raw-vs-residual for
  each classifier.
- **A pre-registered, leakage-safe evaluation** — macro-F1, per-class recall,
  and confusion matrices on a within-train validation split, eval sealed.

**Explicitly NOT in scope (deferred, named):**

- **No LLM.** Week 4 builds the harness and the classical baseline the LLM must
  beat; the LLM enters *this same harness* in Week 5 (decision (a) confirms
  this split). Deep sequence models are also out — the baseline is deliberately
  simple and interpretable.
- **No severity sub-classification.** The task is fault *type* (which of F1–F5),
  pooling mild+severe into one class per type, because "which fault" is the
  diagnosis question the LLM will face (decision (b)); severity is recoverable
  later but is not a Week-4 class.
- **No agent, no counterfactual rollout, no propose-validate-gate loop.** That
  is Week 6.
- **Eval stays sealed.** Seeds 100–109 are neither generated nor read. Week 4
  fits on train seeds 0–6 and validates on train seeds 7–9; the held-out eval
  is a later, explicitly declared step.

**Carried-forward constraints (from Week 3):**

- **Confounded-nominal is a class.** The classifier must separate faults from
  *confounded* normal operation, not from an unrealistically quiet plant. A
  benign confounder episode is labelled `nominal`.
- **Pre-trip only.** A window is labelled with a fault only where that fault is
  active and `t < trip_time`. Post-trip shutdown windows are dropped entirely
  (they are the interlock acting, not a diagnosable fault signature).
- **The observation contract is unchanged.** Features derive only from the five
  observed signals `[C_A_meas, T_meas, T_j_meas, u_cmd, q_c_meas]` (raw) or the
  physics residuals computed from them (residual). The hidden true applied flow
  and true state remain unavailable.

---

## 1. The diagnosis task

**Windows.** Fixed length **W = 50 samples (5 min)**, non-overlapping (stride =
W) within each run, to keep windows from one run correlated-but-not-duplicated.
Each window carries one label.

**Labelling (honest, pre-registered):**

- A window is labelled with fault class `Fx` iff the fault is active for the
  **entire** window (`t ≥ onset` throughout) **and** the whole window is
  pre-trip (`t < trip_time` throughout). Windows straddling the onset or the
  trip are **discarded** (ambiguous transition windows are not labelled).
- A window from a `nominal_confounded` run is labelled `nominal` — including
  windows that overlap a benign confounder episode. This is the constraint that
  forces the classifier to not diagnose confounders as faults.
- Post-trip windows are dropped.

**Classes.** {`nominal`, `F1`, `F2`, `F3`, `F4`, `F5`}. Mild and severe runs of
a fault type both contribute `Fx` windows. The class distribution is reported;
it is imbalanced (nominal windows dominate, and fast faults like F4 severe
contribute very few pre-trip windows), which is exactly why macro-F1 (not
accuracy) is the headline metric.

---

## 2. The two feature representations (matched)

Both are extracted over the **same windows** with the **same summary
statistics**, so any performance difference is attributable to the
representation, not to window length or feature choice.

**Raw-window features.** Per observed signal (5 channels), over the window:
mean, standard deviation, and least-squares slope → **15 features**. These are
the classical MSPC-style descriptors of what the sensors show.

**Physics-residual features.** Per residual channel — the three process-residual
components (mass, reactor-energy, jacket-energy) and the scalar actuator
residual (4 channels) — over the window: mean, standard deviation, slope, and
max-absolute → **16 features**. The residual channels are computed by the Week-3
generator (one-step prediction with the plant's own rhs at nominal parameters,
driven by the noisy measured flow), standardised by the Week-3 nominal residual
baseline so the thin mass channel is comparably scaled.

Feature scaling (mean/var) is fit on the **training split only** and applied to
validation, for both representations.

---

## 3. The classical baselines and the ablation

Two classifiers, chosen for interpretability and as honest floors (no deep
learning):

- **Multinomial logistic regression** — linear, coefficients are inspectable
  (which feature drives which class).
- **Random forest** — nonlinear, captures feature interactions; a stronger but
  still classical baseline.

Each is trained on each representation, giving four cells: {logreg, RF} ×
{raw, residual}. **The ablation is the raw-vs-residual comparison within each
classifier** — does the physics representation improve diagnosis for a fixed,
non-LLM model? This is the classical analogue of the eventual LLM ablation, and
its purpose is to make the LLM result interpretable: if residuals help the
classical model, and help the LLM more, that is a clean story; if residuals help
the classical model but not the LLM, that too is informative.

Hyperparameters are fixed a priori (documented), not tuned on validation, to
keep the baseline honest and the ablation clean. Any tuning that is done is on a
further split *within* the training seeds, never on validation and never on eval.

---

## 4. Metrics (pre-registered)

All on the **within-train validation split** (seeds 7–9); eval sealed.

- **Macro-F1 (headline)** — unweighted mean of per-class F1, so the dominant
  `nominal` class and the tiny fast-fault classes count equally. This is the
  number the ablation compares (raw vs residual, per classifier).
- **Per-class recall** — for each fault, the fraction of its windows correctly
  identified. This is where the honest per-fault story lives (F5 and the mild
  actuator faults are expected to be low).
- **Confusion matrix** — the full picture: which faults are confused with each
  other and which collapse into `nominal`. The `nominal` row/column is the
  confounder-robustness check (do confounder windows get misdiagnosed as
  faults?).
- **Run-level diagnosis (secondary)** — majority vote of a run's window labels,
  reported for context; the window level is primary because it is what the LLM
  will face.

---

## 5. Pre-registered predictions (reported confirmed/refuted, not enforced)

Grounded in the Week-3 paired results:

- **Well-diagnosed:** F2 (distinct energy/duty signature — SPE and the energy
  residual were 8–9/10 fault-only in Week 3) and F4 *severe* (the actuator
  residual's clean signature). F1 *severe* diagnosable via its magnitude/runaway
  signature.
- **Poorly diagnosed (expected to collapse toward `nominal` or into each
  other):** F5 (Week 3: best 2/10 fault-only — a frozen sensor at steady state
  is near-indistinguishable from benign wander), F3 *mild* and F4 *mild* (0/10
  fault-only in Week 3). These will drag macro-F1 down, honestly.
- **Representation ablation:** the residual representation is predicted to
  **help on F2** (energy residual is a direct, low-variance signature) and
  possibly **F5** (mass residual), and to be **roughly neutral on F1** (a
  magnitude fault the raw window sees directly). Net prediction: a **modest
  macro-F1 improvement from residuals, concentrated on the physics-grounded
  faults** — not a blowout. If residuals do *not* help the classical model, that
  is a genuine and important finding for the LLM ablation to reckon with.
- **Confounder robustness:** the `nominal` class is predicted to be well
  separated from severe faults but **confused with the mild actuator faults**
  (F3/F4 mild) — the honest hard boundary, since those faults were themselves
  indistinguishable from confounders in Week 3.

---

## 6. Leakage discipline (non-negotiable)

- **Seed-level split, no window leakage.** All windows from a given run go
  entirely to one split. Fit on seeds **0–6**, validate on seeds **7–9**. A
  window and another window from the same run never straddle the split.
- **Feature scaling and every fitted parameter come from the training split
  only.**
- **No tuning on validation, none on eval.** Hyperparameters are a-priori-fixed
  or tuned on a sub-split of the training seeds; validation is measured once.
- **Eval sealed.** Seeds 100–109 neither generated nor read. A structural test
  asserts no eval seed appears in any fit/validation input and no eval artifact
  exists.

---

## 7. Tests (Week 4 DoD) — machinery, integrity, leakage; never prediction-enforcement

1. **Synthetic classifier sanity** — on a constructed linearly-separable
   multi-class dataset, each baseline attains high macro-F1; on pure-noise
   labels it attains chance — the machinery discriminates when there is signal
   and does not hallucinate when there is none.
2. **Window labelling honesty** — windows straddling onset or trip are dropped;
   no post-trip window is labelled with a fault; `nominal_confounded` windows are
   labelled `nominal` even when overlapping a confounder episode.
3. **Feature-extraction integrity** — raw features are 15-D, residual features
   16-D, deterministic (same run → identical features), with no NaNs on valid
   windows.
4. **Split integrity / leakage guard** — fit and validation seed sets are
   disjoint and contain no eval seed; no run contributes windows to both splits;
   no eval artifact on disk.
5. **Benchmark-output integrity** — the {classifier × representation} macro-F1
   table and confusion matrices have the expected shape and regenerate
   byte-identically (portable results hash).

Target: the existing 49 tests stay green (with the dataset-dependent ones
skipping cleanly on a bare checkout), plus the Week-4 additions.

---

## 8. Definition of Done

- `safeplant/diagnose/` — window extraction + honest labelling, the two feature
  families, the classical baselines, and the ablation scorer, all reading the
  Week-3 observation/residual contracts.
- One reproduce command (`scripts/run_diagnosis.py --split train`) that builds
  windows, fits on seeds 0–6, validates on 7–9, and writes the macro-F1 ablation
  table + per-class recall + confusion matrices + a portable results hash.
- One headline figure: the raw-vs-residual confusion-matrix pair (or the
  per-class recall comparison), making the ablation legible at a glance.
- DESIGN §17+ with the measured ablation, per-class results, the confounder-
  robustness read, and confirmed/refuted predictions; DEVIATIONS for any
  prediction that loses; README status → Week 4.
- Eval still sealed; no eval runs generated.

Build order after lock: the window/labelling layer first (it is the foundation
and the place the Week-3 honesty constraints live), then the two feature
families, then the baselines and the ablation.

---

## 9. Decisions to lock before I build

1. **(a) The LLM split.** Confirm Week 4 = classical diagnosis baseline + the
   two-representation ablation harness, **no LLM**, with the LLM entering this
   same harness in Week 5? (Recommended: it keeps baseline-first intact and
   makes the LLM result interpretable. The alternative — pulling the LLM into
   Week 4 — collapses two weeks and loses the clean classical anchor.)
2. **(b) Classes and window length.** Confirm fault-*type* classes {nominal,
   F1–F5} pooling mild+severe, and W = 50 samples (5 min)? Or keep severity as
   separate classes / a different window length?
3. **(c) Train-only operation.** Confirm fit on seeds 0–6, validate on 7–9,
   eval sealed, **no held-out eval this week**? (The validation numbers are
   in-distribution; the true generalization number waits for the sealed eval.)
4. **(d) The classical models.** Logistic regression + random forest, both
   reported, hyperparameters a-priori-fixed? Or a single specified model?
5. **(e) Feature representations.** Summary-stat features (15 raw / 16 residual,
   interpretable) for the classical baseline — with the understanding that the
   Week-5 LLM will receive a richer/rawer window? Or flattened raw windows for
   the classical model too?

Answer these and I'll build the window/labelling layer first, carrying the
Week-3 honesty constraints (confounders-are-nominal, pre-trip-only) into the
foundation.
