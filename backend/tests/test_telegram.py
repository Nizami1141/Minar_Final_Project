"""Unit tests for the Telegram channel: message format, retries, chat discovery, env setup.
No network: the Bot API call is replaced by a fake."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.telegram_notifier import MAX_LENGTH, TelegramError, TelegramNotifier, decorate  # noqa: E402
from telegram_setup import save_setting  # noqa: E402


class FakeApi:
    """Replays a list of results; an Exception in the list is raised instead of returned."""

    def __init__(self, *results):
        self.results = list(results)
        self.calls = []

    def __call__(self, method, payload=None):
        self.calls.append((method, payload))
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def notifier_with(api):
    n = TelegramNotifier(token="123:abc", chat_id="-1001", retry_delay=0)
    n._call_once = api
    return n


def test_icons_by_severity_and_length_limit():
    assert decorate("[CRITICAL] Backend is not responding").startswith("🔴 MinaR · [CRITICAL]")
    assert decorate("[WARNING] slow").startswith("🟡")
    assert decorate("[RESOLVED] ok").startswith("✅")
    assert decorate("hello").startswith("ℹ️")
    assert len(decorate("[ALERT] " + "x" * 5000)) == MAX_LENGTH


def test_send_returns_message_id_and_uses_chat():
    api = FakeApi({"message_id": 42})
    assert notifier_with(api).send("[ALERT] Server errors are growing") == 42
    method, payload = api.calls[0]
    assert method == "sendMessage" and payload["chat_id"] == "-1001"
    assert payload["text"].startswith("🟠 MinaR · [ALERT]")


def test_send_retries_once_after_network_error():
    api = FakeApi(TimeoutError(), {"message_id": 7})
    assert notifier_with(api).send("[WARNING] x") == 7
    assert len(api.calls) == 2


def test_send_retries_on_flood_control_but_not_on_bad_chat():
    assert notifier_with(FakeApi(TelegramError("HTTP 429: Too Many Requests"), {"message_id": 1})).send("x") == 1
    api = FakeApi(TelegramError("HTTP 400: Bad Request: chat not found"))
    assert notifier_with(api).send("x") is None  # no retry: it will not get better
    assert len(api.calls) == 1


def test_send_never_raises_when_everything_fails():
    assert notifier_with(FakeApi(OSError(), OSError(), OSError())).send("x") is None


def test_recent_chats_newest_first_without_duplicates():
    updates = [
        {"message": {"chat": {"id": 5, "type": "private", "first_name": "Nizami"}}},
        {"channel_post": {"chat": {"id": -1001, "type": "channel", "title": "MinaR alerts"}}},
        {"my_chat_member": {"chat": {"id": -1001, "type": "channel", "title": "MinaR alerts"}}},
    ]
    chats = notifier_with(FakeApi(updates)).recent_chats()
    assert [c["id"] for c in chats] == [-1001, 5]
    assert chats[0]["title"] == "MinaR alerts"


def test_save_setting_replaces_or_appends(tmp_path):
    env = tmp_path / ".env.local"
    env.write_text("GEMINI_API_KEY=k\nTELEGRAM_CHAT_ID=old\n", encoding="utf-8")
    save_setting(env, "TELEGRAM_CHAT_ID", "-1001")
    save_setting(env, "TELEGRAM_BOT_TOKEN", "t")
    assert env.read_text(encoding="utf-8").splitlines() == [
        "GEMINI_API_KEY=k", "TELEGRAM_CHAT_ID=-1001", "TELEGRAM_BOT_TOKEN=t",
    ]
