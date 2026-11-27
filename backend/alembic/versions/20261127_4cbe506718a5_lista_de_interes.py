"""2.1: lista de interés, etiquetas, solicitudes de "Actualizar ahora" y snapshot diario

Revision ID: 4cbe506718a5
Revises: a2a2d98b851d
Create Date: 2026-11-27 05:15:47.199915
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "4cbe506718a5"
down_revision: str | None = "a2a2d98b851d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "job_requests",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("job", sa.String(length=64), nullable=False),
        sa.Column("params", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("picked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("done_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_job_requests")),
    )
    op.create_table(
        "tags",
        sa.Column("id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("name", sa.String(length=32), nullable=False),
        sa.Column("color", sa.SmallInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("color BETWEEN 1 AND 6", name=op.f("ck_tags_color")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tags")),
        sa.UniqueConstraint("name", name=op.f("uq_tags_name")),
    )
    op.create_table(
        "metrics_snapshot",
        sa.Column("instrument_id", sa.Integer(), nullable=False),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("metrics", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "loaded_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["instrument_id"],
            ["instruments.id"],
            name=op.f("fk_metrics_snapshot_instrument_id_instruments"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("instrument_id", "as_of", name=op.f("pk_metrics_snapshot")),
    )
    op.create_table(
        "watchlist_items",
        sa.Column("instrument_id", sa.Integer(), nullable=False),
        sa.Column(
            "added_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["instrument_id"],
            ["instruments.id"],
            name=op.f("fk_watchlist_items_instrument_id_instruments"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("instrument_id", name=op.f("pk_watchlist_items")),
    )
    op.create_table(
        "watchlist_item_tags",
        sa.Column("instrument_id", sa.Integer(), nullable=False),
        sa.Column("tag_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["instrument_id"],
            ["watchlist_items.instrument_id"],
            name=op.f("fk_watchlist_item_tags_instrument_id_watchlist_items"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tag_id"],
            ["tags.id"],
            name=op.f("fk_watchlist_item_tags_tag_id_tags"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("instrument_id", "tag_id", name=op.f("pk_watchlist_item_tags")),
    )
    op.add_column("job_runs", sa.Column("request_id", sa.BigInteger(), nullable=True))
    op.create_index(op.f("ix_job_runs_request_id"), "job_runs", ["request_id"], unique=False)
    op.create_foreign_key(
        op.f("fk_job_runs_request_id_job_requests"),
        "job_runs",
        "job_requests",
        ["request_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("fk_job_runs_request_id_job_requests"), "job_runs", type_="foreignkey")
    op.drop_index(op.f("ix_job_runs_request_id"), table_name="job_runs")
    op.drop_column("job_runs", "request_id")
    op.drop_table("watchlist_item_tags")
    op.drop_table("watchlist_items")
    op.drop_table("metrics_snapshot")
    op.drop_table("tags")
    op.drop_table("job_requests")
