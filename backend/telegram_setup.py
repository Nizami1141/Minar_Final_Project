"""Connects the MinaR alerts to a Telegram channel, step by step.

1. Create a bot with @BotFather and put its token in .env.local:   TELEGRAM_BOT_TOKEN=123456:ABC...
2. Add the bot to your channel or group as an administrator and post any message there.
3. python backend/telegram_setup.py                 -> checks the token, lists the chats the bot has seen
4. python backend/telegram_setup.py --save <id>     -> writes TELEGRAM_CHAT_ID=<id> to .env.local
5. python backend/telegram_setup.py --test          -> sends a test alert to that chat

For Docker, also put both values in .env (use --env-file .env with --save).
The token is never printed.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(HERE.parent / ".env.local")
load_dotenv(HERE / ".env", override=True)

from services.telegram_notifier import TelegramError, TelegramNotifier  # noqa: E402


def save_setting(env_file: Path, key: str, value: str) -> None:
    """Set KEY=value in an env file: replace the line if it exists, append it otherwise."""
    lines = env_file.read_text(encoding="utf-8").splitlines() if env_file.exists() else []
    pattern = re.compile(rf"^\s*{re.escape(key)}\s*=")
    replaced = False
    for i, line in enumerate(lines):
        if pattern.match(line):
            lines[i], replaced = f"{key}={value}", True
    if not replaced:
        lines.append(f"{key}={value}")
    env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Set up Telegram alerts for MinaR")
    parser.add_argument("--save", metavar="CHAT_ID", help="write TELEGRAM_CHAT_ID to the env file")
    parser.add_argument("--env-file", default=str(HERE.parent / ".env.local"),
                        help="env file for --save (default: .env.local in the project root)")
    parser.add_argument("--test", action="store_true", help="send a test alert to TELEGRAM_CHAT_ID")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):  # chat titles may be Cyrillic or emoji; Windows consoles are cp1251
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    if not os.environ.get("TELEGRAM_BOT_TOKEN"):
        print("TELEGRAM_BOT_TOKEN is not set. Create a bot with @BotFather and add the token to .env.local.")
        return 1

    if args.save:
        if not re.fullmatch(r"-?\d+|@\w{5,}", args.save):
            print("chat id must be a number like -1001234567890 (or @channelusername)")
            return 1
        save_setting(Path(args.env_file), "TELEGRAM_CHAT_ID", args.save)
        os.environ["TELEGRAM_CHAT_ID"] = args.save
        print(f"saved TELEGRAM_CHAT_ID to {args.env_file}")
        if not args.test:
            return 0

    notifier = TelegramNotifier()
    try:
        bot = notifier.bot_info()
    except TelegramError as exc:
        print(f"the token is not accepted by Telegram ({exc}). Copy it again from @BotFather.")
        return 1
    except Exception as exc:
        print(f"cannot reach api.telegram.org ({exc.__class__.__name__}). Check the internet connection.")
        return 1
    print(f"bot: @{bot.get('username')} ({bot.get('first_name')})")

    if args.test:
        if not notifier.chat_id:
            print("TELEGRAM_CHAT_ID is not set. Run without --test to find it, then use --save <id>.")
            return 1
        now = datetime.now().astimezone().strftime("%H:%M")
        message_id = notifier.send(f"[TEST] Alerts are connected to this chat ({now}).\n"
                                   "Real alerts look like: [WARNING] Satellite imagery feed is slow: 9000 ms")
        if message_id is None:
            print("not delivered. Is the bot an administrator of the channel? See the error above.")
            return 1
        print(f"test alert delivered (message {message_id}). Telegram alerts are ready.")
        return 0

    try:
        chats = notifier.recent_chats()
    except TelegramError as exc:
        print(f"could not read updates ({exc})")
        return 1
    if not chats:
        print("the bot has not seen any chat yet. Add it to the channel as an administrator, "
              "post a message there and run this again.")
        return 1
    print("chats the bot has seen (newest first):")
    for chat in chats:
        print(f"  {chat['id']:>16}  {chat['type']:<10}  {chat['title']}")
    current = notifier.chat_id or "(not set)"
    print(f"current TELEGRAM_CHAT_ID: {current}")
    print(f"next: python backend/telegram_setup.py --save {chats[0]['id']} --test")
    return 0


if __name__ == "__main__":
    sys.exit(main())
