"""Alert engine (FR-08): checks the rules in alert_rules, stores fired alerts in alert_events
and sends them to Telegram.

    something happens -> middleware / database records it -> a rule detects it -> Telegram alert

Metrics and where they come from:
    api_p95_latency_ms, http_5xx_count  HTTP middleware (services/metrics.py)
    sentinel_response_ms                samples posted by the satellite route (minimum of the last 3)
    ai_latency_avg_ms, ai_fallback_rate_pct, clearance_records_per_day, new_critical_zones_per_day
                                        SQL over ai_analyses, clearance_records, hazard_zones
    backend_health_failures             not here: a dead backend cannot report itself; see watchdog.py

An alert fires once and stays open until the metric is back under the threshold; then it is resolved
and a [RESOLVED] message is sent. No repeated messages while the problem lasts.
"""
from __future__ import annotations

import logging
import operator
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime

from services.metrics import MetricsStore
from services.repository import PostgisHazardRepository, RepositoryUnavailable
from services.telegram_notifier import TelegramNotifier

log = logging.getLogger("minar.alerts")

COMPARE = {">": operator.gt, ">=": operator.ge, "<": operator.lt, "<=": operator.le}

# Plain-language names for the Telegram message, matching the proposal's alert table.
TITLES = {
    "backend_health_failures": "Backend is not responding",
    "api_p95_latency_ms": "API is slow (p95 latency)",
    "http_5xx_count": "Server errors are growing",
    "sentinel_response_ms": "Satellite imagery feed is slow",
    "clearance_records_per_day": "No clearance records today",
    "new_critical_zones_per_day": "Unusual number of new critical zones",
    "ai_latency_avg_ms": "AI risk analysis is slow",
    "ai_fallback_rate_pct": "AI answers fall back to rule-based summaries",
}


@dataclass(frozen=True)
class AlertRule:
    rule_id: int
    metric_name: str
    category: str
    comparison: str
    threshold: float
    unit: str
    window_seconds: int
    severity: str
    reason: str = ""
    response_steps: str = ""

    def breached(self, value: float) -> bool:
        return COMPARE[self.comparison](value, self.threshold)


# Used when the database is down, so the in-memory rules still protect the API.
DEFAULT_RULES = [
    AlertRule(-1, "api_p95_latency_ms", "system", ">", 2000, "ms", 300, "WARNING"),
    AlertRule(-2, "http_5xx_count", "system", ">", 10, "errors", 180, "ALERT"),
    AlertRule(-3, "sentinel_response_ms", "system", ">", 8000, "ms", 300, "WARNING"),
]


class AlertStore(ABC):
    @abstractmethod
    def load_rules(self) -> list[AlertRule]: ...

    @abstractmethod
    def db_metric(self, metric_name: str, window_seconds: int) -> float | None: ...

    @abstractmethod
    def open_event_id(self, rule_id: int) -> int | None: ...

    @abstractmethod
    def insert_event(self, rule_id: int, value: float, message: str) -> int: ...

    @abstractmethod
    def mark_delivered(self, event_id: int, message_id: int) -> None: ...

    @abstractmethod
    def resolve_event(self, event_id: int) -> None: ...

    @abstractmethod
    def recent_events(self, limit: int) -> list[dict]: ...


# Each query returns (value, sample_count). A metric with too few samples is "unknown", not 0.
_DB_METRICS = {
    "ai_latency_avg_ms": ("""
        SELECT AVG(latency_ms)::float, COUNT(*) FROM ai_analyses
        WHERE created_at >= now() - CAST(%s AS integer) * interval '1 second'""", 1),
    "ai_fallback_rate_pct": ("""
        SELECT (100.0 * COUNT(*) FILTER (WHERE status <> 'ok') / NULLIF(COUNT(*), 0))::float, COUNT(*)
        FROM ai_analyses WHERE created_at >= now() - CAST(%s AS integer) * interval '1 second'""", 3),
    "clearance_records_per_day": ("""
        SELECT COUNT(*)::float, 1 FROM clearance_records
        WHERE record_date >= (now() - CAST(%s AS integer) * interval '1 second')::date""", 1),
    # Survey zones are entered by people who already checked them; AI flags and reports need review.
    "new_critical_zones_per_day": ("""
        SELECT COUNT(*)::float, 1 FROM hazard_zones
        WHERE risk_level = 'CRITICAL' AND source IN ('ai', 'report')
          AND created_at >= now() - CAST(%s AS integer) * interval '1 second'""", 1),
}


