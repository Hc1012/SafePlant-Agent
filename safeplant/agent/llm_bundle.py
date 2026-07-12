"""Frozen Week-6 LLM action-proposal bundle."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from .actions import ACTIONS, menu_text

PROPOSAL_SCHEMA = {
    "type": "object",
    "properties": {
        "action_id": {"type": "string", "enum": list(ACTIONS)},
        "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0},
        "rationale": {"type": "string"},
    },
    "required": ["action_id", "confidence", "rationale"],
    "additionalProperties": False,
}
SCHEMA_NAME = "propose_safeplant_action"
SCHEMA_DESCRIPTION = ("Select exactly one registered SafePlant action, with a "
                      "confidence and a rationale of at most 40 words.")
SETTINGS = {
    "model": "claude-sonnet-5",
    "max_tokens": 512,
    "thinking": "disabled",
    "structured_output": SCHEMA_NAME,
}

BASE_SYSTEM = """You are the proposal component of SafePlant Agent for an
exothermic continuous stirred-tank reactor under cascade temperature control.
You NEVER actuate the plant. You select exactly one action from a fixed menu;
a first-principles simulator and quantitative safety gate independently test it.

Your objective is lexicographic:
1. Avoid a trip or unsafe temperature excursion.
2. Avoid unnecessary physical intervention on nominal/confounded operation.
3. Avoid unnecessary operator escalation.
4. Among similarly safe choices, preserve product quality and coolant economy.

Treat the RF diagnosis as useful but fallible, especially for subtle F3/F4.
Detector flags are complementary evidence, not ground truth. A low RF
confidence, a small top-1/top-2 margin, or conflicting evidence should make you
more willing to escalate rather than invent certainty.

Action guidance:
- A0 is preferred for nominal operation and F5 analyser freeze when physical
  stability is not threatened. F5 needs operator attention to measurement
  integrity, but maximum cooling is not a physical remedy.
- For F1 temperature-sensor drift, manual coolant hold removes the corrupted
  feedback path: A1a is near nominal duty, A1b is moderate cooling, A1c is
  stronger. Avoid assuming the measured temperature is the true temperature.
- For F2 fouling, A2a/A2b lower the temperature setpoint through the intact
  cascade and buy stability margin; choose the larger reduction when evidence
  suggests a severe margin loss.
- For F3 valve stiction, manual commands may still be defeated by the stuck
  valve. A3 is the strongest registered attempt; A4 is appropriate when the
  state is already ambiguous or severe.
- For F4 coolant-supply loss, A3 cannot create unavailable coolant. Mild cases
  may still benefit from A3; a fast/severe case should be escalated because the
  independent interlock is the backstop.
- A3 is not a default policy: it can safely quench healthy product while causing
  large quality and coolant cost.
- Use A4 when uncertainty or apparent severity makes a specific intervention
  unjustified. Do not use A4 merely to avoid making a reasoned choice.

Registered action menu:
{menu}

Return only the structured proposal. Keep the rationale to 40 words or fewer.""".format(menu=menu_text())


@dataclass
class ProposalBundle:
    base_system: str
    schema: dict
    schema_name: str
    schema_description: str
    settings: dict
    bundle_hash: str = ""

    def system(self) -> str:
        return self.base_system

    def user_for(self, scenario, rejection_reason: str | None = None) -> str:
        flags = ", ".join(k for k, v in scenario.detector_flags.items() if v) or "none"
        probs = sorted(scenario.rf_probabilities.items(), key=lambda kv: -kv[1])
        prob_text = ", ".join(f"{k}={v:.3f}" for k, v in probs)
        retry = ""
        if rejection_reason is not None:
            retry = ("\n\nThe safety gate REJECTED your first proposal. Make exactly "
                     "one new proposal using this simulator feedback:\n" +
                     rejection_reason + "\nDo not repeat an action that the gate "
                     "has shown unsafe unless no alternative is defensible.")
        return (
            f"Decision time: {scenario.decision_time:.1f} min\n"
            f"Active frozen detector flags: {flags}\n"
            f"RF probabilities: {prob_text}\n"
            f"RF top-1={scenario.rf_top1}, top-2={scenario.rf_top2}, "
            f"margin={scenario.rf_margin:.3f}\n\n"
            f"Observed 5-minute window:\n{scenario.rendered_window}"
            f"{retry}\n\nSelect one registered action."
        )


def _payload(b: ProposalBundle) -> dict:
    return {"base_system": b.base_system, "schema": b.schema,
            "schema_name": b.schema_name, "settings": b.settings}


def build_bundle() -> ProposalBundle:
    b = ProposalBundle(BASE_SYSTEM, PROPOSAL_SCHEMA, SCHEMA_NAME,
                       SCHEMA_DESCRIPTION, SETTINGS)
    b.bundle_hash = hashlib.sha256(
        json.dumps(_payload(b), sort_keys=True).encode()).hexdigest()
    return b


def save_bundle(b: ProposalBundle, path: str | Path) -> None:
    d = {**_payload(b), "schema_description": b.schema_description,
         "bundle_hash": b.bundle_hash}
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(d, indent=2))


def load_bundle(path: str | Path) -> ProposalBundle:
    d = json.loads(Path(path).read_text())
    b = ProposalBundle(d["base_system"], d["schema"], d["schema_name"],
                       d["schema_description"], d["settings"], d["bundle_hash"])
    actual = hashlib.sha256(json.dumps(_payload(b), sort_keys=True).encode()).hexdigest()
    if actual != b.bundle_hash:
        raise ValueError("frozen Week-6 proposal bundle hash mismatch")
    return b
