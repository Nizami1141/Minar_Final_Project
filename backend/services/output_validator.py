"""Checks the LLM reply against format and content rules before anyone sees it."""
from __future__ import annotations

import json
import re

from domain import AreaFacts, RiskLevel, Summary

MIN_WORDS = 15
MAX_WORDS = 80
MAX_PRIORITY_ZONES = 3
REQUIRED_KEYS = {"risk_level", "summary", "priority_zone_ids"}

# Claims about data sources MinaR does not have, or promises nobody can make.
FORBIDDEN_TERMS = [
    r"\bSAR\b", r"interferometr", r"lidar", r"ground[- ]penetrating", r"\bGPR\b", r"thermal imag",
    r"100\s*%\s*safe", r"guarantee", r"completely safe", r"no risk at all",
]
_NUMBER = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)?")


class ValidationFailed(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


def _allowed_numbers(facts: AreaFacts) -> set[float]:
    """Every number the model may quote: anything in the facts it was given, plus small counts."""
    found: set[float] = set(float(n) for n in range(0, 11))
    text = json.dumps(facts.to_llm_payload())
    for match in _NUMBER.findall(text):
        value = float(match.replace(",", "."))
        found.update({value, round(value), round(value, 1)})
        if 0 < value <= 1:  # risk_score 0.95 may be written as 95 %
            found.add(round(value * 100))
    found.add(3.0)  # the 3 km search radius named in the facts key
    return found


class OutputValidator:
    def validate(self, raw: str, facts: AreaFacts, baseline: RiskLevel) -> Summary:
        errors: list[str] = []

        text = raw.strip()
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
        try:
            data = json.loads(text)
        except (json.JSONDecodeError, TypeError):
            raise ValidationFailed(["reply is not valid JSON"])
        if not isinstance(data, dict):
            raise ValidationFailed(["reply is not a JSON object"])

        missing = REQUIRED_KEYS - data.keys()
        extra = data.keys() - REQUIRED_KEYS
        if missing:
            errors.append(f"missing keys: {sorted(missing)}")
        if extra:
            errors.append(f"unexpected keys: {sorted(extra)}")

        level = None
        try:
            level = RiskLevel(str(data.get("risk_level", "")).upper())
        except ValueError:
            errors.append(f"risk_level not one of {[lvl.value for lvl in RiskLevel]}")

        summary = data.get("summary")
        if not isinstance(summary, str) or not summary.strip():
            errors.append("summary is empty")
            summary = ""
        else:
            words = len(summary.split())
            if words < MIN_WORDS:
                errors.append(f"summary has {words} words (minimum {MIN_WORDS})")
            if words > MAX_WORDS:
                errors.append(f"summary has {words} words (maximum {MAX_WORDS})")
            for pattern in FORBIDDEN_TERMS:
                if re.search(pattern, summary, re.IGNORECASE):
                    errors.append(f"summary makes an unsupported claim ({pattern.strip(chr(92) + 'b')})")
            allowed = _allowed_numbers(facts)
            for match in _NUMBER.findall(summary):
                value = float(match.replace(",", "."))
                if value not in allowed and round(value) not in allowed:
                    errors.append(f"summary quotes a number not in the data: {match}")

        ids = data.get("priority_zone_ids", [])
        known_ids = {z.zone_id for z in facts.open_zones}
        if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids):
            errors.append("priority_zone_ids must be a list of integers")
            ids = []
        else:
            if len(ids) > MAX_PRIORITY_ZONES:
                errors.append(f"more than {MAX_PRIORITY_ZONES} priority zones")
            unknown = [i for i in ids if i not in known_ids]
            if unknown:
                errors.append(f"priority_zone_ids not among the open zones sent: {unknown}")

        if level is not None and abs(level.rank - baseline.rank) > 1:
            errors.append(f"risk_level {level.value} is more than one step away from the data-based level {baseline.value}")

        if errors:
            raise ValidationFailed(errors)
        return Summary(risk_level=level, summary=summary.strip(), priority_zone_ids=ids, source="gemini")
