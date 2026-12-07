"""3.4: sentimiento de los titulares de noticias

Revision ID: 9b3e5d2a7c41
Revises: 4e7a2c9d1b80
Create Date: 2026-12-07 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "9b3e5d2a7c41"
down_revision: str | None = "4e7a2c9d1b80"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("news", sa.Column("sentiment", sa.String(length=8), nullable=True))
    op.add_column("news", sa.Column("sentiment_score", sa.Double(), nullable=True))
    op.add_column("news", sa.Column("sentiment_model", sa.String(length=64), nullable=True))
    op.create_check_constraint(
        op.f("ck_news_sentiment"), "news", "sentiment IN ('positiva', 'neutral', 'negativa')"
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_news_sentiment"), "news", type_="check")
    op.drop_column("news", "sentiment_model")
    op.drop_column("news", "sentiment_score")
    op.drop_column("news", "sentiment")
