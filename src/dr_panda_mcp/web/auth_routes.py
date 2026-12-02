"""登录、登出路由（M7）。"""

from __future__ import annotations

import hmac
import logging
import time

from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response

from dr_panda_mcp import auth
from dr_panda_mcp import settings as settings_module
from dr_panda_mcp.runtime import Runtime
from dr_panda_mcp.store.protocol import AuditEntry
from dr_panda_mcp.web import async_api, render, theme

logger = logging.getLogger(__name__)
_FAILED_LOGINS: dict[str, list[float]] = {}


def _client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _login_limited(
    request: Request, *, max_attempts: int, window_seconds: float
) -> bool:
    now = time.monotonic()
    recent = [
        stamp
        for stamp in _FAILED_LOGINS.get(_client_key(request), [])
        if now - stamp < window_seconds
    ]
    _FAILED_LOGINS[_client_key(request)] = recent
    return len(recent) >= max_attempts


def _record_login_failure(request: Request) -> None:
    _FAILED_LOGINS.setdefault(_client_key(request), []).append(time.monotonic())


def _clear_login_failures(request: Request) -> None:
    _FAILED_LOGINS.pop(_client_key(request), None)


async def _audit_auth(
    runtime: Runtime,
    *,
    actor: str,
    action: str,
    outcome: str,
    summary: str,
    error_code: str | None = None,
    error_detail: str | None = None,
) -> None:
    """认证事件审计：失败不阻塞登录/登出，只留一条 warning。"""
    try:
        await runtime.store.append_audit(
            AuditEntry(
                actor=actor or "anonymous",
                action=action,
                outcome=outcome,
                summary=summary,
                error_code=error_code,
                error_detail=error_detail,
                tool=None,
            )
        )
    except Exception:
        logger.warning("写入认证审计失败：action=%s", action, exc_info=True)


def _login_error_code(status: int) -> str:
    if status == 403:
        return async_api.CODE_CSRF_EXPIRED
    if status == 429:
        return async_api.CODE_RATE_LIMITED
    return async_api.CODE_AUTH_FAILED


def register_auth_routes(
    server: FastMCP,
    runtime: Runtime,
    session_key: bytes,
    *,
    cookie_secure: str = "auto",
) -> None:
    @server.custom_route("/login", methods=["GET"])
    async def login_page(request: Request) -> HTMLResponse:
        notice = (
            "密码已修改，请重新登录"
            if request.query_params.get("flash") == "password_changed"
            else None
        )
        return render.render(
            "login.html",
            request=request,
            error=None,
            notice=notice,
            next_path=theme.safe_next(request.query_params.get("next", "/")),
        )

    @server.custom_route("/login", methods=["POST"])
    async def login_submit(request: Request) -> Response:
        form = await request.form()
        cookie = request.cookies.get(auth.CSRF_COOKIE, "")
        token = str(form.get("_csrf", ""))
        next_path = theme.safe_next(str(form.get("next", "/")))

        def _login_error(message: str, status: int) -> Response:
            if async_api.wants_json(request):
                return async_api.fail(
                    request, _login_error_code(status), message, status=status
                )
            return render.render(
                "login.html",
                request=request,
                error=message,
                notice=None,
                next_path=next_path,
                status_code=status,
            )

        if not cookie or not token or not hmac.compare_digest(cookie, token):
            await _audit_auth(
                runtime,
                actor=str(form.get("username", "")).strip()[:64] or "-",
                action="auth.login",
                outcome="failed",
                summary="csrf rejected",
                error_code="CSRF_EXPIRED",
            )
            return _login_error("请求已过期，请重试", 403)

        current = await settings_module.load(runtime.store)
        lockout_minutes = current.login_lockout_minutes
        if _login_limited(
            request,
            max_attempts=current.login_max_attempts,
            window_seconds=lockout_minutes * 60,
        ):
            await _audit_auth(
                runtime,
                actor=str(form.get("username", "")).strip()[:64] or "-",
                action="auth.login",
                outcome="failed",
                summary="password login",
                error_code="RATE_LIMITED",
                error_detail=f"locked for {lockout_minutes} min",
            )
            return _login_error(
                f"登录尝试次数过多，请 {lockout_minutes} 分钟后再试", 429
            )

        username = str(form.get("username", "")).strip()
        password = str(form.get("password", ""))
        user = await auth.authenticate(runtime.session_factory, username, password)
        if user is None:
            _record_login_failure(request)
            await _audit_auth(
                runtime,
                actor=username[:64] or "-",
                action="auth.login",
                outcome="failed",
                summary="password login",
                error_code="AUTH_FAILED",
            )
            return _login_error("用户名或密码错误", 401)

        _clear_login_failures(request)
        await _audit_auth(
            runtime,
            actor=user.username,
            action="auth.login",
            outcome="ok",
            summary="password login",
        )
        session = auth.create_session(user, session_key, current.session_ttl_minutes * 60)
        await auth.set_last_login(runtime.session_factory, user.id)
        landing = "/me?tab=password" if user.must_change_password else next_path
        if async_api.wants_json(request):
            response: Response = async_api.ok(
                request, data={"redirect": landing}
            )
        else:
            response = RedirectResponse(landing, status_code=303)
        response.set_cookie(
            auth.SESSION_COOKIE,
            session,
            max_age=current.session_ttl_minutes * 60,
            path="/",
            httponly=True,
            samesite="lax",
            secure=auth.cookie_secure_required(cookie_secure, request.url.scheme),
        )
        return response

    @server.custom_route("/logout", methods=["POST"])
    async def logout(request: Request) -> Response:
        user = auth.current_user()
        if user is not None:
            await _audit_auth(
                runtime,
                actor=user.username,
                action="auth.logout",
                outcome="ok",
                summary="logout",
            )
        response = RedirectResponse("/login", status_code=303)
        response.delete_cookie(auth.SESSION_COOKIE, path="/")
        return response
