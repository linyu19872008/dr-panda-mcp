"""只读审计页：按时间、动作、环境和对象查看已经发生的操作。"""

from __future__ import annotations

import json
import math
import re
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import HTMLResponse

from dr_panda_mcp import auth, errors
from dr_panda_mcp.runtime import Runtime
from dr_panda_mcp.web import render

PAGE_SIZE = 50
RANGES = (
    ("24h", "近 24 小时", timedelta(hours=24)),
    ("7d", "近 7 天", timedelta(days=7)),
    ("30d", "近 30 天", timedelta(days=30)),
    ("90d", "近 90 天", timedelta(days=90)),
)
ACTIONS = (
    ("environment.create", "新建环境"),
    ("environment.update", "修改环境"),
    ("environment.enable", "启用环境"),
    ("environment.disable", "停用环境"),
    ("environment.delete", "删除环境"),
    ("target.create", "新建目标"),
    ("target.update", "修改目标"),
    ("target.enable", "启用目标"),
    ("target.disable", "停用目标"),
    ("target.delete", "删除目标"),
    ("target.test", "测试连接"),
    ("target.probe", "测试草稿连接"),
    ("tool.call", "工具调用"),
    ("auth.login", "登录"),
    ("auth.logout", "退出登录"),
    ("auth.token_failed", "Token 认证失败"),
    ("settings.update", "修改配置"),
    ("user.mcp_token_create", "生成 Token"),
    ("user.mcp_token_delete", "删除 Token"),
    ("user.password_change", "修改密码"),
    ("user.create", "创建用户"),
    ("user.disable", "停用用户"),
    ("user.enable", "启用用户"),
    ("user.password_reset", "重置密码"),
)
ANALYST_ACTIONS = (
    ("tool.call", "工具调用"),
    ("auth.login", "登录"),
    ("auth.logout", "退出登录"),
    ("user.mcp_token_create", "生成 Token"),
    ("user.mcp_token_delete", "删除 Token"),
    ("user.password_change", "修改密码"),
)
_ANALYST_ACTION_CODES = frozenset(code for code, _label in ANALYST_ACTIONS)
_ACTION_LABELS = dict(ACTIONS)


def action_label(code: str) -> str:
    return _ACTION_LABELS.get(code, code)


_RANGE_KEYS = {key: delta for key, _label, delta in RANGES}
_OUTCOMES = frozenset({"ok", "failed"})
_SECURITY_CODES = frozenset(
    {
        errors.DANGEROUS_OPERATION,
        errors.GUARD_REJECTED,
        errors.SCOPE_DENIED,
        "TOKEN_INVALID",
        "TOKEN_EXPIRED",
        "RATE_LIMITED",
    }
)
# 与 tools.base.build_tool_summary 的格式对应。params 用非贪婪匹配，
# 这样末尾的 params_truncated=1 不会被吞进参数正文；env 在早期版本里没有，做成可选。
_TOOL_SUMMARY = re.compile(
    r"^(?:client=(?P<client>.*?) prefix=(?P<prefix>\S+) )?"
    r"(?P<tool>\S+) (?:env=(?P<env>\S+) )?target=(?P<target>\S+) params=(?P<params>.*?)"
    r"(?: params_truncated=(?P<params_truncated>1))?"
    r" returned=(?P<returned>\d+) elapsed_ms=(?P<elapsed>\d+) error=(?P<error>\S+)"
    r"(?: request=(?P<request>[0-9a-f]{8}))?\s*$",
    re.DOTALL,
)


def _clean(value: str, limit: int) -> str:
    return value.strip()[:limit]


def _field_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    return json.dumps(value, ensure_ascii=False)


def _blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    return value == [] or value == {}


def describe_summary(action: str, summary: str) -> dict[str, Any]:
    """把审计摘要拆成列表预览和弹层字段。解析失败时保留原文。"""
    text = summary or ""
    if action == "tool.call":
        parsed = _describe_tool_summary(text)
        if parsed is not None:
            return parsed
    return {"kind": "plain", "preview": text, "truncated": len(text) >= 1024}


def result_state(
    action: str, detail: dict[str, Any], summary: str
) -> tuple[str | None, str]:
    """列表「结果」列用：返回 (``ok`` / ``failed`` / ``None``, 失败原因)。

    优先用摘要解析结果；旧格式或解析失败时返回 ``None``，由调用方回退到
    已落库的 ``outcome``。
    """
    if detail.get("kind") == "tool":
        if detail.get("ok"):
            return "ok", ""
        return "failed", str(detail.get("error") or "")
    if action == "target.test":
        text = (summary or "").strip()
        if text == "ok":
            return "ok", ""
        if text.startswith("failed:"):
            return "failed", text[len("failed:") :].strip()
        if text.startswith("failed"):
            return "failed", text
    return None, ""


