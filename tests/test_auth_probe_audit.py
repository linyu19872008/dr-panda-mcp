from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from httpx import ASGITransport

from dr_panda_mcp import auth
from dr_panda_mcp.config import Config
from dr_panda_mcp.runtime import Runtime, create_runtime
from dr_panda_mcp.server import create_app
from dr_panda_mcp.web import auth_routes as auth_routes_module

BASE = "http://test"
SINCE = datetime(2000, 1, 1, tzinfo=UTC)

MYSQL_PAYLOAD = {
    "type": "mysql",
    "name": "probe-mysql",
    "enabled": "on",
    "host": "127.0.0.1",
    "port": "3306",
    "user": "u",
    "default_db": "app",
    "secret_password": "pw",
    "timeout_s": "15",
    "max_rows": "100",
    "max_bytes": "102400",
    "operator_notes": "",
}


async def _admin_app(tmp_path: Path):
    cfg = Config(
        host="127.0.0.1",
        port=8111,
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'dr-panda.sqlite'}",
        secret_key_b64=None,
        log_level="INFO",
    )
    runtime = await create_runtime(cfg, key_file=tmp_path / "secret.key")
    await auth.create_admin(
        runtime.session_factory, password_hash=auth.hash_password("abcdefgh")
    )
    key = auth.load_or_create_session_key(cfg.session_key_file)
    app = create_app(cfg, runtime, auth_required=True, session_key=key)
    return runtime, app


async def test_login_logout_and_failed_login_are_audited(tmp_path: Path) -> None:
    runtime, app = await _admin_app(tmp_path)
    try:
        async with httpx.AsyncClient(
            transport=ASGITransport(app=app), base_url=BASE
        ) as client:
            await client.get("/login")
            csrf = client.cookies.get(auth.CSRF_COOKIE)
            bad = await client.post(
                "/login",
                data={"_csrf": csrf, "username": "admin", "password": "wrong"},
                follow_redirects=False,
            )
            assert bad.status_code == 401

            csrf = client.cookies.get(auth.CSRF_COOKIE)
            good = await client.post(
                "/login",
                data={"_csrf": csrf, "username": "admin", "password": "abcdefgh"},
                follow_redirects=False,
            )
            assert good.status_code == 303

            await client.get("/")
            csrf = client.cookies.get(auth.CSRF_COOKIE)
            out = await client.post(
                "/logout", data={"_csrf": csrf}, follow_redirects=False
            )
            assert out.status_code == 303

        rows, _total = await runtime.store.list_audit(since=SINCE)
        auth_rows = [row for row in rows if row.action.startswith("auth.")]
        failed = [row for row in auth_rows if row.action == "auth.login" and row.outcome == "failed"]
        success = [row for row in auth_rows if row.action == "auth.login" and row.outcome == "ok"]
        logout = [row for row in auth_rows if row.action == "auth.logout"]

        assert failed and failed[0].actor == "admin"
        assert failed[0].error_code == "AUTH_FAILED"
        assert failed[0].request_id
        assert "wrong" not in (failed[0].summary or "")
        assert success and success[0].actor == "admin"
        assert logout and logout[0].actor == "admin"
    finally:
        await runtime.close()


async def test_lockout_is_audited(tmp_path: Path) -> None:
    runtime, app = await _admin_app(tmp_path)
    auth_routes_module._FAILED_LOGINS.clear()
    try:
        async with httpx.AsyncClient(
            transport=ASGITransport(app=app), base_url=BASE
        ) as client:
            await client.get("/login")
            for _ in range(6):
                csrf = client.cookies.get(auth.CSRF_COOKIE)
                response = await client.post(
                    "/login",
                    data={"_csrf": csrf, "username": "admin", "password": "wrong"},
                    follow_redirects=False,
                )
                if response.status_code == 429:
                    break
            assert response.status_code == 429

        rows, _total = await runtime.store.list_audit(since=SINCE)
        limited = [
            row
            for row in rows
            if row.action == "auth.login" and row.error_code == "RATE_LIMITED"
        ]
        assert limited and limited[0].actor == "admin"
    finally:
        auth_routes_module._FAILED_LOGINS.clear()
        await runtime.close()


async def test_invalid_mcp_token_is_audited_but_missing_header_is_not(
    tmp_path: Path,
) -> None:
    runtime, app = await _admin_app(tmp_path)
    try:
        async with httpx.AsyncClient(
            transport=ASGITransport(app=app), base_url=BASE
        ) as client:
            missing = await client.post("/mcp", json={})
            invalid = await client.post(
                "/mcp", headers={"authorization": "Bearer not-a-real-token"}, json={}
            )
            assert missing.status_code == 401
            assert invalid.status_code == 401

        rows, _total = await runtime.store.list_audit(since=SINCE)
        token_failed = [row for row in rows if row.action == "auth.token_failed"]
        assert len(token_failed) == 1
        assert token_failed[0].actor == "anonymous"
        assert token_failed[0].error_code == "TOKEN_INVALID"
        assert "not-a-real-token" not in (token_failed[0].summary or "")
    finally:
        await runtime.close()


async def test_probe_is_audited(
    runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    from dr_panda_mcp.web import routes as routes_module

    async def fake_probe(draft, existing):
        return {
            "ok": True,
            "message": "ok",
            "code": None,
            "duration_ms": 7,
        }

    monkeypatch.setattr(routes_module, "_test_draft_target", fake_probe)
    app = create_app(runtime.config, runtime, auth_required=False)
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app), base_url=BASE
    ) as client:
        response = await client.post("/targets/probe", data=MYSQL_PAYLOAD)
    assert response.status_code == 200

    rows, _total = await runtime.store.list_audit(since=SINCE)
    probe = next(row for row in rows if row.action == "target.probe")
    assert probe.target_name == "probe-mysql"
    assert probe.environment_key == "default"
    assert probe.outcome == "ok"
    assert probe.elapsed_ms == 7
    assert "mysql" in (probe.summary or "")
