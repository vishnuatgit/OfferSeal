"""The Telegram bot's webhook."""

import json

import pytest
from fastapi.testclient import TestClient

from offerseal.online import FetchError
from offerseal.proof.company import StaticCompanyFiles
from offerseal.web.app import create_app

SECRET = "s3cret-for-tests-only"


class FakeFetcher:
    def __init__(self, files):
        self.files, self.urls = files, []

    def get(self, url):
        self.urls.append(url)
        if "/getFile?" in url:
            return json.dumps({"ok": True, "result": {"file_path": "photos/file_1.png"}}).encode()
        if url.endswith("/photos/file_1.png") and self.files:
            return self.files
        raise FetchError("not found", status=404)


@pytest.fixture()
def bot(demo, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:fake")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", SECRET)
    return TestClient(create_app(files=StaticCompanyFiles({demo.domain: demo.file}), demo=demo))


def send(client, message, header=SECRET):
    return client.post(
        "/telegram",
        json={"update_id": 1, "message": message},
        headers={"X-Telegram-Bot-Api-Secret-Token": header},
    )


def test_unknown_without_the_header_secret(bot, demo, monkeypatch):
    msg = {"message_id": 1, "chat": {"id": 7}, "text": "hi"}
    assert send(bot, msg, header="wrong").status_code == 404
    assert send(bot, msg, header="").status_code == 404
    # The secret is never in the address any more: the old path form is simply not found.
    assert (
        bot.post(f"/telegram/{SECRET}", json={}, headers={"X-Telegram-Bot-Api-Secret-Token": SECRET}).status_code == 404
    )
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN")
    no_bot = TestClient(create_app(files=StaticCompanyFiles({demo.domain: demo.file}), demo=demo))
    assert send(no_bot, msg).status_code == 404


def test_a_pasted_offer_gets_its_warning_signs(bot):
    reply = send(bot, {"message_id": 5, "chat": {"id": 7}, "text": "Selected! Pay Rs 1,850 registration fee by UPI"})
    body = reply.json()
    assert body["method"] == "sendMessage" and body["chat_id"] == 7 and body["reply_parameters"]["message_id"] == 5
    assert "Fees or deposits (serious)" in body["text"] and "1930" in body["text"] and "Not a verdict" in body["text"]


CLEAN = (
    "Cobalt Retail Analytics Private Limited, 4th Floor, Example Towers, Baner Road, Pune 411045. "
    "Dear Ravi, we are happy to offer you the role of trainee analyst, starting on 1 July 2026, "
    "with a monthly stipend of Rs 20,000. Please reply to confirm your joining date with the HR team."
)


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("Hi, are you hiring?", "Too little text to check."),
        (CLEAN, "No warning signs found. This does not prove the offer is real."),
    ],
)
def test_a_clean_or_short_message_is_never_called_fine(bot, text, said):
    reply = send(bot, {"message_id": 6, "chat": {"id": 7}, "text": text}).json()["text"]
    assert said in reply
    assert reply.count("No warning signs found") == said.count("No warning signs found")


def test_help_and_things_it_ignores(bot):
    assert "Send me a job offer" in send(bot, {"message_id": 1, "chat": {"id": 7}, "text": "/start"}).json()["text"]
    big = {"message_id": 1, "chat": {"id": 7}, "document": {"file_id": "x", "file_size": 9_000_000}}
    assert "over 5 MB" in send(bot, big).json()["text"]
    odd = {
        "message_id": 1,
        "chat": {"id": 7},
        "document": {"file_id": "x", "file_name": "a.zip", "mime_type": "application/zip"},
    }
    assert "I can read PDFs" in send(bot, odd).json()["text"]
    assert (
        bot.post(
            "/telegram", json={"edited_message": {}}, headers={"X-Telegram-Bot-Api-Secret-Token": SECRET}
        ).status_code
        == 200
    )


def test_a_photo_is_fetched_and_read(bot):
    fetcher = FakeFetcher(bot.get("/demo/qr.png").content)
    bot.app.state.telegram_bot.fetcher = fetcher
    sizes = [{"file_id": "small", "file_size": 10}, {"file_id": "big", "file_size": 99}]
    photo = {"message_id": 2, "chat": {"id": 8}, "photo": sizes}
    text = send(bot, photo).json()["text"]
    assert "file_id=big" in fetcher.urls[0] and "Not a verdict" in text
    fetcher.files = None
    assert "couldn't get that file" in send(bot, photo).json()["text"]


def test_each_chat_is_limited(bot):
    for _ in range(10):
        send(bot, {"message_id": 1, "chat": {"id": 9}, "text": "/help"})
    assert "Try again in a minute" in send(bot, {"message_id": 1, "chat": {"id": 9}, "text": "/help"}).json()["text"]
    assert "Send me a job offer" in send(bot, {"message_id": 1, "chat": {"id": 10}, "text": "/help"}).json()["text"]


def test_set_webhook_script_needs_its_settings(monkeypatch, capsys):
    import importlib.util

    spec = importlib.util.spec_from_file_location("tw", "scripts/telegram_webhook.py")
    tw = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tw)
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    assert tw.main(["x", "https://example.onrender.com"]) == 2 and "Set TELEGRAM_BOT_TOKEN" in capsys.readouterr().out
    assert tw.main(["x", "http://insecure.example"]) == 2
