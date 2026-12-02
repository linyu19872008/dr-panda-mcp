"""query limits: system response-byte ceiling and CLS request span.

Revision ID: 0017_query_limits
Revises: 0016_audit_context
"""

from __future__ import annotations

from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision = "0017_query_limits"
down_revision = "0016_audit_context"
branch_labels = None
depends_on = None

SETTINGS = [
    {
        "key": "target_max_bytes_ceiling",
        "value": "1048576",
        "value_type": "int",
        "group_key": "target_defaults",
        "group_title": "新建目标默认值",
        "label": "单次响应上限（系统）",
        "description": "目标 max_bytes 不能超过该值；调大前评估内存与单次响应体积。",
        "default_value": "1048576",
        "min_value": 4096,
        "max_value": 10485760,
        "unit": "字节",
        "effect": "下一次保存目标",
        "editable": True,
        "requires_restart": False,
        "sort_order": 35,
    },
    {
        "key": "cls_max_request_minutes",
        "value": "2880",
        "value_type": "int",
        "group_key": "runtime",
        "group_title": "并发与审计",
        "label": "CLS 单次查询最大跨度",
        "description": "允许 from/to 的最大跨度；单窗口仍受 target.max_window_minutes 限制，超出会自动拆分。",
        "default_value": "2880",
        "min_value": 60,
        "max_value": 10080,
        "unit": "分钟",
        "effect": "下一次工具调用",
        "editable": True,
        "requires_restart": False,
        "sort_order": 180,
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
