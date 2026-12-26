# MinaR — Satellite-Based Landmine Risk Prioritization System

Next.js frontend · FastAPI backend · PostgreSQL + PostGIS · Gemini risk summaries.

## Run it with Docker (recommended, one command)

Requirements: [Docker Desktop](https://www.docker.com/products/docker-desktop/) (Windows, macOS or Linux).

```powershell
docker compose up --build
```

The first build takes a few minutes. Then open http://localhost:3000/dashboard, click **Draw area**, drag a rectangle and click **Analyze**.

| Service | What it is | Address |
| --- | --- | --- |
| `web` | Next.js frontend | http://localhost:3000 |
| `backend` | FastAPI (API docs at `/docs`) | http://localhost:8000/docs |
| `db` | PostgreSQL 16 + PostGIS, schema and demo data loaded on first start | `localhost:5432`, user/db `minar` |
| `watchdog` | Health watchdog that sends Telegram alerts | — |

No API keys are needed: AI summaries fall back to the rule-based summary and alerts are only written to the logs and the `alert_events` table.
To use real keys, copy `.env.example` to `.env` and fill it in before `docker compose up --build`.

Stop with `docker compose down` (add `-v` to also delete the database, which reloads the demo data next time).
Logs: `docker compose logs -f backend watchdog`.

## Run it locally (Windows, from scratch)

Requirements: Node.js 20+, Python 3.12+.

1. Install the frontend packages:

   ```powershell
   npm install
   ```

2. Create the Python environment for the backend:

   ```powershell
   python -m venv backend\.venv
   backend\.venv\Scripts\python -m pip install -r backend\requirements.txt
   ```

3. Create `.env.local` in the project root (it is git-ignored, never commit it):

   ```
   GEMINI_API_KEY=<key from https://aistudio.google.com/apikey>
   GEMINI_MODEL=gemini-2.5-flash
   DATABASE_URL=postgresql://postgres@127.0.0.1:5433/postgres
   BACKEND_URL=http://127.0.0.1:8000
   COPERNICUS_CLIENT_ID=...
   COPERNICUS_CLIENT_SECRET=...
   NEXT_PUBLIC_TOMTOM_API_KEY=...
   ```

   Without `GEMINI_API_KEY` the app still works and shows the rule-based summary.

4. Start the three parts, each in its own terminal:

   ```powershell
   npm run db
   ```

   ```powershell
   backend\.venv\Scripts\python -m uvicorn main:app --app-dir backend --port 8000
   ```

   ```powershell
   npm run dev
   ```

   `npm run db` starts a local PostgreSQL + PostGIS (PGlite) on port 5433 and loads `backend/db/schema.sql` and `seed.sql` on the first run.
   With Docker you can use `backend/db/docker-compose.yml` instead (then set `DATABASE_URL` to port 5432).

5. Open http://localhost:3000/dashboard, click **Draw area**, drag a rectangle on the map, then click **Analyze**.

Health check: http://127.0.0.1:8000/health

## Tests and AI evaluation

```powershell
backend\.venv\Scripts\python -m pytest backend -q
```

```powershell
backend\.venv\Scripts\python backend\eval\run_eval.py
```

The evaluation runs the AI summary on 24 fixed areas (`backend/eval/test_areas.json`) and writes `backend/eval/results.md`.

## Monitoring and Telegram alerts (FR-08)

- Every request is logged with method, path, status, latency and a request id (console and `backend/logs/minar.log`).
- `services/alerting.py` checks the rules in the `alert_rules` table every minute, stores fired alerts in `alert_events` and sends them to Telegram. An alert is sent once and a `[RESOLVED]` message follows when the metric is back to normal.
- `backend/watchdog.py` runs as a separate process and alerts when `/health` fails 3 times in a row or the database is down for 60 s.
- API: `GET /api/monitoring/status`, `GET /api/monitoring/alerts`, `GET /api/monitoring/rules`, `POST /api/monitoring/evaluate`, `POST /api/monitoring/samples`.

Set up Telegram alerts:

1. In Telegram, open @BotFather, send `/newbot` and copy the token into `.env.local`: `TELEGRAM_BOT_TOKEN=...`
2. Create a channel (or group) for the team, add the bot as an **administrator** and post any message there.
3. Find the chat id, save it and send a test alert:

```powershell
backend\.venv\Scripts\python backend\telegram_setup.py
```

```powershell
backend\.venv\Scripts\python backend\telegram_setup.py --save <chat id from the list> --test
```

For Docker, put the same two values in `.env` (`--env-file .env` with `--save`) and restart with `docker compose up -d`.
Alerts arrive as `🟡 MinaR · [WARNING] ...`, `🟠 [ALERT]`, `🔴 [CRITICAL]`, and `✅ [RESOLVED]` when the problem is gone.

## Where things are

- `backend/db/` — schema, demo data, queries ([README](backend/db/README.md))
- `backend/services/` — `AnalysisService`, `GeminiSummarizer`, `RuleBasedSummarizer`, `OutputValidator`, `PostgisHazardRepository`
- `backend/api/analyze_routes.py` — `POST /api/analyze`
- `src/app/api/analyze/route.js` — server-side proxy used by the map (keeps keys off the browser)
- `src/components/AreaAnalysisPanel.jsx` — the analysis panel on the map
- `backend/services/alerting.py`, `metrics.py`, `telegram_notifier.py`, `backend/watchdog.py` — monitoring and alerts
- `Dockerfile`, `backend/Dockerfile`, `docker-compose.yml` — containers
- `docs/` — AI-use disclosure, slide notes, diagram prompts, team plan ([TEAM_PLAN.md](docs/TEAM_PLAN.md))
