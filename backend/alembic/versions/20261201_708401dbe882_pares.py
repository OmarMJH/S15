"""2.5: pares de cada empresa (del proveedor o manuales)

Revision ID: 708401dbe882
Revises: 6d4800209797
Create Date: 2026-12-01 07:20:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "708401dbe882"
down_revision: str | None = "6d4800209797"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "peers",
        sa.Column("instrument_id", sa.Integer(), nullable=False),
        sa.Column("peer_symbol", sa.String(length=16), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column(
            "loaded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["instrument_id"],
            ["instruments.id"],
            name=op.f("fk_peers_instrument_id_instruments"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("instrument_id", "peer_symbol", name=op.f("pk_peers")),
    )


def downgrade() -> None:
    op.drop_table("peers")
