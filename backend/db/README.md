# MinaR beta database (PostgreSQL + PostGIS)

| File | What it is |
| --- | --- |
| `schema.sql` | 11 tables, keys, CHECK constraints, spatial indexes, 2 views |
| `seed.sql` | Demo data (generated, do not edit by hand) |
| `build_seed.mjs` | Regenerates `seed.sql` from `src/lib/mock-data.js` |
| `queries.sql` | 5 demo queries for the presentation (ranking, progress, draw-to-analyze, AI quality, alerts) |
| `docker-compose.yml` | PostgreSQL 16 + PostGIS 3.4 that loads the schema and seed on first start |

The figures are demo values taken from the app's mock data. They are not official statistics.

## Start the database

With Docker:

```powershell
docker compose -f backend/db/docker-compose.yml up -d
```

Without Docker: install PostgreSQL 16 and add PostGIS with Stack Builder, then:

```powershell
createdb -U postgres minar
psql -U postgres -d minar -f backend/db/schema.sql
psql -U postgres -d minar -f backend/db/seed.sql
psql -U postgres -d minar -f backend/db/queries.sql
```

## Demo accounts

All four accounts (`admin@minar.test`, `analyst@minar.test`, `operator@minar.test`, `viewer@minar.test`)
use the test password `MinaR-demo-2026`. It is stored only as a bcrypt hash. Use it only on a local database.

## Tables

- `users` (roles: admin, analyst, operator, viewer)
- `districts` (boundary polygons)
- `hazard_zones` (risk level, risk score 0–1, status, source)
- `strategic_assets` (roads and corridors, importance 1–5)
- `environmental_profiles` (soil, elevation, UXO density)
- `clearance_records` and `casualty_reports`
- `ai_analyses` (each draw-to-analyze request: status ok / fallback / rejected, latency, validation errors) and `ai_detections` (risk flags with review status)
- `alert_rules` (metric, category system / business / ai, threshold, reason, response steps) and `alert_events` (alerts fired and their Telegram delivery)

## Views

- `v_priority_ranking` (FR-05): `0.6 × risk_score + 0.4 × importance of the strongest road within 3 km ÷ 5`
- `v_district_progress` (FR-07): cleared and remaining km² per district

## Regenerate the seed

```powershell
node backend/db/build_seed.mjs
```