class PostgisAlertStore(AlertStore):
    def __init__(self, repo: PostgisHazardRepository | None = None):
        self._repo = repo or PostgisHazardRepository()

    def _run(self, sql: str, params: tuple = (), *, fetch: str = "all", commit: bool = False):
        conn = self._repo.connect()
        try:
            cur = conn.cursor()
            cur.execute(sql, params)
            result = None
            if fetch == "all":
                result = cur.fetchall()
            elif fetch == "one":
                result = cur.fetchone()
            if commit:
                conn.commit()
            return result
        except RepositoryUnavailable:
            raise
        except Exception as exc:
            raise RepositoryUnavailable(f"alert query failed: {exc}") from exc
        finally:
            conn.close()

    def load_rules(self) -> list[AlertRule]:
        rows = self._run("""
            SELECT rule_id, metric_name, category, comparison, threshold::float, unit, window_seconds,
                   severity, reason, response_steps
            FROM alert_rules WHERE is_enabled ORDER BY rule_id""")
        return [AlertRule(*row) for row in rows]

    def db_metric(self, metric_name: str, window_seconds: int) -> float | None:
        if metric_name not in _DB_METRICS:
            return None
        sql, min_samples = _DB_METRICS[metric_name]
        value, count = self._run(sql, (window_seconds,), fetch="one")
        if value is None or count < min_samples:
            return None
        return round(float(value), 1)

    def open_event_id(self, rule_id: int) -> int | None:
        row = self._run("""
            SELECT event_id FROM alert_events WHERE rule_id = %s AND resolved_at IS NULL
            ORDER BY fired_at DESC LIMIT 1""", (rule_id,), fetch="one")
        return row[0] if row else None

    def insert_event(self, rule_id: int, value: float, message: str) -> int:
        row = self._run("""
            INSERT INTO alert_events (rule_id, metric_value, message) VALUES (%s, %s, %s)
            RETURNING event_id""", (rule_id, value, message), fetch="one", commit=True)
        return row[0]

    def mark_delivered(self, event_id: int, message_id: int) -> None:
        self._run("UPDATE alert_events SET telegram_delivered = TRUE, telegram_message_id = %s WHERE event_id = %s",
                  (message_id, event_id), fetch="none", commit=True)

    def resolve_event(self, event_id: int) -> None:
        self._run("UPDATE alert_events SET resolved_at = now() WHERE event_id = %s AND resolved_at IS NULL",
                  (event_id,), fetch="none", commit=True)

    def recent_events(self, limit: int) -> list[dict]:
        rows = self._run("""
            SELECT e.event_id, r.metric_name, r.category, r.severity, e.metric_value::float, r.threshold::float,
                   r.unit, e.message, e.fired_at, e.telegram_delivered, e.resolved_at
            FROM alert_events e JOIN alert_rules r USING (rule_id)
            ORDER BY e.fired_at DESC LIMIT %s""", (limit,))
        keys = ("event_id", "metric_name", "category", "severity", "metric_value", "threshold", "unit", "message",
                "fired_at", "telegram_delivered", "resolved_at")
        return [
            {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in zip(keys, row)}
            for row in rows
        ]


def format_alert(rule: AlertRule, value: float) -> str:
    title = TITLES.get(rule.metric_name, rule.metric_name)
    text = (f"[{rule.severity}] {title}: {value:g} {rule.unit} "
            f"(threshold {rule.comparison} {rule.threshold:g} {rule.unit})")
    if rule.response_steps:
        text += f"\nWhat to do: {rule.response_steps}"
    return text


def format_resolved(rule: AlertRule, value: float) -> str:
    return f"[RESOLVED] {TITLES.get(rule.metric_name, rule.metric_name)}: now {value:g} {rule.unit}"


@dataclass
class Evaluation:
    metric_name: str
    value: float | None
    breached: bool
    action: str  # fired | resolved | still_open | ok | unknown


