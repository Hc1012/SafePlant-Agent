"""The frozen prompt bundle (WEEK5_SPEC §3): system prompt + six few-shot
examples + structured schema + model settings, hashed as one artifact.

Fault signatures in the system prompt are DESIGN knowledge (from the Week-1/2
fault definitions), legitimately provided. "Fitting" is refining wording on the
dev seeds (0-6) only; the bundle is then frozen and hashed, and seeds 7-9 are
scored once against this exact hash.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

from .fewshot import select_fewshot, window_id
from .render import render_window
from .schema import DIAGNOSIS_SCHEMA, SCHEMA_DESCRIPTION, SCHEMA_NAME
from ..diagnose.features import run_residual_matrix
from ..diagnose.windows import extract_windows

# Model settings (decision b): claude-sonnet-5, NO temperature param (model
# rejects non-default sampling), thinking disabled, fixed max_tokens.
SETTINGS = {
    "model": "claude-sonnet-5",
    "max_tokens": 1024,
    "thinking": "disabled",
    "structured_output": SCHEMA_NAME,
    # deliberately NO "temperature" key
}

BASE_SYSTEM = """You are a process-safety diagnostic assistant for a continuous \
stirred-tank reactor (CSTR) running an exothermic reaction under cascade \
temperature control. Coolant flows through a jacket; a controller adjusts the \
coolant flow to hold the reactor near 350 K with reactor concentration near \
0.5 mol/L.

You are given a 5-minute window of operating data (summary statistics per \
signal) and must report the single most likely condition. Benign disturbances \
are normal: the feed composition and feed temperature wander within safe bounds \
(confounders). Do NOT diagnose a fault merely because signals move — only when \
the pattern matches a fault signature below.

Conditions:
- nominal: healthy operation (possibly with benign feed wander). Signals stay \
near setpoint and steady.
- F1 (temperature-sensor drift): the reactor temperature sensor develops a \
growing bias, so the controller acts on a wrong reading. The measured \
temperature may look calm or show a modest sustained trend; severe cases push \
the true reactor toward runaway.
- F2 (heat-transfer fouling): the jacket fouls, so the controller must command \
progressively MORE coolant to reject the same heat. Signature: coolant command \
and measured coolant flow trend upward over the window while temperature holds \
near setpoint.
- F3 (valve stiction): the coolant valve sticks, so the commanded flow and the \
measured coolant flow decouple. Signature: a mismatch between commanded flow and \
measured coolant flow (an elevated or erratic gap between the two); severe \
lockup leaves the measured flow nearly constant while the command moves, and \
temperature variability rises.
- F4 (coolant-supply loss): available coolant drops, so the measured coolant \
flow is capped below the command. Signature: a sustained mismatch with the \
command ABOVE the measured coolant flow (the measured flow clipped below what \
is commanded).
- F5 (analyser freeze): the composition analyser holds its last value, so the \
reactor-concentration signal is essentially CONSTANT (near-zero standard \
deviation) even as other signals move.

Interpretation rules (apply to every window):
- A five-minute window is LOCAL. Do not rule out F2 merely because the coolant \
command and measured coolant flow have a downward (negative) slope during this \
particular window; sustained high coolant demand, a colder jacket, and \
temperature held near setpoint can still indicate fouling even when the local \
slope is downward. Conversely, an upward coolant slope ALONE is not sufficient \
for F2, because benign feed confounders can produce it.
- The coolant-flow readback is very noisy, so a large standard deviation in the \
flow signal ALONE does not justify F3 or F4. Prioritise a persistent offset or \
trend and physical consistency across signals.
- Severe F3 valve lockup or quench can appear as the controller command and \
measured coolant flow becoming almost CONSTANT while reactor temperature and \
concentration are far from their targets. Classify that pattern as F3, not F1.
- F1 sensor drift does not require the measured temperature itself to visibly \
drift within a window. The controller can hold the faulty reading near setpoint \
while concentration, jacket behaviour, and coolant demand become physically \
inconsistent. Do not classify such a window as F2 solely because coolant demand \
rises.

Report exactly one condition using the provided structured-output tool."""

RESIDUAL_ADDENDUM = """

