"""archivos: fecha de modificación del archivo en disco

Permite recalcular el hash solo cuando cambian el tamaño o la fecha de modificación.

Revision ID: a7b8c9d0e1f2
Revises: d1e2f3a4b5c6
Create Date: 2026-12-17 23:30:00
"""

import sqlalchemy as sa
from alembic import op

revision = "a7b8c9d0e1f2"
down_revision = "d1e2f3a4b5c6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "archivos",
        sa.Column("fecha_modificacion", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("archivos", "fecha_modificacion")