@dataclass
class AlertEngine:
    store: AlertStore
    metrics: MetricsStore
    notifier: TelegramNotifier
    # Open alerts by metric, used for de-duplication when the database is down.
    _open_in_memory: dict[str, int | None] = field(default_factory=dict)

    def compute(self, rule: AlertRule) -> float | None:
        name, window = rule.metric_name, rule.window_seconds
        if name == "api_p95_latency_ms":
            return self.metrics.p95_latency_ms(window)
        if name == "http_5xx_count":
            return float(self.metrics.count_5xx(window))
        if name == "sentinel_response_ms":
            last3 = self.metrics.last_samples(name, window, 3)
            # "Sentinel-2 responds in more than 8 s for 3 requests": all three slow <=> the fastest is slow.
            return min(last3) if len(last3) == 3 else None
        if name == "backend_health_failures":
            return None  # watchdog.py
        try:
            return self.store.db_metric(name, window)
        except RepositoryUnavailable as exc:
            log.warning("cannot compute %s: %s", name, exc)
            return None

    def evaluate_once(self) -> list[Evaluation]:
        try:
            rules = self.store.load_rules()
            db_up = True
        except RepositoryUnavailable as exc:
            log.warning("alert rules unavailable, using built-in defaults: %s", exc)
            rules, db_up = DEFAULT_RULES, False

        results = []
        for rule in rules:
            value = self.compute(rule)
            if value is None:
                results.append(Evaluation(rule.metric_name, None, False, "unknown"))
                continue
            breached = rule.breached(value)
            open_id, known = self._open_event(rule, db_up)
            if breached and not known:
                self._fire(rule, value, db_up)
                action = "fired"
            elif breached:
                action = "still_open"
            elif known:
                self._resolve(rule, value, open_id, db_up)
                action = "resolved"
            else:
                action = "ok"
            results.append(Evaluation(rule.metric_name, value, breached, action))
        return results

    def _open_event(self, rule: AlertRule, db_up: bool) -> tuple[int | None, bool]:
        if db_up and rule.rule_id > 0:
            try:
                event_id = self.store.open_event_id(rule.rule_id)
                return event_id, event_id is not None
            except RepositoryUnavailable:
                pass
        return self._open_in_memory.get(rule.metric_name), rule.metric_name in self._open_in_memory

    def _fire(self, rule: AlertRule, value: float, db_up: bool) -> None:
        message = format_alert(rule, value)
        log.warning("ALERT %s", message.splitlines()[0])
        event_id = None
        if db_up and rule.rule_id > 0:
            try:
                event_id = self.store.insert_event(rule.rule_id, value, message)
            except RepositoryUnavailable as exc:
                log.error("could not store alert: %s", exc)
        self._open_in_memory[rule.metric_name] = event_id
        message_id = self.notifier.send(message)
        if message_id is not None and event_id is not None:
            try:
                self.store.mark_delivered(event_id, message_id)
            except RepositoryUnavailable as exc:
                log.error("could not mark alert delivered: %s", exc)

    def _resolve(self, rule: AlertRule, value: float, event_id: int | None, db_up: bool) -> None:
        log.info("RESOLVED %s = %s", rule.metric_name, value)
        if event_id is not None and db_up:
            try:
                self.store.resolve_event(event_id)
            except RepositoryUnavailable as exc:
                log.error("could not resolve alert: %s", exc)
        self._open_in_memory.pop(rule.metric_name, None)
        self.notifier.send(format_resolved(rule, value))


class MonitoringLoop:
    """Runs the engine every `interval` seconds in a background thread while the backend is up."""

    def __init__(self, engine: AlertEngine, interval: float = 60.0):
        self.engine = engine
        self.interval = interval
        self.last_run: datetime | None = None
        self.last_results: list[Evaluation] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    def run_once(self) -> list[Evaluation]:
        with self._lock:  # the API's "evaluate now" and the timer never overlap
            try:
                self.last_results = self.engine.evaluate_once()
            except Exception:  # never let the monitor kill itself
                log.exception("alert evaluation crashed")
            self.last_run = datetime.now().astimezone()
            return self.last_results

    def _loop(self) -> None:
        # First check after one interval, so a cold start does not page anyone.
        while not self._stop.wait(self.interval):
            self.run_once()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="minar-monitor", daemon=True)
        self._thread.start()
        log.info("monitoring started (every %ss, telegram %s)", self.interval,
                 "on" if self.engine.notifier.enabled else "off")

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
