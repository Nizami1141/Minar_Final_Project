"""Data access for hazard zones. Services depend on HazardRepository, not on PostGIS."""
from __future__ import annotations

import json
import os
from abc import ABC, abstractmethod
from urllib.parse import urlparse

import pg8000.dbapi

from domain import AreaFacts, AssetFact, BBox, DistrictFact, RiskLevel, ZoneFact

MAX_ZONES_FOR_LLM = 8


class RepositoryUnavailable(RuntimeError):
    """The database could not be reached or the query failed."""


class HazardRepository(ABC):
    @abstractmethod
    def area_facts(self, bbox: BBox) -> AreaFacts: ...

    @abstractmethod
    def save_analysis(self, *, bbox: BBox, district: str | None, model_name: str, prompt_version: str,
                      status: str, risk_level: str | None, summary: str | None,
                      validation_errors: list[str], latency_ms: int) -> int | None: ...


_ENVELOPE = "ST_MakeEnvelope(%s, %s, %s, %s, 4326)"

_ZONES_SQL = f"""
SELECT z.zone_id, z.name, d.name, z.risk_level, z.risk_score::float, z.status,
       ROUND((ST_Area(ST_Intersection(z.geom, e.box)::geography) / 1e6)::numeric, 3)::float AS overlap_km2,
       ST_AsGeoJSON(ST_SimplifyPreserveTopology(z.geom, 0.0005), 5)
FROM hazard_zones z
LEFT JOIN districts d ON d.district_id = z.district_id,
     (SELECT {_ENVELOPE} AS box) e
WHERE ST_Intersects(z.geom, e.box)
ORDER BY (z.status <> 'cleared') DESC, z.risk_score DESC, overlap_km2 DESC
"""

_DISTRICTS_SQL = f"""
SELECT d.name, p.uxo_density_per_km2::float, p.soil_type, p.geography, v.cleared_pct::float
FROM districts d
LEFT JOIN environmental_profiles p ON p.district_id = d.district_id
LEFT JOIN v_district_progress v ON v.district_id = d.district_id
WHERE ST_Intersects(d.boundary, {_ENVELOPE})
ORDER BY ST_Area(ST_Intersection(d.boundary, {_ENVELOPE})) DESC
"""

_ASSETS_SQL = f"""
SELECT s.name, s.asset_type, s.importance
FROM strategic_assets s
WHERE ST_DWithin(s.geom::geography, {_ENVELOPE}::geography, 3000)
ORDER BY s.importance DESC, s.name
"""

_INSERT_SQL = f"""
INSERT INTO ai_analyses (requested_by, district_id, area, model_name, prompt_version, status,
                         risk_level, summary, validation_errors, latency_ms)
VALUES ((SELECT user_id FROM users WHERE email = %s),
        (SELECT district_id FROM districts WHERE name = %s),
        {_ENVELOPE}, %s, %s, %s, %s, %s, CAST(%s AS jsonb), %s)
RETURNING analysis_id
"""

# Until login exists, analyses are stored under the demo analyst account.
DEMO_ANALYST_EMAIL = "analyst@minar.test"


class PostgisHazardRepository(HazardRepository):
    def __init__(self, database_url: str | None = None):
        url = urlparse(database_url or os.environ.get("DATABASE_URL", "postgresql://postgres@127.0.0.1:5433/postgres"))
        self._params = dict(
            user=url.username or "postgres",
            password=url.password,
            host=url.hostname or "127.0.0.1",
            port=url.port or 5432,
            database=(url.path or "/postgres").lstrip("/") or "postgres",
            timeout=5,
        )

    def _connect(self):
        try:
            return pg8000.dbapi.connect(**self._params)
        except Exception as exc:  # network error, auth error, server down
            raise RepositoryUnavailable(f"database unavailable: {exc.__class__.__name__}") from exc

    def connect(self):
        """Open a new connection (used by the alert store). Raises RepositoryUnavailable."""
        return self._connect()

    def ping(self) -> bool:
        conn = self._connect()
        try:
            cur = conn.cursor()
            cur.execute("SELECT 1")
            return cur.fetchone()[0] == 1
        finally:
            conn.close()

    def area_facts(self, bbox: BBox) -> AreaFacts:
        box = (bbox.west, bbox.south, bbox.east, bbox.north)
        conn = self._connect()
        try:
            cur = conn.cursor()
            cur.execute(_ZONES_SQL, box)
            zone_rows = cur.fetchall()
            cur.execute(_DISTRICTS_SQL, box + box)
            district_rows = cur.fetchall()
            cur.execute(_ASSETS_SQL, box)
            asset_rows = cur.fetchall()
        except RepositoryUnavailable:
            raise
        except Exception as exc:
            raise RepositoryUnavailable(f"query failed: {exc}") from exc
        finally:
            conn.close()

        zones = [
            ZoneFact(zone_id=r[0], name=r[1], district=r[2], risk_level=RiskLevel(r[3]), risk_score=round(r[4], 3),
                     status=r[5], overlap_km2=r[6], geometry=json.loads(r[7]))
            for r in zone_rows
        ]
        return AreaFacts(
            bbox=bbox,
            zones=zones[:MAX_ZONES_FOR_LLM],
            zone_count_total=len(zones),
            districts=[DistrictFact(name=r[0], uxo_density_per_km2=r[1], soil_type=r[2], geography=r[3],
                                    cleared_pct=r[4]) for r in district_rows],
            assets=[AssetFact(name=r[0], asset_type=r[1], importance=r[2]) for r in asset_rows],
        )

    def save_analysis(self, *, bbox, district, model_name, prompt_version, status, risk_level, summary,
                      validation_errors, latency_ms) -> int | None:
        conn = self._connect()
        try:
            cur = conn.cursor()
            cur.execute(_INSERT_SQL, (DEMO_ANALYST_EMAIL, district, bbox.west, bbox.south, bbox.east, bbox.north,
                                      model_name, prompt_version, status, risk_level, summary,
                                      json.dumps(validation_errors), latency_ms))
            new_id = cur.fetchone()[0]
            conn.commit()
            return new_id
        except Exception as exc:
            raise RepositoryUnavailable(f"insert failed: {exc}") from exc
        finally:
            conn.close()
