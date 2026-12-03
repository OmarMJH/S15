"""3.1: transacciones del portafolio

Revision ID: c3d1f0a7b942
Revises: 6d079f4bfac8
Create Date: 2026-12-03 07:20:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c3d1f0a7b942"
down_revision: str | None = "6d079f4bfac8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "portfolio_transactions",
        sa.Column("id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("type", sa.String(length=16), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("instrument_id", sa.Integer(), nullable=True),
        sa.Column("quantity", sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column("price", sa.Numeric(precision=20, scale=6), nullable=True),
        sa.Column("fees", sa.Numeric(precision=20, scale=6), nullable=False),
        sa.Column("amount", sa.Numeric(precision=20, scale=6), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "type IN ('buy', 'sell', 'dividend', 'deposit', 'withdrawal')",
            name=op.f("ck_portfolio_transactions_type"),
        ),
        sa.CheckConstraint(
            "CASE WHEN type IN ('buy', 'sell') THEN instrument_id IS NOT NULL AND quantity > 0 "
            "AND price >= 0 AND quantity IS NOT NULL AND price IS NOT NULL AND amount IS NULL "
            "ELSE quantity IS NULL AND price IS NULL AND fees = 0 AND amount IS NOT NULL "
            "AND amount >= 0 AND (instrument_id IS NOT NULL) = (type = 'dividend') END",
            name=op.f("ck_portfolio_transactions_fields"),
        ),
        sa.CheckConstraint("fees >= 0", name=op.f("ck_portfolio_transactions_fees")),
        sa.ForeignKeyConstraint(
            ["instrument_id"],
            ["instruments.id"],
            name=op.f("fk_portfolio_transactions_instrument_id_instruments"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_portfolio_transactions")),
    )
    op.create_index("ix_portfolio_transactions_date", "portfolio_transactions", ["date"])
    op.create_index(
        op.f("ix_portfolio_transactions_instrument_id"), "portfolio_transactions", ["instrument_id"]
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_portfolio_transactions_instrument_id"), table_name="portfolio_transactions"
    )
    op.drop_index("ix_portfolio_transactions_date", table_name="portfolio_transactions")
    op.drop_table("portfolio_transactions")
