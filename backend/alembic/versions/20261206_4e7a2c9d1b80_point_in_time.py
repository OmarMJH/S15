"""3.3: fundamentales point-in-time (uno por fecha de filing)

Revision ID: 4e7a2c9d1b80
Revises: 60b5fbb6c29e
Create Date: 2026-12-06 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "4e7a2c9d1b80"
down_revision: str | None = "60b5fbb6c29e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "fundamentals_pit",
        sa.Column("instrument_id", sa.Integer(), nullable=False),
        sa.Column("filed", sa.Date(), nullable=False),
        sa.Column("version", sa.String(length=80), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=True),
        sa.Column("state", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "loaded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["instrument_id"],
            ["instruments.id"],
            name=op.f("fk_fundamentals_pit_instrument_id_instruments"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("instrument_id", "filed", name=op.f("pk_fundamentals_pit")),
    )


def downgrade() -> None:
    op.drop_table("fundamentals_pit")
