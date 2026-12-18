"""Unit tests for monitoring and alerting (FR-08): metrics, alert rules, Telegram, watchdog.
No database, network or Telegram token needed: they are replaced by fakes."""
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.alerting import AlertEngine, AlertRule, AlertStore, format_alert  # noqa: E402
from services.metrics import MetricsStore  # noqa: E402
from services.repository import RepositoryUnavailable  # noqa: E402
from services.telegram_notifier import TelegramNotifier  # noqa: E402
from watchdog import Watchdog  # noqa: E402


class Clock:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


class FakeNotifier(TelegramNotifier):
    def __init__(self):
        super().__init__(token="x", chat_id="y")
        self.sent = []

    def send(self, text):
        self.sent.append(text)
        return len(self.sent)


class FakeStore(AlertStore):
    def __init__(self, rules, db_values=None, down=False):
        self.rules, self.db_values, self.down = rules, db_values or {}, down
        self.events = {}  # event_id -> dict
        self.next_id = 1

    def _check(self):
        if self.down:
            raise RepositoryUnavailable("database unavailable: test")

    def load_rules(self):
        self._check()
        return self.rules

    def db_metric(self, metric_name, window_seconds):
        self._check()
        return self.db_values.get(metric_name)

    def open_event_id(self, rule_id):
        self._check()
        return next((i for i, e in self.events.items() if e["rule_id"] == rule_id and not e["resolved"]), None)

    def insert_event(self, rule_id, value, message):
        self._check()
        self.events[self.next_id] = {"rule_id": rule_id, "value": value, "resolved": False, "delivered": None}
        self.next_id += 1
        return self.next_id - 1

    def mark_delivered(self, event_id, message_id):
        self.events[event_id]["delivered"] = message_id

    def resolve_event(self, event_id):
        self.events[event_id]["resolved"] = True

    def recent_events(self, limit):
        return list(self.events.values())[:limit]


P95 = AlertRule(1, "api_p95_latency_ms", "system", ">", 2000, "ms", 300, "WARNING", "", "Check the logs.")
FIVE_XX = AlertRule(2, "http_5xx_count", "system", ">", 10, "errors", 180, "ALERT")
SENTINEL = AlertRule(3, "sentinel_response_ms", "system", ">", 8000, "ms", 300, "WARNING")
AI_FALLBACK = AlertRule(4, "ai_fallback_rate_pct", "ai", ">", 20, "%", 600, "ALERT")
HEALTH = AlertRule(5, "backend_health_failures", "system", ">=", 3, "checks", 90, "CRITICAL")


# ---------------- metrics ----------------

def test_p95_needs_enough_requests_and_ignores_health_checks():
    m = MetricsStore(clock=Clock())
    for _ in range(10):
        m.record_request("GET", "/health", 200, 9000)
    assert m.p95_latency_ms(300) is None
    for ms in [100] * 19 + [5000]:
        m.record_request("POST", "/api/analyze", 200, ms)
    assert m.p95_latency_ms(300) == 100  # one slow request out of 20 is not the 95th percentile


def test_old_requests_leave_the_window():
    clock = Clock()
    m = MetricsStore(clock=clock)
    for _ in range(3):
        m.record_request("POST", "/api/analyze", 503, 50)
    assert m.count_5xx(180) == 3
    clock.t += 181
    assert m.count_5xx(180) == 0


# ---------------- alert engine ----------------

def make_engine(rules, **store_kwargs):
    clock = Clock()
    metrics = MetricsStore(clock=clock)
    notifier = FakeNotifier()
    store = FakeStore(rules, **store_kwargs)
    return AlertEngine(store=store, metrics=metrics, notifier=notifier), metrics, store, notifier


