-- =====================================================================
-- MinaR beta database — PostgreSQL 16+ with PostGIS 3
-- All geometries use SRID 4326 (WGS84, lon/lat order).
-- Run order: schema.sql -> seed.sql -> (optional) queries.sql
-- =====================================================================

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS pgcrypto;   -- password hashing (crypt / gen_salt)

DROP VIEW  IF EXISTS v_priority_ranking, v_district_progress CASCADE;
DROP TABLE IF EXISTS alert_events, alert_rules, ai_detections, ai_analyses,
                     clearance_records, casualty_reports, environmental_profiles,
                     strategic_assets, hazard_zones, districts, users CASCADE;

-- ---------------------------------------------------------------------
-- Users and roles (login + role checks are done on the server)
-- ---------------------------------------------------------------------
CREATE TABLE users (
    user_id        SERIAL PRIMARY KEY,
    full_name      VARCHAR(120) NOT NULL,
    email          VARCHAR(160) NOT NULL UNIQUE
                   CHECK (email ~* '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
    password_hash  TEXT         NOT NULL,
    role           VARCHAR(20)  NOT NULL
                   CHECK (role IN ('admin', 'analyst', 'operator', 'viewer')),
    is_active      BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at     TIMESTAMPTZ  NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------
-- Administrative districts (sectors) with their boundary polygons
-- ---------------------------------------------------------------------
CREATE TABLE districts (
    district_id            SERIAL PRIMARY KEY,
    name                   VARCHAR(80)  NOT NULL UNIQUE,
    iso_code               VARCHAR(10)  UNIQUE,
    contaminated_area_km2  NUMERIC(9,2) NOT NULL CHECK (contaminated_area_km2 >= 0),
    total_villages         INTEGER      NOT NULL DEFAULT 0 CHECK (total_villages >= 0),
    boundary               GEOMETRY(MultiPolygon, 4326) NOT NULL
);
CREATE INDEX idx_districts_boundary ON districts USING GIST (boundary);

-- ---------------------------------------------------------------------
-- Hazard zones (suspected / confirmed contaminated polygons)
-- ---------------------------------------------------------------------
CREATE TABLE hazard_zones (
    zone_id      SERIAL PRIMARY KEY,
    district_id  INTEGER REFERENCES districts(district_id) ON DELETE SET NULL,
    name         VARCHAR(120) NOT NULL,
    risk_level   VARCHAR(10)  NOT NULL
                 CHECK (risk_level IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')),
    risk_score   NUMERIC(4,3) NOT NULL CHECK (risk_score BETWEEN 0 AND 1),
    status       VARCHAR(20)  NOT NULL DEFAULT 'suspected'
                 CHECK (status IN ('suspected', 'confirmed', 'in_clearance', 'cleared')),
    source       VARCHAR(10)  NOT NULL DEFAULT 'survey'
                 CHECK (source IN ('survey', 'ai', 'report')),
    geom         GEOMETRY(Polygon, 4326) NOT NULL,
    created_at   TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT chk_zone_geom_valid CHECK (ST_IsValid(geom))
);
CREATE INDEX idx_hazard_zones_geom ON hazard_zones USING GIST (geom);
CREATE INDEX idx_hazard_zones_district ON hazard_zones (district_id);

-- ---------------------------------------------------------------------
-- Strategic assets: roads, corridors, airports (used for prioritization)
-- ---------------------------------------------------------------------
CREATE TABLE strategic_assets (
    asset_id    SERIAL PRIMARY KEY,
    name        VARCHAR(120) NOT NULL UNIQUE,
    asset_type  VARCHAR(20)  NOT NULL
                CHECK (asset_type IN ('highway', 'transit', 'rail', 'airport', 'utility')),
    importance  SMALLINT     NOT NULL CHECK (importance BETWEEN 1 AND 5),
    geom        GEOMETRY(LineString, 4326) NOT NULL
);
CREATE INDEX idx_strategic_assets_geom ON strategic_assets USING GIST (geom);

-- ---------------------------------------------------------------------
-- Environmental profile per district (terrain, soil, UXO density)
-- ---------------------------------------------------------------------
CREATE TABLE environmental_profiles (
    district_id          INTEGER PRIMARY KEY REFERENCES districts(district_id) ON DELETE CASCADE,
    soil_type            VARCHAR(60)  NOT NULL,
    soil_moisture_pct    NUMERIC(5,2) CHECK (soil_moisture_pct BETWEEN 0 AND 100),
    geography            VARCHAR(80)  NOT NULL,
    elevation_min_m      INTEGER      NOT NULL,
    elevation_max_m      INTEGER      NOT NULL,
    uxo_density_per_km2  NUMERIC(7,2) NOT NULL CHECK (uxo_density_per_km2 >= 0),
    updated_at           TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT chk_elevation_range CHECK (elevation_min_m <= elevation_max_m)
);

-- ---------------------------------------------------------------------
-- Clearance progress recorded by field operators
-- ---------------------------------------------------------------------
CREATE TABLE clearance_records (
    record_id            SERIAL PRIMARY KEY,
    district_id          INTEGER      NOT NULL REFERENCES districts(district_id) ON DELETE CASCADE,
    zone_id              INTEGER      REFERENCES hazard_zones(zone_id) ON DELETE SET NULL,
    recorded_by          INTEGER      NOT NULL REFERENCES users(user_id),
    record_date          DATE         NOT NULL DEFAULT CURRENT_DATE
                         CHECK (record_date <= CURRENT_DATE),
    cleared_area_km2     NUMERIC(9,2) NOT NULL CHECK (cleared_area_km2 > 0),
    devices_neutralized  INTEGER      NOT NULL DEFAULT 0 CHECK (devices_neutralized >= 0),
    notes                TEXT
);
CREATE INDEX idx_clearance_records_district ON clearance_records (district_id, record_date);

CREATE TABLE casualty_reports (
    report_id    SERIAL PRIMARY KEY,
    district_id  INTEGER NOT NULL REFERENCES districts(district_id) ON DELETE CASCADE,
    period_start DATE    NOT NULL,
    period_end   DATE    NOT NULL,
    injured      INTEGER NOT NULL DEFAULT 0 CHECK (injured >= 0),
    killed       INTEGER NOT NULL DEFAULT 0 CHECK (killed >= 0),
    CONSTRAINT chk_casualty_period CHECK (period_start <= period_end)
);

-- ---------------------------------------------------------------------
-- AI: one row per "draw-to-analyze" request, plus the risk flags it produced
-- ---------------------------------------------------------------------
CREATE TABLE ai_analyses (
    analysis_id        SERIAL PRIMARY KEY,
    requested_by       INTEGER      NOT NULL REFERENCES users(user_id),
    district_id        INTEGER      REFERENCES districts(district_id) ON DELETE SET NULL,
    area               GEOMETRY(Polygon, 4326) NOT NULL,
    model_name         VARCHAR(60)  NOT NULL,
    prompt_version     VARCHAR(20)  NOT NULL,
    status             VARCHAR(12)  NOT NULL
                       CHECK (status IN ('ok', 'fallback', 'rejected', 'error')),
    risk_level         VARCHAR(10)  CHECK (risk_level IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')),
    summary            TEXT,
    validation_errors  JSONB        NOT NULL DEFAULT '[]'::jsonb,
    latency_ms         INTEGER      NOT NULL CHECK (latency_ms >= 0),
    created_at         TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT chk_ok_has_summary CHECK (status <> 'ok' OR summary IS NOT NULL)
);
CREATE INDEX idx_ai_analyses_created ON ai_analyses (created_at);
CREATE INDEX idx_ai_analyses_area ON ai_analyses USING GIST (area);

CREATE TABLE ai_detections (
    detection_id   SERIAL PRIMARY KEY,
    analysis_id    INTEGER      NOT NULL REFERENCES ai_analyses(analysis_id) ON DELETE CASCADE,
    hazard_type    VARCHAR(30)  NOT NULL
                   CHECK (hazard_type IN ('minefield', 'crater_cluster', 'trench_network',
                                          'anti_tank_ditch', 'disturbed_earth')),
    confidence     NUMERIC(4,3) NOT NULL CHECK (confidence BETWEEN 0 AND 1),
    location       GEOMETRY(Point, 4326) NOT NULL,
    review_status  VARCHAR(20)  NOT NULL DEFAULT 'pending'
                   CHECK (review_status IN ('pending', 'verified', 'false_positive')),
    reviewer_note  TEXT
);
CREATE INDEX idx_ai_detections_location ON ai_detections USING GIST (location);

-- ---------------------------------------------------------------------
-- Monitoring & alerting (Telegram)
-- ---------------------------------------------------------------------
CREATE TABLE alert_rules (
    rule_id         SERIAL PRIMARY KEY,
    metric_name     VARCHAR(60)  NOT NULL UNIQUE,
    category        VARCHAR(10)  NOT NULL CHECK (category IN ('system', 'business', 'ai')),
    comparison      VARCHAR(2)   NOT NULL CHECK (comparison IN ('>', '>=', '<', '<=')),
    threshold       NUMERIC      NOT NULL,
    unit            VARCHAR(12)  NOT NULL,
    window_seconds  INTEGER      NOT NULL CHECK (window_seconds > 0),
    severity        VARCHAR(10)  NOT NULL CHECK (severity IN ('WARNING', 'ALERT', 'CRITICAL')),
    reason          TEXT         NOT NULL,
    response_steps  TEXT         NOT NULL,
    is_enabled      BOOLEAN      NOT NULL DEFAULT TRUE
);

CREATE TABLE alert_events (
    event_id              SERIAL PRIMARY KEY,
    rule_id               INTEGER     NOT NULL REFERENCES alert_rules(rule_id) ON DELETE CASCADE,
    metric_value          NUMERIC     NOT NULL,
    message               TEXT        NOT NULL,
    fired_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    telegram_delivered    BOOLEAN     NOT NULL DEFAULT FALSE,
    telegram_message_id   BIGINT,
    resolved_at           TIMESTAMPTZ,
    CONSTRAINT chk_resolved_after_fired CHECK (resolved_at IS NULL OR resolved_at >= fired_at)
);
CREATE INDEX idx_alert_events_rule_time ON alert_events (rule_id, fired_at DESC);

-- ---------------------------------------------------------------------
-- Views used by the dashboard
-- ---------------------------------------------------------------------

-- FR-07: cleared vs remaining area per district
CREATE VIEW v_district_progress AS
SELECT d.district_id,
       d.name,
       d.contaminated_area_km2,
       COALESCE(SUM(c.cleared_area_km2), 0)                              AS cleared_km2,
       d.contaminated_area_km2 - COALESCE(SUM(c.cleared_area_km2), 0)   AS remaining_km2,
       ROUND(100 * COALESCE(SUM(c.cleared_area_km2), 0)
             / NULLIF(d.contaminated_area_km2, 0), 1)                    AS cleared_pct,
       COALESCE(SUM(c.devices_neutralized), 0)                           AS devices_neutralized
FROM districts d
LEFT JOIN clearance_records c ON c.district_id = d.district_id
GROUP BY d.district_id;

-- FR-05: rank open hazard zones by risk and strategic importance.
-- score = 0.6 * risk_score + 0.4 * (importance of the most important asset within 3 km / 5)
CREATE VIEW v_priority_ranking AS
SELECT z.zone_id,
       z.name                                        AS zone_name,
       d.name                                        AS district,
       z.risk_level,
       z.risk_score,
       COALESCE(a.max_importance, 0)                 AS nearby_asset_importance,
       a.nearest_asset,
       ROUND(0.6 * z.risk_score + 0.4 * COALESCE(a.max_importance, 0) / 5.0, 3) AS priority_score,
       RANK() OVER (ORDER BY 0.6 * z.risk_score + 0.4 * COALESCE(a.max_importance, 0) / 5.0 DESC)
                                                     AS priority_rank
FROM hazard_zones z
LEFT JOIN districts d ON d.district_id = z.district_id
LEFT JOIN LATERAL (
    SELECT MAX(s.importance) AS max_importance,
           (ARRAY_AGG(s.name ORDER BY s.importance DESC))[1] AS nearest_asset
    FROM strategic_assets s
    WHERE ST_DWithin(s.geom::geography, z.geom::geography, 3000)
) a ON TRUE
WHERE z.status <> 'cleared';
