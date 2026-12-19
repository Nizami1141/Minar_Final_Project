"""Risk summarizers. GeminiSummarizer is the primary one, RuleBasedSummarizer the safe fallback."""
from __future__ import annotations

import json
import os
from abc import ABC, abstractmethod

from domain import AreaFacts, RiskLevel, Summary

PROMPT_VERSION = "v2"

SYSTEM_PROMPT = """You help humanitarian demining teams decide where to survey first.
You receive JSON facts about one map area, taken from the MinaR database.
Write a short, plain-language risk summary for a non-expert reader.

Rules:
- Use ONLY the facts provided. Do not mention any data source, sensor or method that is not in the facts.
- Every number you write must appear in the facts.
- Do not promise that any area is safe.
- risk_level must be one of LOW, MEDIUM, HIGH, CRITICAL and should reflect the highest-risk open zones and the district UXO density.
- priority_zone_ids: up to 3 ids of open (not cleared) hazard zones to survey first, most urgent first; empty list if there are none.
- summary: 2 or 3 sentences, 15 to 80 words, saying what the risk is, why, and where to start.

Reply with JSON only: {"risk_level": "...", "summary": "...", "priority_zone_ids": [...]}"""


def _level_from_score(score: float) -> RiskLevel:
    if score >= 0.9:
        return RiskLevel.CRITICAL
    if score >= 0.7:
        return RiskLevel.HIGH
    if score >= 0.4:
        return RiskLevel.MEDIUM
    return RiskLevel.LOW


def _level_from_density(density: float) -> RiskLevel:
    if density >= 100:
        return RiskLevel.CRITICAL
    if density >= 60:
        return RiskLevel.HIGH
    if density >= 20:
        return RiskLevel.MEDIUM
    return RiskLevel.LOW


def baseline_risk(facts: AreaFacts) -> RiskLevel:
    """Deterministic risk level from the stored data; also used to sanity-check the LLM."""
    levels = [RiskLevel.LOW]
    if facts.open_zones:
        levels.append(_level_from_score(max(z.risk_score for z in facts.open_zones)))
    density = facts.max_density()
    if density is not None:
        levels.append(_level_from_density(density))
    return RiskLevel.max(*levels)


class RiskSummarizer(ABC):
    name: str

    @abstractmethod
    def summarize(self, facts: AreaFacts) -> str | Summary:
        """Return raw text (to be validated) or an already trusted Summary."""


class RuleBasedSummarizer(RiskSummarizer):
    name = "rule-based-v1"

    def summarize(self, facts: AreaFacts) -> Summary:
        level = baseline_risk(facts)
        open_zones = facts.open_zones
        parts = [f"{level.value.capitalize()} risk based on stored survey data (AI summary not used)."]
        if open_zones:
            top = open_zones[0]
            parts.append(
                f"{facts.zone_count_total} recorded hazard zone(s) overlap this area; the highest is "
                f"{top.name} ({top.risk_level.value}, score {top.risk_score})."
            )
        else:
            parts.append("No open hazard zones are recorded inside this area.")
        density = facts.max_density()
        if density is not None:
            parts.append(f"District UXO density is up to {density:g} per km².")
        if facts.assets:
            parts.append(f"Nearby strategic asset: {facts.assets[0].name}.")
        if open_zones:
            parts.append(f"Survey {open_zones[0].name} first.")
        return Summary(
            risk_level=level,
            summary=" ".join(parts),
            priority_zone_ids=[z.zone_id for z in open_zones[:3]],
            source="rule_based",
        )


class GeminiSummarizer(RiskSummarizer):
    def __init__(self, api_key: str | None = None, model: str | None = None, timeout_s: int = 30):
        from google import genai
        from google.genai import types

        self.model = model or os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
        self.name = self.model
        self._types = types
        key = api_key or os.environ.get("GEMINI_API_KEY")
        if not key:
            raise RuntimeError("GEMINI_API_KEY is not set")
        self._client = genai.Client(
            api_key=key,
            http_options=types.HttpOptions(
                timeout=timeout_s * 1000,
                retry_options=types.HttpRetryOptions(attempts=1),  # the fallback is our retry
            ),
        )

    def summarize(self, facts: AreaFacts) -> str:
        types = self._types
        response = self._client.models.generate_content(
            model=self.model,
            contents=json.dumps(facts.to_llm_payload(), ensure_ascii=False),
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                response_mime_type="application/json",
                temperature=0.2,
                max_output_tokens=1024,
                thinking_config=types.ThinkingConfig(thinking_budget=0),
            ),
        )
        return response.text or ""