def test_alert_fires_once_and_resolves():
    engine, metrics, store, notifier = make_engine([FIVE_XX])
    for _ in range(11):
        metrics.record_request("POST", "/api/analyze", 500, 30)

    assert engine.evaluate_once()[0].action == "fired"
    assert engine.evaluate_once()[0].action == "still_open"  # no second message while it lasts
    assert len(notifier.sent) == 1
    assert notifier.sent[0].startswith("[ALERT] Server errors are growing: 11 errors")
    assert store.events[1]["delivered"] == 1

    metrics._clock.t += 200  # errors leave the 3-minute window
    assert engine.evaluate_once()[0].action == "resolved"
    assert notifier.sent[-1].startswith("[RESOLVED]")
    assert store.events[1]["resolved"]


def test_sentinel_needs_three_slow_answers_in_a_row():
    engine, metrics, _, notifier = make_engine([SENTINEL])
    for ms in (9000, 9500):
        metrics.record_sample("sentinel_response_ms", ms)
    assert engine.evaluate_once()[0].action == "unknown"
    metrics.record_sample("sentinel_response_ms", 3000)  # one fast answer: feed is fine
    assert engine.evaluate_once()[0].action == "ok"
    for ms in (9000, 12000, 16000):
        metrics.record_sample("sentinel_response_ms", ms)
    result = engine.evaluate_once()[0]
    assert (result.action, result.value) == ("fired", 9000)
    assert "Satellite imagery feed is slow" in notifier.sent[0]


def test_database_metrics_and_unknown_values():
    engine, _, _, notifier = make_engine([AI_FALLBACK, HEALTH], db_values={"ai_fallback_rate_pct": 25.0})
    results = {r.metric_name: r for r in engine.evaluate_once()}
    assert results["ai_fallback_rate_pct"].action == "fired"
    assert results["backend_health_failures"].action == "unknown"  # watchdog's job
    assert len(notifier.sent) == 1


def test_database_down_uses_default_rules_and_still_alerts():
    engine, metrics, _, notifier = make_engine([P95], down=True)
    for _ in range(20):
        metrics.record_request("POST", "/api/analyze", 200, 2500)
    results = {r.metric_name: r.action for r in engine.evaluate_once()}
    assert results["api_p95_latency_ms"] == "fired"
    assert engine.evaluate_once()[0].action == "still_open"  # de-duplicated in memory
    assert len(notifier.sent) == 1


def test_alert_message_has_threshold_and_steps():
    text = format_alert(P95, 2450.0)
    assert text.splitlines()[0] == "[WARNING] API is slow (p95 latency): 2450 ms (threshold > 2000 ms)"
    assert "Check the logs." in text


def test_disabled_telegram_never_raises():
    assert TelegramNotifier(token="", chat_id="").send("hello") is None


# ---------------- watchdog ----------------

class Timeline:
    def __init__(self):
        self.now = datetime(2026, 12, 19, 10, 7).astimezone()

    def __call__(self):
        return self.now


def test_watchdog_alerts_after_three_failures_and_resolves():
    answers = iter([None, None, None, None, {"database": "up"}])
    clock = Timeline()
    dog = Watchdog(notifier=FakeNotifier(), check=lambda: next(answers), now=clock)
    assert dog.tick() == [] and dog.tick() == []
    assert dog.tick() == ["[ALERT] Backend is not responding since 10:07"]
    assert dog.tick() == []
    clock.now += timedelta(minutes=5)
    assert dog.tick()[0].startswith("[RESOLVED] Backend is responding again")


def test_watchdog_database_down_for_60_seconds():
    clock = Timeline()
    dog = Watchdog(notifier=FakeNotifier(), check=lambda: {"database": "down"}, now=clock)
    assert dog.tick() == []
    clock.now += timedelta(seconds=30)
    assert dog.tick() == []
    clock.now += timedelta(seconds=30)
    assert dog.tick() == ["[ALERT] Database connection lost since 10:07"]
    dog.check = lambda: {"database": "up"}
    assert dog.tick() == ["[RESOLVED] Database connection is back"]
