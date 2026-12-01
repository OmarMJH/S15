"""Versión de la normalización en el perfil (renormalización automática)

Revision ID: 6d4800209797
Revises: 14d8a59e51be
Create Date: 2026-12-01 06:30:22.560029
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "6d4800209797"
down_revision: str | None = "14d8a59e51be"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Nula en los perfiles existentes: se renormalizan solos la próxima vez que se usen.
    op.add_column(
        "company_profiles",
        sa.Column("normalization_version", sa.String(length=16), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("company_profiles", "normalization_version")
