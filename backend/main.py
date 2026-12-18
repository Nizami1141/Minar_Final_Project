import logging
import os
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

# Secrets live in the project-root .env.local (git-ignored); backend/.env can override for local runs.
# In Docker the variables come from docker-compose and these files do not exist.
ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env.local")
load_dotenv(Path(__file__).resolve().parent / ".env", override=True)

from logging_config import setup_logging  # noqa: E402

log = setup_logging()
http_log = logging.getLogger("minar.http")

from api import analyze_routes, monitoring_routes  # noqa: E402  (needs the env loaded first)
from services.alerting import AlertEngine, MonitoringLoop, PostgisAlertStore  # noqa: E402
from services.metrics import metrics  # noqa: E402
from services.repository import PostgisHazardRepository, RepositoryUnavailable  # noqa: E402
from services.telegram_notifier import TelegramNotifier  # noqa: E402


@asynccontextmanager
async def lifespan(app: FastAPI):
    monitor = None
    if os.environ.get("MONITORING_ENABLED", "true").lower() != "false":
        engine = AlertEngine(store=PostgisAlertStore(), metrics=metrics, notifier=TelegramNotifier())
        monitor = MonitoringLoop(engine, interval=float(os.environ.get("MONITOR_INTERVAL_SECONDS", "60")))
        monitor.start()
    app.state.monitor = monitor
    yield
    if monitor:
        monitor.stop()


app = FastAPI(
    title="MinaR Backend",
    description="REST API for hazard analysis, AI risk summaries and monitoring.",
    version="1.2.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(","),
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    """One log line per request with status and latency; the numbers feed the alert rules."""
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:8]
    started = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        response.headers["X-Request-ID"] = request_id
        return response
    except Exception:
        http_log.exception("[%s] %s %s crashed", request_id, request.method, request.url.path)
        raise
    finally:
        latency_ms = (time.perf_counter() - started) * 1000
        metrics.record_request(request.method, request.url.path, status, latency_ms)
        level = logging.ERROR if status >= 500 else logging.WARNING if status >= 400 else logging.INFO
        if request.url.path not in ("/", "/health") or status >= 400:  # keep health-check noise out
            http_log.log(level, "[%s] %s %s -> %s in %.0f ms", request_id, request.method, request.url.path,
                         status, latency_ms)


app.include_router(analyze_routes.router, prefix="/api", tags=["AI risk analysis"])
app.include_router(monitoring_routes.router, prefix="/api/monitoring", tags=["Monitoring & alerting"])

# Earlier prototype endpoints. They need torch / langchain and still return placeholder data,
# so they are only mounted when those packages are installed.
try:
    from api import ai_routes, vision_routes

    app.include_router(ai_routes.router, prefix="/api/ai", tags=["Prototype: LLM chat"])
    app.include_router(vision_routes.router, prefix="/api/vision", tags=["Prototype: vision"])
except ImportError as exc:
    log.info("prototype routes not mounted (%s)", exc)


@app.get("/")
@app.get("/health")
def health_check():
    started = time.perf_counter()
    try:
        db_ok = PostgisHazardRepository().ping()
    except RepositoryUnavailable as exc:
        log.warning("health check: %s", exc)
        db_ok = False
    return {
        "status": "operational" if db_ok else "degraded",
        "database": "up" if db_ok else "down",
        "database_ping_ms": round((time.perf_counter() - started) * 1000) if db_ok else None,
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
