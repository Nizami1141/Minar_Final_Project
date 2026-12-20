"""UC-1: analyze a drawn area. Orchestrates repository -> LLM -> validator -> fallback -> log."""
from __future__ import annotations

import logging
import time

from domain import AnalysisResult, AreaFacts, BBox, Summary
from services.output_validator import OutputValidator, ValidationFailed
from services.repository import HazardRepository, RepositoryUnavailable
from services.summarizers import PROMPT_VERSION, RiskSummarizer, RuleBasedSummarizer, baseline_risk

log = logging.getLogger("minar.analysis")


class AnalysisService:
    def __init__(self, repo: HazardRepository, primary: RiskSummarizer | None,
                 fallback: RiskSummarizer | None = None, validator: OutputValidator | None = None):
        self.repo = repo
        self.primary = primary
        self.fallback = fallback or RuleBasedSummarizer()
        self.validator = validator or OutputValidator()

    def analyze_area(self, bbox: BBox, save: bool = True) -> AnalysisResult:
        facts: AreaFacts = self.repo.area_facts(bbox)  # RepositoryUnavailable propagates -> HTTP 503
        baseline = baseline_risk(facts)

        errors: list[str] = []
        summary: Summary | None = None
        model_name = self.fallback.name
        started = time.perf_counter()

        if self.primary is None:
            errors.append("primary model not configured")
        else:
            model_name = self.primary.name
            try:
                raw = self.primary.summarize(facts)
                summary = raw if isinstance(raw, Summary) else self.validator.validate(raw, facts, baseline)
            except ValidationFailed as exc:
                errors.extend(exc.errors)
                log.warning("AI output rejected: %s", exc.errors)
            except Exception as exc:  # timeout, quota, network, bad key
                errors.append(f"model call failed: {exc.__class__.__name__}: {str(exc)[:160]}")
                log.warning("AI call failed: %s", exc)

        latency_ms = int((time.perf_counter() - started) * 1000)
        status = "ok"
        if summary is None:
            status = "fallback"
            summary = self.fallback.summarize(facts)

        analysis_id = None
        if save:
            district = facts.districts[0].name if facts.districts else None
            try:
                analysis_id = self.repo.save_analysis(
                    bbox=bbox, district=district, model_name=model_name, prompt_version=PROMPT_VERSION,
                    status=status, risk_level=summary.risk_level.value, summary=summary.summary,
                    validation_errors=errors, latency_ms=latency_ms,
                )
            except RepositoryUnavailable as exc:  # the user still gets the answer
                log.error("could not save analysis: %s", exc)

        return AnalysisResult(
            analysis_id=analysis_id, status=status, model_name=model_name, summary=summary,
            baseline_risk_level=baseline, latency_ms=latency_ms, validation_errors=errors, facts=facts,
        )
