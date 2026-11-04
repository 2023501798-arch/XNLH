"""Offline regressions for the weekly-selection Telegram sender."""
from types import SimpleNamespace

import requests

from trading import alert


def test_transport_failure_never_prints_token(monkeypatch, capsys):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "OFFLINE_TEST_TOKEN")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "OFFLINE_CHAT")

    def fail(url, **kwargs):
        raise requests.ConnectionError(f"offline failure for {url}")

    monkeypatch.setattr(alert.requests, "post", fail)
    assert not alert.TelegramAlert().send("fixture")
    output = capsys.readouterr().out
    assert "ConnectionError" in output
    assert "OFFLINE_TEST_TOKEN" not in output


def test_only_bad_request_retries_without_html(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "OFFLINE_TEST_TOKEN")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "OFFLINE_CHAT")
    for status in (400, 429, 503):
        sent = []

        def send(url, *, json, timeout):
            sent.append(json.copy())
            return SimpleNamespace(status_code=status if len(sent) == 1 else 200)

        monkeypatch.setattr(alert.requests, "post", send)
        assert alert.TelegramAlert().send("fixture") is (status == 400)
        assert len(sent) == (2 if status == 400 else 1)
        if status == 400:
            assert "parse_mode" not in sent[1]
