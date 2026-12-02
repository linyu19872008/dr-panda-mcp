from __future__ import annotations

import logging

from dr_panda_mcp.log import RedactingFormatter, redact_log_text


def _formatted(message: str) -> str:
    record = logging.LogRecord("test", logging.INFO, __file__, 1, message, None, None)
    return RedactingFormatter("%(message)s").format(record)


def test_nacos_access_token_is_redacted() -> None:
    text = _formatted(
        "GET http://172.17.0.5:8848/nacos/v1/cs/configs?"
        "dataId=x&accessToken=eyJhbGciOiJIUzUxMiJ9.payload.sig HTTP/1.1 200"
    )
    assert "accessToken=***" in text
    assert "eyJhbGciOiJIUzUxMiJ9" not in text


def test_authorization_and_cookie_are_redacted() -> None:
    assert "Bearer ***" not in _formatted("Authorization: Bearer abc.def.ghi")
    assert "abc.def.ghi" not in _formatted("Authorization: Bearer abc.def.ghi")
    assert "drpanda_session" not in _formatted("Cookie: drpanda_session=abc; x=y")


def test_json_credentials_are_redacted() -> None:
    text = _formatted('{"password": "p@ss", "accessToken": "tok", "token_id": 12}')
    assert "p@ss" not in text
    assert '"accessToken": "tok"' not in text
    assert '"accessToken": "***"' in text
    assert '"token_id": 12' in text


def test_dsn_userinfo_is_redacted() -> None:
    text = _formatted("mysql+asyncmy://drpanda:secret@172.17.0.6:3306/drpanda")
    assert "secret" not in text
    assert "drpanda:***@" in text


def test_token_id_is_not_mistaken_for_token() -> None:
    text = _formatted("token_id=12 request=ab12cd34")
    assert "token_id=12" in text
    assert "request=ab12cd34" in text


def test_redact_log_text_leaves_plain_text() -> None:
    assert redact_log_text("tool.call target=test-mysql returned=3") == (
        "tool.call target=test-mysql returned=3"
    )
