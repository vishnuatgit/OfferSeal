"""The Telegram bot's webhook."""

from __future__ import annotations

import hmac
import os

from fastapi import Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response

from offerseal import engine
from offerseal.extract import to_document
from offerseal.online import FetchError
from offerseal.report import Document
from offerseal.web import telegram
from offerseal.web.common import CHECK_TITLES, MAX_TEXT, _demo_domain
from offerseal.web.security import RateLimiter


def register(app, s) -> None:
    files, lookups, stats, read_data = s.files, s.lookups, s.stats, s.read_data

    tg_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    tg_secret = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "").strip()
    app.state.telegram_bot = telegram.Bot(tg_token) if tg_token and len(tg_secret) >= 16 else None
    chats = RateLimiter(10, 60)

    @app.post("/telegram")
    async def telegram_hook(request: Request):
        """Telegram's webhook. Unknown without the secret in Telegram's own header: never in the address, which
        proxies and access logs can record."""
        header = request.headers.get("x-telegram-bot-api-secret-token", "")
        bot = app.state.telegram_bot
        if not bot or not hmac.compare_digest(header.encode(), tg_secret.encode()):
            return Response(status_code=404)
        try:
            message = (await request.json()).get("message") or {}
        except (ValueError, AttributeError):
            return Response(status_code=200)
        chat = (message.get("chat") or {}).get("id") if isinstance(message, dict) else None
        if not isinstance(chat, int):
            return Response(status_code=200)  # not a message (an edit, a join...): nothing to answer
        msg_id = message.get("message_id") if isinstance(message.get("message_id"), int) else None

        def say(text: str) -> JSONResponse:
            return JSONResponse(telegram.answer(chat, text, msg_id))

        if not chats.allow(f"telegram:{chat}"):
            return say("That's a lot of messages at once. Try again in a minute.")
        text = str(message.get("text") or message.get("caption") or "")
        if text.strip().lower().split("@")[0] in ("/start", "/help"):
            return say(telegram.HELP)
        found = telegram.pick_file(message)
        if isinstance(found, str):
            return say(found)
        if found:
            try:
                data = await run_in_threadpool(bot.download, found[0])
            except FetchError:
                return say("I couldn't get that file from Telegram. Try sending it again, or paste the text.")
            extracted, problem = await read_data(data, found[1])
            del data
            if problem:
                return say(str(problem))
            doc = to_document(extracted)
        elif text.strip():
            if len(text) > MAX_TEXT:
                return say("That is too long. Send the offer itself.")
            doc = Document(text=text, source="telegram")
        else:
            return say(telegram.HELP)
        report = await run_in_threadpool(engine.run, doc, files, None, lookups)
        stats.record(report, "telegram")
        host = _demo_domain()
        site = f"https://{host}/" if host != "demo.offerseal.test" else None
        return say(telegram.reply_text(report, CHECK_TITLES, site))
