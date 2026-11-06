"""A failed Telegram send must not print the bot token."""
import requests

from trading.alert import TelegramAlert


def test_failed_send_does_not_print_the_token(monkeypatch, capsys):
    monkeypatch.setenv('TELEGRAM_BOT_TOKEN', 'SECRET123')
    monkeypatch.setenv('TELEGRAM_CHAT_ID', '1')

    def refuse(url, **_kwargs):
        raise requests.ConnectionError(f'Max retries exceeded with url: {url}')

    monkeypatch.setattr(requests, 'post', refuse)
    assert TelegramAlert().send('hello') is False
    printed = capsys.readouterr().out
    assert 'ConnectionError' in printed
    assert 'SECRET123' not in printed
