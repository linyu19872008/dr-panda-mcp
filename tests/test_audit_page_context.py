from __future__ import annotations

import httpx
from httpx import ASGITransport

from dr_panda_mcp.runtime import Runtime
from dr_panda_mcp.server import create_app
from dr_panda_mcp.store.protocol import AuditEntry

BASE = "http://test"


def _client(runtime: Runtime, locale: str = "zh-Hans") -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=ASGITransport(app=create_app(runtime.config, runtime, auth_required=False)),
        base_url=BASE,
        cookies={"drpanda_lang": locale},
    )


async def test_audit_page_shows_context_and_blocks(runtime: Runtime) -> None:
    await runtime.store.append_audit(
        AuditEntry(
            actor="admin",
            action="tool.call",
            target_name="gift-mysql",
            summary=(
                "client=cursor prefix=pref1234 mysql_query env=default "
                "target=gift-mysql params={\"sql\": \"SELECT 1\"} "
                "returned=1 elapsed_ms=4 error=DANGEROUS_OPERATION request=ab12cd34"
            ),
            environment_key="default",
            outcome="failed",
            error_code="DANGEROUS_OPERATION",
            error_detail="sort/group without WHERE",
            client_ip="10.0.0.8",
            user_agent="cursor/1.0",
            token_id=7,
            returned=1,
            request_id="ab12cd34",
            bytes=2048,
            truncated=True,
        )
    )

    async with _client(runtime) as client:
        page = await client.get("/audit")
        filtered = await client.get("/audit", params={"request_id": "ab12cd34"})
        none = await client.get("/audit", params={"request_id": "ffffffff"})
        english = await client.get("/audit", cookies={"drpanda_lang": "en"})

    assert page.status_code == 200
    assert "10.0.0.8" in page.text
    assert "已拦截" in page.text
    assert "#7" in page.text
    assert "pref1234" in page.text
    assert "查看同请求事件" in page.text
    assert "复制请求号" in page.text
    assert "ab12cd34" in filtered.text
    assert "gift-mysql" in filtered.text
    assert "gift-mysql" not in none.text
    assert "Blocked" in english.text
    assert "View events for this request" in english.text
    assert "Source IP" in english.text
