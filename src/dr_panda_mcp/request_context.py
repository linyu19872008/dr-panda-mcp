"""每个 HTTP 请求的轻量上下文：请求号、来源、UA、Token 与认证方式。

日志与审计都从这里取值，保证同一个请求在两边使用完全相同的 ``request_id``。
本模块不依赖 auth / store / web，避免循环 import；CLI 或后台任务没有上下文时
读取到的是空 ``RequestMeta``。
"""

from __future__ import annotations

import ipaddress
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass, replace
from typing import Any

MAX_CLIENT_IP_LENGTH = 45
MAX_USER_AGENT_LENGTH = 256


@dataclass(frozen=True)
class RequestMeta:
    request_id: str = ""
    client_ip: str = ""
    client_ip_source: str = ""
    user_agent: str = ""
    method: str = ""
    path: str = ""
    token_id: int | None = None
    token_name: str = ""
    token_prefix: str = ""
    auth_method: str = ""


_current: ContextVar[RequestMeta | None] = ContextVar(
    "drpanda_request_meta", default=None
)


def current() -> RequestMeta:
    return _current.get() or RequestMeta()


def set_meta(meta: RequestMeta) -> Token[RequestMeta | None]:
    return _current.set(meta)


def reset_meta(token: Token[RequestMeta | None]) -> None:
    _current.reset(token)


@contextmanager
def use_meta(meta: RequestMeta) -> Iterator[None]:
    token = set_meta(meta)
    try:
        yield
    finally:
        reset_meta(token)


def update(**changes: Any) -> None:
    """在当前请求上下文上补字段；没有上下文时也安全（创建一个新的）。"""
    _current.set(replace(_current.get(), **changes))


def build_meta(
    scope: dict[str, Any],
    request_id: str,
    *,
    trusted_proxies: Iterable[str] = (),
) -> RequestMeta:
    client_ip, client_ip_source = client_ip_from_scope(scope, trusted_proxies)
    return RequestMeta(
        request_id=request_id,
        client_ip=client_ip,
        client_ip_source=client_ip_source,
        user_agent=user_agent_from_scope(scope),
        method=str(scope.get("method") or ""),
        path=str(scope.get("path") or ""),
    )


def client_ip_from_scope(
    scope: dict[str, Any], trusted_proxies: Iterable[str] = ()
) -> tuple[str, str]:
    """返回 (IP, 来源)。只有对端在可信代理列表内才信任 X-Forwarded-For。"""
    peer = _scope_client(scope)
    proxies = tuple(trusted_proxies)
    if peer and _is_trusted(peer, proxies):
        forwarded = _header(scope, b"x-forwarded-for")
        if forwarded:
            candidate = _first_untrusted(forwarded, proxies)
            if candidate:
                return candidate, "xff"
    return peer, "socket" if peer else ""


def user_agent_from_scope(scope: dict[str, Any]) -> str:
    raw = _header(scope, b"user-agent")
    if not raw:
        return ""
    cleaned = "".join(char for char in raw if char.isprintable()).strip()
    return cleaned[:MAX_USER_AGENT_LENGTH]


def _scope_client(scope: dict[str, Any]) -> str:
    client = scope.get("client")
    if not client:
        return ""
    host = client[0] if isinstance(client, (tuple, list)) and client else ""
    return _valid_ip(host)


def _header(scope: dict[str, Any], name: bytes) -> str:
    for raw_name, raw_value in scope.get("headers") or []:
        if bytes(raw_name).lower() != name:
            continue
        try:
            return bytes(raw_value).decode("latin-1").strip()
        except (TypeError, ValueError):
            return ""
    return ""


def _valid_ip(value: str) -> str:
    text = (value or "").strip().strip("[]")
    if not text:
        return ""
    try:
        return str(ipaddress.ip_address(text))
    except ValueError:
        return ""


def _is_trusted(ip: str, proxies: Iterable[str]) -> bool:
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return False
    for item in proxies:
        try:
            if address in ipaddress.ip_network(item, strict=False):
                return True
        except ValueError:
            continue
    return False


def _first_untrusted(forwarded: str, proxies: Iterable[str]) -> str:
    """XFF 可能是 "client, proxy1, proxy2"；从右往左找第一个非可信地址。"""
    parts = [part.strip() for part in forwarded.split(",") if part.strip()]
    for part in reversed(parts):
        candidate = _valid_ip(part)
        if not candidate:
            continue
        if _is_trusted(candidate, proxies):
            continue
        return candidate
    return ""
