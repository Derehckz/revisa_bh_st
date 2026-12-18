"""quitar índices redundantes de periodo_id

``ix_boletas_periodo_id`` e ``ix_envios_email_periodo_id`` quedan cubiertos por los
índices compuestos ``(periodo_id, id)`` de cada tabla.

Revision ID: b8c9d0e1f2a3
Revises: a7b8c9d0e1f2
Create Date: 2026-12-17 23:45:00
"""

from alembic import op

revision = "b8c9d0e1f2a3"
down_revision = "a7b8c9d0e1f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_index("ix_boletas_periodo_id", table_name="boletas", if_exists=True)
    op.drop_index("ix_envios_email_periodo_id", table_name="envios_email", if_exists=True)


def downgrade() -> None:
    op.create_index("ix_envios_email_periodo_id", "envios_email", ["periodo_id"])
    op.create_index("ix_boletas_periodo_id", "boletas", ["periodo_id"])
