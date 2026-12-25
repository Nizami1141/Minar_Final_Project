"""Plain data objects shared by the API, the services and the repository."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum


class RiskLevel(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"

    @property
    def rank(self) -> int:
        return list(RiskLevel).index(self)

    @staticmethod
    def max(*levels: "RiskLevel") -> "RiskLevel":
        return max(levels, key=lambda lvl: lvl.rank)


@dataclass(frozen=True)
class BBox:
    west: float
    south: float
    east: float
    north: float

    def area_km2(self) -> float:
        mid_lat = math.radians((self.south + self.north) / 2)
        height = (self.north - self.south) * 111.32
        width = (self.east - self.west) * 111.32 * math.cos(mid_lat)
        return abs(height * width)


@dataclass
class ZoneFact:
    zone_id: int
    name: str
    district: str | None
    risk_level: RiskLevel
    risk_score: float
    status: str
    overlap_km2: float
    geometry: dict | None = None  # GeoJSON, only sent to the map, never to the LLM


@dataclass
class DistrictFact:
    name: str
    uxo_density_per_km2: float | None
    soil_type: str | None
    geography: str | None
    cleared_pct: float | None


@dataclass
class AssetFact:
    name: str
    asset_type: str
    importance: int


@dataclass
class AreaFacts:
    bbox: BBox
    zones: list[ZoneFact] = field(default_factory=list)
    districts: list[DistrictFact] = field(default_factory=list)
    assets: list[AssetFact] = field(default_factory=list)
    zone_count_total: int = 0  # zones found before the top-N cut

    @property
    def open_zones(self) -> list[ZoneFact]:
        return [z for z in self.zones if z.status != "cleared"]

    def max_density(self) -> float | None:
        values = [d.uxo_density_per_km2 for d in self.districts if d.uxo_density_per_km2 is not None]
        return max(values) if values else None

    def to_llm_payload(self) -> dict:
        """The only data the LLM is allowed to see and quote."""
        return {
            "area_km2": round(self.bbox.area_km2(), 1),
            "hazard_zones_found": self.zone_count_total,
            "hazard_zones": [
                {
                    "id": z.zone_id,
                    "name": z.name,
                    "district": z.district,
                    "risk_level": z.risk_level.value,
                    "risk_score": z.risk_score,
                    "status": z.status,
                    "overlap_km2": z.overlap_km2,
                }
                for z in self.zones
            ],
            "districts": [
                {
                    "name": d.name,
                    "uxo_density_per_km2": d.uxo_density_per_km2,
                    "soil_type": d.soil_type,
                    "geography": d.geography,
                    "cleared_pct": d.cleared_pct,
                }
                for d in self.districts
            ],
            "strategic_assets_within_3_km": [
                {"name": a.name, "type": a.asset_type, "importance_1_to_5": a.importance} for a in self.assets
            ],
        }


@dataclass
class Summary:
    risk_level: RiskLevel
    summary: str
    priority_zone_ids: list[int]
    source: str  # "gemini" or "rule_based"


@dataclass
class AnalysisResult:
    analysis_id: int | None
    status: str  # "ok" or "fallback"
    model_name: str
    summary: Summary
    baseline_risk_level: RiskLevel
    latency_ms: int
    validation_errors: list[str]
    facts: AreaFacts
