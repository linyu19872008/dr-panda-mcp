"""audit: add request context and result-size columns.

Revision ID: 0016_audit_context
Revises: 0015_audit_tool_columns

The columns are additive and nullable so existing audit rows remain readable.
``request_id`` and ``returned`` are also present in the legacy ``summary`` text;
the page keeps a fallback parser for rows written before this migration.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0016_audit_context"
down_revision = "0015_audit_tool_columns"
branch_labels = None
depends_on = None

_COLUMNS = (
    ("client_ip", sa.String(45)),
    ("user_agent", sa.String(256)),
    ("token_id", sa.BigInteger()),
    ("returned", sa.BigInteger()),
    ("request_id", sa.String(16)),
    ("bytes", sa.BigInteger()),
    ("truncated", sa.Boolean()),
)

_INDEXES = (
    ("ix_audit_request_id", ("request_id",)),
    ("ix_audit_client_ip_created_at", ("client_ip", "created_at")),
    ("ix_audit_actor_created_at", ("actor", "created_at")),
)


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    columns = {column["name"] for column in inspector.get_columns("audit")}
    for name, column_type in _COLUMNS:
        if name not in columns:
            op.add_column("audit", sa.Column(name, column_type, nullable=True))

    inspector = sa.inspect(op.get_bind())
    indexes = {index["name"] for index in inspector.get_indexes("audit")}
    for name, columns_in_index in _INDEXES:
        if name not in indexes:
            op.create_index(name, "audit", list(columns_in_index))


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    indexes = {index["name"] for index in inspector.get_indexes("audit")}
    for name, _columns_in_index in _INDEXES:
        if name in indexes:
            op.drop_index(name, table_name="audit")

    inspector = sa.inspect(op.get_bind())
    columns = {column["name"] for column in inspector.get_columns("audit")}
    for name, _column_type in reversed(_COLUMNS):
        if name in columns:
            op.drop_column("audit", name)
