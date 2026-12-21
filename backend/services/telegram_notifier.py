"""Sends alert messages to the team's Telegram channel through the Bot API.

Settings (environment, never committed — see .env.example):
    TELEGRAM_BOT_TOKEN  token from @BotFather
    TELEGRAM_CHAT_ID    id of the channel or group (e.g. -1001234567890)

Without them the notifier is disabled: alerts are still logged and stored in alert_events.
Uses only the standard library, so the backend needs no extra package.
Setup helper: python backend/telegram_setup.py (finds the chat id and sends a test message).
"""
from __future__ import annotations

import json
import logging
import os
import time
import urllib.error
import urllib.request

log = logging.getLogger("minar.telegram")

API_URL = "https://api.telegram.org/bot{token}/{method}"
MAX_LENGTH = 4096  # Telegram's limit for one message

# The first tag of the message decides the icon, so the channel can be scanned at a glance.
ICONS = {
    "[CRITICAL]": "🔴",
    "[ALERT]": "🟠",
    "[WARNING]": "🟡",
    "[RESOLVED]": "✅",
    "[TEST]": "🧪",
}


class TelegramError(RuntimeError):
    """The Bot API refused the request (bad token, bot not in the chat, ...)."""


def decorate(text: str) -> str:
    """Add the severity icon and the product name; keep the message under Telegram's limit."""
    icon = next((i for tag, i in ICONS.items() if text.startswith(tag)), "ℹ️")
    text = f"{icon} MinaR · {text}"
    return text if len(text) <= MAX_LENGTH else text[: MAX_LENGTH - 1] + "…"


class TelegramNotifier:
    def __init__(self, token: str | None = None, chat_id: str | None = None, timeout: float = 8.0,
                 retries: int = 2, retry_delay: float = 2.0):
        self.token = token if token is not None else os.environ.get("TELEGRAM_BOT_TOKEN", "")
        self.chat_id = chat_id if chat_id is not None else os.environ.get("TELEGRAM_CHAT_ID", "")
        self.timeout = timeout
        self.retries = retries
        self.retry_delay = retry_delay

    @property
    def enabled(self) -> bool:
        return bool(self.token and self.chat_id)

    # ---------- low level ----------
    def _call(self, method: str, payload: dict | None = None):
        """Call a Bot API method, retrying network failures (the TLS handshake to api.telegram.org
        sometimes times out) and flood control. Raises TelegramError or the last network error."""
        for attempt in range(self.retries + 1):
            last_try = attempt == self.retries
            try:
                return self._call_once(method, payload)
            except TelegramError as exc:
                if "HTTP 429" not in str(exc) or last_try:  # a bad token or chat will not get better
                    raise
            except Exception:  # timeout, connection reset, DNS
                if last_try:
                    raise
            time.sleep(self.retry_delay)

    def _call_once(self, method: str, payload: dict | None = None):
        """One Bot API request. Returns `result`; raises TelegramError or a network error."""
        body = json.dumps(payload or {}).encode()
        request = urllib.request.Request(
            API_URL.format(token=self.token, method=method), data=body,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            # The token is part of the URL, so never log the URL or the original exception.
            try:
                data = json.loads(exc.read().decode("utf-8"))
            except Exception:
                data = {}
            raise TelegramError(f"HTTP {exc.code}: {data.get('description', 'no description')}") from None
        if not data.get("ok"):
            raise TelegramError(data.get("description", "ok=false"))
        return data.get("result")

    # ---------- used by the alert engine and the watchdog ----------
    def send(self, text: str) -> int | None:
        """Send a message. Returns the Telegram message_id, or None if disabled or delivery failed.
        Never raises: a broken alert channel must not break the backend."""
        if not self.enabled:
            log.info("telegram disabled, alert only logged: %s", text)
            return None

        payload = {"chat_id": self.chat_id, "text": decorate(text), "disable_web_page_preview": True}
        try:
            return (self._call("sendMessage", payload) or {}).get("message_id")
        except TelegramError as exc:
            log.error("telegram rejected the alert: %s", exc)
        except Exception as exc:  # network down after all retries
            log.error("telegram delivery failed: %s", exc.__class__.__name__)
        return None

    # ---------- used by telegram_setup.py ----------
    def bot_info(self) -> dict:
        """getMe: which bot the token belongs to. Raises TelegramError on a bad token."""
        return self._call("getMe")

    def recent_chats(self) -> list[dict]:
        """Chats the bot has seen recently (from getUpdates), newest first, without duplicates."""
        chats: dict[int, dict] = {}
        for update in reversed(self._call("getUpdates") or []):
            for key in ("message", "channel_post", "my_chat_member", "edited_message", "edited_channel_post"):
                chat = (update.get(key) or {}).get("chat")
                if chat and chat["id"] not in chats:
                    chats[chat["id"]] = {
                        "id": chat["id"],
                        "type": chat.get("type"),
                        "title": chat.get("title") or chat.get("username") or chat.get("first_name") or "",
                    }
        return list(chats.values())
