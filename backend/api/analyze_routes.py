"""REST endpoint for UC-1 (draw an area, get an AI risk summary)."""
from __future__ import annotations

import logging
import os
from functools import lru_cache

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator

from domain import BBox
from services.analysis_service import AnalysisService
from services.repository import PostgisHazardRepository, RepositoryUnavailable
from services.summarizers import GeminiSummarizer

log = logging.getLogger("minar.api")
router = APIRouter()

MAX_AREA_KM2 = 2500


class BBoxIn(BaseModel):
    west: float = Field(ge=-180, le=180)
    south: float = Field(ge=-90, le=90)
    east: float = Field(ge=-180, le=180)
    north: float = Field(ge=-90, le=90)

    @model_validator(mode="after")
    def check_shape(self):
        if self.west >= self.east or self.south >= self.north:
            raise ValueError("west must be < east and south must be < north")
        area = BBox(self.west, self.south, self.east, self.north).area_km2()
        if area > MAX_AREA_KM2:
            raise ValueError(f"area is {area:.0f} km², the limit is {MAX_AREA_KM2} km²; draw a smaller area")
        if area < 0.01:
            raise ValueError("area is too small")
        return self


class AnalyzeRequest(BaseModel):
    bbox: BBoxIn


@lru_cache
def get_service() -> AnalysisService:
    primary = None
    if os.environ.get("GEMINI_API_KEY"):
        try:
            primary = GeminiSummarizer()
        except Exception as exc:
            log.error("Gemini not available, using rule-based summaries only: %s", exc)
    return AnalysisService(repo=PostgisHazardRepository(), primary=primary)


@router.post("/analyze")
def analyze(request: AnalyzeRequest):
    b = request.bbox
    try:
        result = get_service().analyze_area(BBox(b.west, b.south, b.east, b.north))
    except RepositoryUnavailable as exc:
        log.error("analyze failed: %s", exc)
        raise HTTPException(status_code=503, detail="Hazard database is unavailable. Try again in a minute.")

    s = result.summary
    return {
        "analysis_id": result.analysis_id,
        "status": result.status,
        "source": s.source,
        "model": result.model_name,
        "risk_level": s.risk_level.value,
        "baseline_risk_level": result.baseline_risk_level.value,
        "summary": s.summary,
        "priority_zone_ids": s.priority_zone_ids,
        "latency_ms": result.latency_ms,
        "validation_errors": result.validation_errors,
        "area_km2": round(result.facts.bbox.area_km2(), 1),
        "zones_found": result.facts.zone_count_total,
        "zones": [
            {
                "id": z.zone_id, "name": z.name, "district": z.district, "risk_level": z.risk_level.value,
                "risk_score": z.risk_score, "status": z.status, "overlap_km2": z.overlap_km2, "geometry": z.geometry,
            }
            for z in result.facts.zones
        ],
        "districts": [d.name for d in result.facts.districts],
    }
