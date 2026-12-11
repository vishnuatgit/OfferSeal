"""Tell Telegram where OfferSeal's bot lives. Run once after deploying, from your own computer:

    set TELEGRAM_BOT_TOKEN and TELEGRAM_WEBHOOK_SECRET in this terminal (the same values as on Render), then
    python scripts/telegram_webhook.py https://your-site.onrender.com

The token and secret are read from the environment and never printed."""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from urllib.parse import urlsplit


def main(argv: list[str]) -> int:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    secret = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "").strip()
    if len(argv) != 2 or urlsplit(argv[1]).scheme != "https":
        print("Usage: python scripts/telegram_webhook.py https://your-site.onrender.com")
        return 2
    if not token or len(secret) < 16 or not secret.replace("_", "").replace("-", "").isalnum():
        print("Set TELEGRAM_BOT_TOKEN, and TELEGRAM_WEBHOOK_SECRET to 16 or more letters, digits, _ or -.")
        return 2
    body = json.dumps(
        {
            "url": f"{argv[1].rstrip('/')}/telegram/{secret}",
            "secret_token": secret,
            "allowed_updates": ["message"],
            "drop_pending_updates": True,
        }
    ).encode()
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/setWebhook", data=body, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:  # noqa: S310 - a fixed https address
            answer = json.load(response)
    except OSError as exc:
        print(f"Couldn't reach Telegram ({type(exc).__name__}). Check the token and your connection.")
        return 1
    print("Done: the bot now answers messages." if answer.get("ok") else f"Telegram said: {answer.get('description')}")
    return 0 if answer.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