This window also includes PHYSICS RESIDUALS: the difference between each \
measurement and a one-step-ahead prediction from a first-principles model of the \
reactor. In healthy operation every residual stays near zero. Use them as \
evidence, with care:
- A positive or growing reactor- or jacket-energy-balance residual supports F2 \
(fouling), and can indicate fouling together with sustained high coolant demand \
and a colder jacket even when the local coolant slope is downward.
- A large actuator-residual standard deviation or max-absolute value ALSO occurs \
in nominal operation because the flow readback is noisy, so it must NOT alone \
justify F3 or F4; require a persistent offset or trend.
- A mass-balance residual that departs from zero while the concentration is \
frozen supports F5.
- For F1, the balance residuals can become physically inconsistent while the \
measured temperature looks steady near setpoint."""


@dataclass
class PromptBundle:
    base_system: str
    residual_addendum: str
    fewshot: list[dict]                    # {window_id, gold, raw_text, both_text}
    schema: dict
    schema_name: str
    schema_description: str
    settings: dict
    bundle_hash: str = ""

    def system_for(self, condition: str) -> str:
        sys = self.base_system
        if condition == "raw+residual":
            sys = sys + self.residual_addendum
        ex = []
        for e in self.fewshot:
            txt = e["both_text"] if condition == "raw+residual" else e["raw_text"]
            ex.append(f"\nExample window:\n{txt}\nCorrect condition: {e['gold']}")
        return sys + "\n" + "\n".join(ex)

    def user_for(self, query_text: str) -> str:
        return f"Operating window to diagnose:\n{query_text}\n\nReport the single most likely condition."


def _render_by_id(all_windows, resid_cache, split_root, wid, condition):
    w = next(w for w in all_windows if window_id(w) == wid)
    seg = None
    if condition == "raw+residual":
        if w.run_id not in resid_cache:
            resid_cache[w.run_id] = run_residual_matrix(split_root, w.run_id)
        seg = resid_cache[w.run_id][w.start_idx:w.start_idx + w.signals.shape[0]]
    return render_window(w.signals, seg, condition), w.label


def build_bundle(split_root: str | Path) -> PromptBundle:
    split_root = Path(split_root)
    W = extract_windows(split_root)
    fs_ids = select_fewshot(split_root)
    resid_cache: dict = {}
    fewshot = []
    for cls, wid in fs_ids.items():
        raw_text, gold = _render_by_id(W, resid_cache, split_root, wid, "raw")
        both_text, gold2 = _render_by_id(W, resid_cache, split_root, wid, "raw+residual")
        assert gold == gold2 == cls
        fewshot.append({"window_id": wid, "gold": gold,
                        "raw_text": raw_text, "both_text": both_text})
    b = PromptBundle(
        base_system=BASE_SYSTEM, residual_addendum=RESIDUAL_ADDENDUM,
        fewshot=fewshot, schema=DIAGNOSIS_SCHEMA, schema_name=SCHEMA_NAME,
        schema_description=SCHEMA_DESCRIPTION, settings=SETTINGS)
    payload = {"base_system": b.base_system, "residual_addendum": b.residual_addendum,
               "fewshot": b.fewshot, "schema": b.schema, "schema_name": b.schema_name,
               "settings": b.settings}
    b.bundle_hash = hashlib.sha256(
        json.dumps(payload, sort_keys=True).encode()).hexdigest()
    return b


def save_bundle(b: PromptBundle, path: str | Path) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps({
        "base_system": b.base_system, "residual_addendum": b.residual_addendum,
        "fewshot": b.fewshot, "schema": b.schema, "schema_name": b.schema_name,
        "schema_description": b.schema_description, "settings": b.settings,
        "bundle_hash": b.bundle_hash}, indent=2))


def _hash_of(b: PromptBundle) -> str:
    payload = {"base_system": b.base_system, "residual_addendum": b.residual_addendum,
               "fewshot": b.fewshot, "schema": b.schema, "schema_name": b.schema_name,
               "settings": b.settings}
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def load_bundle(path: str | Path) -> PromptBundle:
    """Load a FROZEN bundle and verify its recorded hash matches its content.
    This is the freeze-integrity check: validation must run against the exact
    frozen artifact, so a tampered bundle is rejected (WEEK5_SPEC §3)."""
    d = json.loads(Path(path).read_text())
    b = PromptBundle(
        base_system=d["base_system"], residual_addendum=d["residual_addendum"],
        fewshot=d["fewshot"], schema=d["schema"], schema_name=d["schema_name"],
        schema_description=d["schema_description"], settings=d["settings"],
        bundle_hash=d["bundle_hash"])
    recomputed = _hash_of(b)
    if recomputed != b.bundle_hash:
        raise ValueError(
            f"frozen bundle hash mismatch: recorded {b.bundle_hash[:12]} != "
            f"recomputed {recomputed[:12]} — bundle was modified after freeze")
    return b
