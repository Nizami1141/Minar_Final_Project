-- Demo queries for the presentation. Run after schema.sql and seed.sql.

-- 1. FR-05: top 10 zones to survey first (risk + nearby roads/corridors)
SELECT priority_rank, zone_name, district, risk_level, risk_score,
       nearest_asset, priority_score
FROM v_priority_ranking
ORDER BY priority_rank
LIMIT 10;

-- 2. FR-07: cleared vs remaining area per district
SELECT name, contaminated_area_km2, cleared_km2, remaining_km2, cleared_pct
FROM v_district_progress
ORDER BY cleared_pct DESC;

-- 3. FR-02: which hazard zones intersect an area the user drew (bbox west, south, east, north)
SELECT z.zone_id, z.name, z.risk_level,
       ROUND((ST_Area(ST_Intersection(z.geom, a.box)::geography) / 1e6)::numeric, 3) AS overlap_km2
FROM hazard_zones z,
     (SELECT ST_MakeEnvelope(47.00, 39.55, 47.20, 39.70, 4326) AS box) a
WHERE ST_Intersects(z.geom, a.box)
ORDER BY overlap_km2 DESC;

-- 4. AI quality: share of analyses that needed the fallback, and average latency
SELECT COUNT(*)                                                     AS analyses,
       ROUND(100.0 * COUNT(*) FILTER (WHERE status <> 'ok') / COUNT(*), 1) AS fallback_or_rejected_pct,
       ROUND(AVG(latency_ms))                                       AS avg_latency_ms
FROM ai_analyses;

-- 5. Monitoring: every alert that fired, with metric, value and threshold
SELECT e.fired_at, r.category, r.severity, r.metric_name, e.metric_value,
       r.comparison || ' ' || r.threshold || ' ' || r.unit AS threshold,
       e.telegram_delivered, e.resolved_at
FROM alert_events e JOIN alert_rules r USING (rule_id)
ORDER BY e.fired_at;
