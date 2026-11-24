"""Render AI coach strengths from the speech criterion measurements."""
from __future__ import annotations

import math

from promptpres_shared.settings import feedback_config

SPEECH_CODES = ("S1", "S2", "S3")


def ground_speech_strengths(items: list[dict], values_by_code: dict) -> list[dict]:
    if not any(item["kind"] == "strength" and item["code"] in SPEECH_CODES for item in items):
        return items

    templates = feedback_config().get("speech_coach_strengths") or {}
    grounded = []
    for item in items:
        template = templates.get(item["code"]) if item["kind"] == "strength" else None
        if template:
            values = values_by_code.get(item["code"], {})
            measured = {key: values.get(key) for key in template["values"]}
            text = template["fallback"]
            if all(value is not None and math.isfinite(value) for value in measured.values()):
                text = template["text"].format(**measured)
            item = item | {"text": text, "cite_s": []}
        grounded.append(item)
    return grounded
