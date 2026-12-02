from __future__ import annotations

from dr_panda_mcp.web import views
from tests.fakes import make_target


def test_redis_scope_shows_default_and_switchable_dbs() -> None:
    target = make_target(
        type_="redis",
        options={
            "host": "127.0.0.1",
            "port": 6379,
            "db": 7,
            "allowed_dbs": [0, 7],
            "key_prefix": "pay:",
        },
    )

    source, params = views._scope(target)
    assert source == "DB {db} · {count} 个可切换 DB"
    assert params == {"db": 7, "count": 1}

    details = {item.label: item.values for item in views.scope_details(target)}
    assert details["默认 DB"] == ("7",)
    assert details["可切换 DB"] == ("0",)


async def test_redis_target_form_renders_allowed_dbs(runtime) -> None:
    import httpx
    from httpx import ASGITransport

    from dr_panda_mcp.server import create_app

    app = create_app(runtime.config, runtime, auth_required=False)
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"drpanda_lang": "en"},
    ) as client:
        page = await client.get("/targets/new?type=redis")

    assert page.status_code == 200
    assert 'name="allowed_dbs"' in page.text
    assert "Switchable DBs" in page.text