def _describe_tool_summary(summary: str) -> dict[str, Any] | None:
    match = _TOOL_SUMMARY.match(summary)
    if match is None:
        return None
    client = match.group("client")
    prefix = match.group("prefix")
    error = match.group("error")
    params = _describe_params(match.group("params"), bool(match.group("params_truncated")))
    hint = params["params_sql"] or next(
        (value for _key, value in params["params_fields"] if value), ""
    )
    preview_parts = [match.group("tool")]
    if hint:
        preview_parts.append(hint)
    ok = error in {"", "-"}
    if not ok:
        preview_parts.append(error)
    return {
        "kind": "tool",
        "preview": " · ".join(preview_parts),
        "tool": match.group("tool"),
        "client": client if client and client != "-" else "",
        "prefix": prefix if prefix and prefix != "-" else "",
        "returned": match.group("returned"),
        "elapsed_ms": match.group("elapsed"),
        "error": error,
        "ok": ok,
        "request": match.group("request") or "",
        **params,
    }


def _describe_params(raw: str, marked: bool) -> dict[str, Any]:
    empty = {
        "params_sql": "",
        "params_fields": [],
        "params_pretty": "",
        "params_raw": "",
        "params_truncated": marked,
    }
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return {**empty, "params_raw": raw, "params_truncated": True}
    if not isinstance(payload, dict):
        return {
            **empty,
            "params_pretty": json.dumps(payload, ensure_ascii=False, indent=2),
        }
    sql = payload.get("sql")
    params_sql = sql if isinstance(sql, str) else ""
    fields: list[tuple[str, str]] = []
    for key, value in payload.items():
        if key == "sql" or _blank(value):
            continue
        fields.append((key, _field_text(value)))
    return {
        **empty,
        "params_sql": params_sql,
        "params_fields": fields,
    }


def _href(
    *,
    range_key: str,
    action: str,
    env: str,
    q: str,
    outcome: str = "",
    request_id: str = "",
    client_ip: str = "",
    tool: str = "",
    error_group: str = "",
    page: int | None = None,
) -> str:
    params: list[tuple[str, str]] = []
    if range_key != "24h":
        params.append(("range", range_key))
    if action:
        params.append(("action", action))
    if env:
        params.append(("env", env))
    if q:
        params.append(("q", q))
    if outcome:
        params.append(("outcome", outcome))
    if request_id:
        params.append(("request_id", request_id))
    if client_ip:
        params.append(("client_ip", client_ip))
    if tool:
        params.append(("tool", tool))
    if error_group:
        params.append(("error_group", error_group))
    if page and page > 1:
        params.append(("page", str(page)))
    if not params:
        return "/audit"
    return "/audit?" + urlencode(params)


def _request_from_summary(summary: str) -> str:
    match = re.search(r"\brequest=([0-9a-f]{4,16})\b", summary)
    return match.group(1) if match else ""


def _prefix_from_summary(summary: str) -> str:
    match = re.search(r"\bprefix=(\S+)", summary)
    return match.group(1) if match else ""


def _token_label(token_id: int | None, prefix: str) -> str:
    if token_id is not None and prefix:
        return f"#{token_id} · {prefix}"
    if token_id is not None:
        return f"#{token_id}"
    return prefix


