"""Frozen structured-output JSON schema (WEEK5_SPEC §2, decision b).

Used as the Anthropic structured-output contract. `class` is constrained to the
six diagnosis classes; confidence and reason are recorded for analysis only.
"""
from ..diagnose.windows import CLASSES

DIAGNOSIS_SCHEMA = {
    "type": "object",
    "properties": {
        "fault_class": {"type": "string", "enum": list(CLASSES)},
        "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0},
        "reason": {"type": "string"},
    },
    "required": ["fault_class", "confidence", "reason"],
    "additionalProperties": False,
}
SCHEMA_NAME = "report_fault_diagnosis"
SCHEMA_DESCRIPTION = ("Report the single most likely fault class for the "
                      "operating window, with a confidence and a brief reason.")
