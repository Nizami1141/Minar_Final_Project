"""Health watchdog: a separate process that checks the backend from the outside and alerts Telegram.

A crashed backend cannot send its own alert, so this runs on its own (a second container in
docker-compose, or a second terminal locally):

    python backend/watchdog.py           # run forever
    python backend/watchdog.py --test    # send one test message to Telegram and exit

Rules (from the proposal):
    Backend health  no response 3 times in a row  -> [ALERT] Backend is not responding since 10:07
    Database        /health reports it down 60 s  -> [ALERT] Database connection lost since 12:04
When the problem is gone a [RESOLVED] message is sent.

Settings: BACKEND_URL, WATCHDOG_INTERVAL_SECONDS (30), WATCHDOG_FAILURES (3), WATCHDOG_DB_DOWN_SECONDS (60),
TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(Path(__file__).resolve().parent.parent / ".env.local")
load_dotenv(Path(__file__).resolve().parent / ".env", override=True)

from services.telegram_notifier import TelegramNotifier  # noqa: E402

log = logging.getLogger("minar.watchdog")


def fetch_health(url: str, timeout: float = 5.0) -> dict | None:
    """Return the /health JSON, or None if the backend did not answer properly."""
    try:
        with urllib.request.urlopen(f"{url.rstrip('/')}/health", timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        log.warning("health check failed: %s", exc.__class__.__name__)
        return None


def _hhmm(moment: datetime) -> str:
    return moment.strftime("%H:%M")


@dataclass
class Watchdog:
    notifier: TelegramNotifier
    check: callable
    failures_to_alert: int = 3
    db_down_seconds: float = 60
    now: callable = lambda: datetime.now().astimezone()

    failures: int = 0
    backend_down_since: datetime | None = None
    backend_alerted: bool = False
    db_down_since: datetime | None = None
    db_alerted: bool = False

    def tick(self) -> list[str]:
        """Run one check; return the messages sent (handy for tests)."""
        sent: list[str] = []
        now = self.now()
        health = self.check()

        if health is None:
            self.failures += 1
            self.backend_down_since = self.backend_down_since or now
            if self.failures >= self.failures_to_alert and not self.backend_alerted:
                sent.append(f"[ALERT] Backend is not responding since {_hhmm(self.backend_down_since)}")
                self.backend_alerted = True
            # While the backend is down we know nothing about the database.
            return self._send(sent)

        if self.backend_alerted:
            minutes = max(1, round((now - self.backend_down_since).total_seconds() / 60))
            sent.append(f"[RESOLVED] Backend is responding again (was down about {minutes} min)")
        self.failures, self.backend_down_since, self.backend_alerted = 0, None, False

        if health.get("database") == "down":
            self.db_down_since = self.db_down_since or now
            if (now - self.db_down_since).total_seconds() >= self.db_down_seconds and not self.db_alerted:
                sent.append(f"[ALERT] Database connection lost since {_hhmm(self.db_down_since)}")
                self.db_alerted = True
        else:
            if self.db_alerted:
                sent.append("[RESOLVED] Database connection is back")
            self.db_down_since, self.db_alerted = None, False

        return self._send(sent)

    def _send(self, messages: list[str]) -> list[str]:
        for message in messages:
            log.warning(message)
            self.notifier.send(message)
        return messages


def main() -> int:
    parser = argparse.ArgumentParser(description="MinaR health watchdog")
    parser.add_argument("--test", action="store_true", help="send a test message to Telegram and exit")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    notifier = TelegramNotifier()
    backend_url = os.environ.get("BACKEND_URL", "http://127.0.0.1:8000")

    if args.test:
        if not notifier.enabled:
            log.error("set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID first (see .env.example)")
            return 1
        ok = notifier.send(f"[TEST] MinaR watchdog can reach this channel ({_hhmm(datetime.now().astimezone())})")
        log.info("test message %s", "sent" if ok else "NOT sent, see the error above")
        return 0 if ok else 1

    interval = float(os.environ.get("WATCHDOG_INTERVAL_SECONDS", "30"))
    dog = Watchdog(
        notifier=notifier,
        check=lambda: fetch_health(backend_url),
        failures_to_alert=int(os.environ.get("WATCHDOG_FAILURES", "3")),
        db_down_seconds=float(os.environ.get("WATCHDOG_DB_DOWN_SECONDS", "60")),
    )
    log.info("watching %s every %ss (telegram %s)", backend_url, interval, "on" if notifier.enabled else "off")
    try:
        while True:
            dog.tick()
            time.sleep(interval)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
