"""Sends alert messages to the team's Telegram channel through the Bot API.

Settings (environment, never committed — see .env.example):
    TELEGRAM_BOT_TOKEN  token from @BotFather
    TELEGRAM_CHAT_ID    id of the channel or group (e.g. -1001234567890)

Without them the notifier is disabled: alerts are still logged and stored in alert_events.
Uses only the standard library, so the backend needs no extra package.
"""
from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request

log = logging.getLogger("minar.telegram")

API_URL = "https://api.telegram.org/bot{token}/sendMessage"


class TelegramNotifier:
    def __init__(self, token: str | None = None, chat_id: str | None = None, timeout: float = 5.0):
        self.token = token if token is not None else os.environ.get("TELEGRAM_BOT_TOKEN", "")
        self.chat_id = chat_id if chat_id is not None else os.environ.get("TELEGRAM_CHAT_ID", "")
        self.timeout = timeout

    @property
    def enabled(self) -> bool:
        return bool(self.token and self.chat_id)

    def send(self, text: str) -> int | None:
        """Send a message. Returns the Telegram message_id, or None if disabled or delivery failed.
        Never raises: a broken alert channel must not break the backend."""
        if not self.enabled:
            log.info("telegram disabled, alert only logged: %s", text)
            return None

        body = json.dumps({"chat_id": self.chat_id, "text": text, "disable_web_page_preview": True}).encode()
        request = urllib.request.Request(
            API_URL.format(token=self.token), data=body, headers={"Content-Type": "application/json"}, method="POST"
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            # The token is part of the URL, so log only the status, never the URL.
            log.error("telegram rejected the alert: HTTP %s", exc.code)
            return None
        except Exception as exc:  # network down, timeout, bad JSON
            log.error("telegram delivery failed: %s", exc.__class__.__name__)
            return None

        if not payload.get("ok"):
            log.error("telegram returned ok=false: %s", payload.get("description"))
            return None
        return payload.get("result", {}).get("message_id")
