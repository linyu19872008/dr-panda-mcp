from __future__ import annotations

from dr_panda_mcp.web.forms import TYPE_SPECS, initial_values


def test_nacos_and_jenkins_default_max_bytes_are_1mb() -> None:
    nacos = initial_values(TYPE_SPECS["nacos"], None, defaults={"max_bytes": 102_400})
    jenkins = initial_values(TYPE_SPECS["jenkins"], None, defaults={"max_bytes": 102_400})
    mysql = initial_values(TYPE_SPECS["mysql"], None, defaults={"max_bytes": 102_400})
    assert nacos["max_bytes"] == "1048576"
    assert jenkins["max_bytes"] == "1048576"
    assert mysql["max_bytes"] == "102400"


def test_max_bytes_ceiling_controls_form_range_and_validation() -> None:
    from dr_panda_mcp.web import forms

    rows = forms.common_rows(
        {"max_bytes": "1048576"},
        {},
        defaults={"max_bytes": 102400, "max_bytes_ceiling": 5_242_880},
    )
    max_bytes_row = next(row for row in rows if row["key"] == "max_bytes")
    assert max_bytes_row["high"] == 5_242_880
    assert "5242880" in max_bytes_row["help"]

    payload = {
        "type": "mysql",
        "name": "ceiling-test",
        "enabled": "on",
        "host": "127.0.0.1",
        "port": "3306",
        "user": "u",
        "default_db": "app",
        "secret_password": "pw",
        "timeout_s": "15",
        "max_rows": "100",
        "max_bytes": "5242880",
    }
    draft, errors, _values = forms.parse_form(
        payload,
        spec=forms.TYPE_SPECS["mysql"],
        mode="create",
        defaults={"max_bytes": 102400, "max_bytes_ceiling": 1_048_576},
        environments=[],
    )
    assert draft is None
    assert "max_bytes" in errors
    assert "1048576" in errors["max_bytes"]

    draft, errors, _values = forms.parse_form(
        payload,
        spec=forms.TYPE_SPECS["mysql"],
        mode="create",
        defaults={"max_bytes": 102400, "max_bytes_ceiling": 5_242_880},
        environments=[],
    )
    assert errors.get("max_bytes") is None
    assert draft is not None
    assert draft.options["max_bytes"] == 5_242_880


def test_redis_allowed_dbs_are_parsed_and_validated() -> None:
    from dr_panda_mcp.web import forms

    payload = {
        "type": "redis",
        "name": "redis-scope",
        "enabled": "on",
        "host": "127.0.0.1",
        "port": "6379",
        "db": "7",
        "allowed_dbs": "0\n7\n7",
        "protocol": "2",
        "key_prefix": "pay:",
    }
    draft, errors, _values = forms.parse_form(
        payload,
        spec=forms.TYPE_SPECS["redis"],
        mode="create",
        environments=[],
    )
    assert not errors
    assert draft is not None
    assert draft.options["db"] == 7
    assert draft.options["allowed_dbs"] == [0, 7]

    bad, bad_errors, _values = forms.parse_form(
        {**payload, "allowed_dbs": "0\nnot-a-db"},
        spec=forms.TYPE_SPECS["redis"],
        mode="create",
        environments=[],
    )
    assert bad is None
    assert "allowed_dbs" in bad_errors
