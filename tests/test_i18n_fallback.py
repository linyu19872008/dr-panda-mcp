from __future__ import annotations

import httpx
import pytest
from httpx import ASGITransport

from dr_panda_mcp.runtime import Runtime
from dr_panda_mcp.server import create_app
from dr_panda_mcp.store.protocol import SecretPatch, TargetDraft
from dr_panda_mcp.web import i18n


def test_all_label_has_english_translation() -> None:
    with i18n.use_locale("en"):
        assert i18n.t("全部") == "All"


def test_missing_translation_falls_back_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DR_PANDA_I18N_STRICT", raising=False)
    with i18n.use_locale("en"):
        assert i18n.t("这是一个不存在的翻译") == "这是一个不存在的翻译"


def test_missing_translation_raises_in_strict_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DR_PANDA_I18N_STRICT", "1")
    with i18n.use_locale("en"), pytest.raises(KeyError):
        i18n.t("这是一个不存在的翻译")


async def test_targets_page_renders_in_english(runtime: Runtime) -> None:
    await runtime.store.create(
        TargetDraft(
            name="en-mysql",
            type="mysql",
            enabled=True,
            options={
                "host": "10.1.1.1",
                "user": "root",
                "default_db": "live",
                "allowed_dbs": ["live"],
            },
            secret_patch=SecretPatch(set={"password": "secret"}),
            environment_key="default",
        ),
        "admin",
    )
    app = create_app(runtime.config, runtime, auth_required=False)
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"drpanda_lang": "en"},
    ) as client:
        page = await client.get("/targets")

    assert page.status_code == 200
    assert "All" in page.text
    assert "missing English translation" not in page.text
