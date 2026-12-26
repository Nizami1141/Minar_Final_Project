"""Monitoring REST API: current metrics, alert history, rules, and samples from other services."""
from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from services.metrics import metrics
from services.repository import RepositoryUnavailable

log = logging.getLogger("minar.api.monitoring")
router = APIRouter()

# Only these metrics may be reported from outside (the Next.js satellite route reports Sentinel timings).
ACCEPTED_SAMPLES = {"sentinel_response_ms"}


class SampleIn(BaseModel):
    metric: str
    value: float = Field(ge=0, le=600_000)


def _monitor(request: Request):
    monitor = getattr(request.app.state, "monitor", None)
    if monitor is None:
        raise HTTPException(status_code=503, detail="Monitoring is turned off (MONITORING_ENABLED=false).")
    return monitor


@router.get("/status")
def status(request: Request):
    monitor = getattr(request.app.state, "monitor", None)
    return {
        "monitoring_enabled": monitor is not None,
        "telegram_enabled": bool(monitor and monitor.engine.notifier.enabled),
        "interval_seconds": monitor.interval if monitor else None,
        "last_run": monitor.last_run.isoformat() if monitor and monitor.last_run else None,
        "last_results": [vars(r) for r in monitor.last_results] if monitor else [],
        "metrics": metrics.snapshot(),
    }


@router.get("/alerts")
def recent_alerts(request: Request, limit: int = Query(20, ge=1, le=200)):
    try:
        return {"alerts": _monitor(request).engine.store.recent_events(limit)}
    except RepositoryUnavailable as exc:
        log.error("alert history unavailable: %s", exc)
        raise HTTPException(status_code=503, detail="Database is unavailable.")


@router.get("/rules")
def rules(request: Request):
    try:
        return {"rules": [vars(r) for r in _monitor(request).engine.store.load_rules()]}
    except RepositoryUnavailable as exc:
        log.error("alert rules unavailable: %s", exc)
        raise HTTPException(status_code=503, detail="Database is unavailable.")


@router.post("/samples", status_code=202)
def report_sample(sample: SampleIn):
    if sample.metric not in ACCEPTED_SAMPLES:
        raise HTTPException(status_code=400, detail=f"metric must be one of {sorted(ACCEPTED_SAMPLES)}")
    metrics.record_sample(sample.metric, sample.value)
    return {"accepted": True}


@router.post("/evaluate")
def evaluate_now(request: Request):
    """Run all alert rules now instead of waiting for the next tick (handy in a demo)."""
    return {"results": [vars(r) for r in _monitor(request).run_once()]}
