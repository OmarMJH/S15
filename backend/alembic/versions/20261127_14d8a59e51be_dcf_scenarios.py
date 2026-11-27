"""2.4: escenarios guardados de la valoración

Revision ID: 14d8a59e51be
Revises: 90fc5104ac1d
Create Date: 2026-11-27 06:10:35.188399
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "14d8a59e51be"
down_revision: str | None = "90fc5104ac1d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "dcf_scenarios",
        sa.Column("id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("instrument_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("assumptions", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["instrument_id"],
            ["instruments.id"],
            name=op.f("fk_dcf_scenarios_instrument_id_instruments"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dcf_scenarios")),
        sa.UniqueConstraint("instrument_id", "name", name="uq_dcf_scenarios_instrument_name"),
    )
    op.create_index(
        op.f("ix_dcf_scenarios_instrument_id"), "dcf_scenarios", ["instrument_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_dcf_scenarios_instrument_id"), table_name="dcf_scenarios")
    op.drop_table("dcf_scenarios")
