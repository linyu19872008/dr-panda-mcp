from __future__ import annotations

from datetime import UTC, datetime

from dr_panda_mcp import auth, request_context
from dr_panda_mcp.runtime import Runtime
from dr_panda_mcp.store.protocol import AuditEntry
from dr_panda_mcp.tools.base import write_tool_audit

SINCE = datetime(2000, 1, 1, tzinfo=UTC)


async def test_append_audit_persists_context_columns(runtime: Runtime) -> None:
    meta = request_context.RequestMeta(
        request_id="ab12cd34",
        client_ip="10.0.0.8",
        user_agent="pytest-agent/1.0",
        token_id=7,
        token_prefix="abc123",
    )
    with request_context.use_meta(meta):
        await runtime.store.append_audit(
            AuditEntry(
                actor="admin",
                action="tool.call",
                target_name="gift-mysql",
                summary="mysql_query returned=1 elapsed_ms=4 error=- request=ab12cd34",
                outcome="ok",
                tool="mysql_query",
                returned=1,
                bytes=321,
                truncated=True,
            )
        )

    rows, _total = await runtime.store.list_audit(since=SINCE)
    row = rows[0]
    assert row.request_id == "ab12cd34"
    assert row.client_ip == "10.0.0.8"
    assert row.user_agent == "pytest-agent/1.0"
    assert row.token_id == 7
    assert row.returned == 1
    assert row.bytes == 321
    assert row.truncated is True


async def test_audit_filters_request_id_client_ip_and_tool(runtime: Runtime) -> None:
    with request_context.use_meta(
        request_context.RequestMeta(
            request_id="deadbeef", client_ip="10.0.0.8", user_agent="agent"
        )
    ):
        await runtime.store.append_audit(
            AuditEntry(
                actor="admin",
                action="tool.call",
                target_name="gift-mysql",
                summary="mysql_query returned=1 elapsed_ms=4 error=- request=deadbeef",
                outcome="ok",
                tool="mysql_query",
            )
        )
    # 旧行没有 request_id 列，只能从 summary 里找到。
    await runtime.store.append_audit(
        AuditEntry(
            actor="admin",
            action="tool.call",
            target_name="legacy-mysql",
            summary="mysql_query returned=0 elapsed_ms=1 error=- request=cafebabe",
            outcome="failed",
            tool="mysql_query",
            error_code="UPSTREAM_UNAVAILABLE",
        )
    )

    by_request, _ = await runtime.store.list_audit(since=SINCE, request_id="deadbeef")
    by_legacy, _ = await runtime.store.list_audit(since=SINCE, request_id="cafebabe")
    by_ip, _ = await runtime.store.list_audit(since=SINCE, client_ip="10.0.0.8")
    by_tool, _ = await runtime.store.list_audit(since=SINCE, tool="mysql_query")
    by_error, _ = await runtime.store.list_audit(
        since=SINCE, error_codes=("UPSTREAM_UNAVAILABLE",)
    )

    assert [row.target_name for row in by_request] == ["gift-mysql"]
    assert [row.target_name for row in by_legacy] == ["legacy-mysql"]
    assert [row.target_name for row in by_ip] == ["gift-mysql"]
    assert {row.target_name for row in by_tool} == {"gift-mysql", "legacy-mysql"}
    assert [row.target_name for row in by_error] == ["legacy-mysql"]


async def test_write_tool_audit_uses_request_context_and_token(runtime: Runtime) -> None:
    meta = request_context.RequestMeta(
        request_id="1234abcd",
        client_ip="10.0.0.9",
        user_agent="cursor/1.0",
    )
    client = auth.ClientIdentity(name="cursor", prefix="pref1234", id=9)
    with request_context.use_meta(meta), auth.use_actor("admin", client=client):
        await write_tool_audit(
            runtime,
            tool="mysql_query",
            name="gift-mysql",
            environment_key="default",
            params={"sql": "SELECT 1"},
            target=None,
            returned=1,
            started=0,
            error_code=None,
            response_bytes=2048,
            truncated=True,
        )

    rows, _total = await runtime.store.list_audit(since=SINCE)
    row = rows[0]
    assert row.request_id == "1234abcd"
    assert row.client_ip == "10.0.0.9"
    assert row.user_agent == "cursor/1.0"
    assert row.token_id == 9
    assert row.returned == 1
    assert row.bytes == 2048
    assert row.truncated is True
    assert "request=1234abcd" in (row.summary or "")


async def test_config_change_audit_gets_request_context(runtime: Runtime) -> None:
    with request_context.use_meta(
        request_context.RequestMeta(
            request_id="feedbeef", client_ip="10.0.0.10", user_agent="browser"
        )
    ):
        await runtime.store.create_environment("ctx-env", "上下文环境", "admin")

    rows, _total = await runtime.store.list_audit(since=SINCE)
    row = next(item for item in rows if item.action == "environment.create")
    assert row.request_id == "feedbeef"
    assert row.client_ip == "10.0.0.10"
    assert row.user_agent == "browser"
