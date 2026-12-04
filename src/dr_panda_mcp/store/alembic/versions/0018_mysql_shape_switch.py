"""MySQL 形状闸门临时开关（ADR 0001）。

Revision ID: 0018_mysql_shape_switch
Revises: 0017_query_limits

新增 mysql_relax_unbounded_shape：0 保持收紧（默认），1 放开无 WHERE 的排序 /
去重 / 聚合，改由会话 max_execution_time、sql_select_limit 与并发上限兜底。
迁移只插入默认值，不改变既有行为。
"""

from __future__ import annotations

from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision = "0018_mysql_shape_switch"
down_revision = "0017_query_limits"
branch_labels = None
depends_on = None

SETTINGS = [
    {
        "key": "mysql_relax_unbounded_shape",
        "value": "0",
        "value_type": "int",
        "group_key": "runtime",
        "group_title": "并发与审计",
        "label": "MySQL 放开无界排序/聚合",
        "description": (
            "0=保持收紧（默认）：无 WHERE 的 ORDER BY / GROUP BY / DISTINCT / 聚合仍被拒绝；"
            "1=放开，改由会话 max_execution_time、sql_select_limit 与每 target 并发上限兜底。"
            "每次切换都会写入配置审计，记录操作人。"
        ),
        "default_value": "0",
        "min_value": 0,
        "max_value": 1,
        "unit": "开关",
        "effect": "下一次 MySQL 调用",
        "editable": True,
        "requires_restart": False,
        "sort_order": 175,
    },
]


def upgrade() -> None:
    connection = op.get_bind()
    now = datetime.now(UTC)
    table = sa.table(
        "settings",
        sa.column("key", sa.String),
        sa.column("value", sa.String),
        sa.column("value_type", sa.String),
        sa.column("group_key", sa.String),
        sa.column("group_title", sa.String),
        sa.column("label", sa.String),
        sa.column("description", sa.Text),
        sa.column("default_value", sa.String),
        sa.column("min_value", sa.BigInteger),
        sa.column("max_value", sa.BigInteger),
        sa.column("unit", sa.String),
        sa.column("effect", sa.String),
        sa.column("editable", sa.Boolean),
        sa.column("requires_restart", sa.Boolean),
        sa.column("sort_order", sa.BigInteger),
        sa.column("updated_at", sa.DateTime(timezone=True)),
        sa.column("updated_by", sa.String),
    )
    for setting in SETTINGS:
        exists = connection.execute(
            sa.select(table.c.key).where(table.c.key == setting["key"])
        ).first()
        if exists is None:
            connection.execute(
                table.insert().values(**setting, updated_at=now, updated_by="system")
            )


def downgrade() -> None:
    table = sa.table("settings", sa.column("key", sa.String))
    op.execute(
        table.delete().where(
            table.c.key.in_([setting["key"] for setting in SETTINGS])
        )
    )