def register_audit_routes(server: FastMCP, runtime: Runtime) -> None:
    @server.custom_route("/audit", methods=["GET"])
    async def audit_page(request: Request) -> HTMLResponse:
        params = request.query_params
        range_key = params.get("range", "24h")
        if range_key not in _RANGE_KEYS:
            range_key = "24h"
        user = auth.current_user()
        analyst = user is not None and user.role == auth.ROLE_ANALYST
        if analyst:
            raw_action = params.get("action")
            action = "tool.call" if raw_action is None else _clean(raw_action, 32)
            if action not in _ANALYST_ACTION_CODES and action != "all":
                action = "tool.call"
            menu = ANALYST_ACTIONS
            actor = user.username if user is not None else None
            all_value = "all"
            subtitle = "这里只显示你自己的操作。"
        else:
            action = _clean(params.get("action", ""), 32)
            if action not in _ACTION_LABELS:
                action = ""
            menu = ACTIONS
            actor = None
            all_value = ""
            subtitle = "查看已经发生的操作。"
        env = _clean(params.get("env", ""), 64)
        q = _clean(params.get("q", ""), 64)
        outcome = params.get("outcome", "")
        if outcome not in _OUTCOMES:
            outcome = ""
        request_id = _clean(params.get("request_id", ""), 16)
        client_ip = _clean(params.get("client_ip", ""), 45)
        tool = _clean(params.get("tool", ""), 64)
        error_group = params.get("error_group", "")
        security_only = error_group == "security"
        error_codes = _SECURITY_CODES if security_only else None
        try:
            page = int(params.get("page", "1"))
        except ValueError:
            page = 1
        page = max(page, 1)
        since = datetime.now(UTC) - _RANGE_KEYS[range_key]
        store_action = None if action in {"", "all"} else action
        action_in = tuple(_ANALYST_ACTION_CODES) if analyst and store_action is None else None

        async def _load(page_no: int):
            return await runtime.store.list_audit(
                since=since,
                action=store_action,
                actions=action_in,
                environment_key=env or None,
                target_name=q or None,
                actor=actor,
                outcome=outcome or None,
                request_id=request_id or None,
                client_ip=client_ip or None,
                tool=tool or None,
                error_codes=error_codes,
                offset=(page_no - 1) * PAGE_SIZE,
                limit=PAGE_SIZE,
            )

        rows, total = await _load(page)
        pages = max(1, math.ceil(total / PAGE_SIZE))
        if page > pages:
            page = pages
            rows, total = await _load(page)
        environments = await runtime.store.list_environments()
        titles = {item.key: item.title for item in environments}
        view_rows = []
        for row in rows:
            summary = row.summary or ""
            detail = describe_summary(row.action, summary)
            result, result_error = result_state(row.action, detail, summary)
            # 旧行没有 outcome，按摘要解析兜底；新行直接信任落库结果。
            if row.outcome in _OUTCOMES:
                result = row.outcome
            request_value = (
                row.request_id or detail.get("request") or _request_from_summary(summary)
            )
            returned_value = (
                row.returned if row.returned is not None else detail.get("returned")
            )
            detail_error = detail.get("error") or ""
            error_code = row.error_code or (
                detail_error if detail_error not in {"", "-"} else ""
            )
            token_prefix = detail.get("prefix") or _prefix_from_summary(summary)
            view_rows.append(
                {
                    "at": row.created_at,
                    "actor": row.actor,
                    "action_label": _ACTION_LABELS.get(row.action, row.action),
                    "environment_key": row.environment_key,
                    "environment_title": titles.get(row.environment_key or ""),
                    "target_name": row.target_name,
                    "summary": summary,
                    "detail": detail,
                    "result": result,
                    "result_error": result_error,
                    "error_detail": row.error_detail,
                    "client_ip": row.client_ip or "",
                    "user_agent": row.user_agent or "",
                    "token_id": row.token_id,
                    "token_label": _token_label(row.token_id, token_prefix),
                    "request_id": request_value,
                    "returned": returned_value,
                    "elapsed_ms": (
                        row.elapsed_ms
                        if row.elapsed_ms is not None
                        else detail.get("elapsed_ms")
                    ),
                    "bytes": row.bytes,
                    "truncated": row.truncated,
                    "error_code": error_code,
                    "security_blocked": error_code in _SECURITY_CODES,
                }
            )
        default_action = "tool.call" if analyst else ""
        filtered = (
            range_key != "24h"
            or bool(env or q or outcome or request_id or client_ip or tool or security_only)
            or action != default_action
        )
        response = render.render(
            "audit.html",
            request=request,
            rows=view_rows,
            subtitle=subtitle,
            all_value=all_value,
            total=total,
            page=page,
            pages=pages,
            range_key=range_key,
            ranges=[
                {
                    "key": key,
                    "label": label,
                    "active": key == range_key,
                    "href": _href(
                        range_key=key,
                        action=action,
                        env=env,
                        q=q,
                        outcome=outcome,
                        request_id=request_id,
                        client_ip=client_ip,
                        tool=tool,
                        error_group=error_group,
                    ),
                }
                for key, label, _delta in RANGES
            ],
            actions=menu,
            action=action,
            environments=environments,
            env=env,
            q=q,
            outcome=outcome,
            request_id=request_id,
            client_ip=client_ip,
            tool=tool,
            error_group=error_group,
            security_only=security_only,
            filtered=filtered,
            prev_href=_href(
                range_key=range_key,
                action=action,
                env=env,
                q=q,
                outcome=outcome,
                request_id=request_id,
                client_ip=client_ip,
                tool=tool,
                error_group=error_group,
                page=page - 1,
            ),
            next_href=_href(
                range_key=range_key,
                action=action,
                env=env,
                q=q,
                outcome=outcome,
                request_id=request_id,
                client_ip=client_ip,
                tool=tool,
                error_group=error_group,
                page=page + 1,
            ),
        )
        response.headers["Cache-Control"] = "no-store"
        return response
