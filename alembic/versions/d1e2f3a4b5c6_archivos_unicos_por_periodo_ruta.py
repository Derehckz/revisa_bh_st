"""archivos: una fila por período y ruta

Revision ID: d1e2f3a4b5c6
Revises: f6a7b8c9d0e1
Create Date: 2026-12-17 22:00:00
"""

from alembic import op


revision = "d1e2f3a4b5c6"
down_revision = "f6a7b8c9d0e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Copias previas (el paso 2 insertaba una fila nueva en cada corrida).
    op.execute(
        """
        WITH dup AS (
            SELECT id, MIN(id) OVER (PARTITION BY periodo_id, ruta_relativa) AS keep_id
            FROM archivos
        )
        UPDATE boleta_xml_data x
        SET archivo_id = dup.keep_id
        FROM dup
        WHERE x.archivo_id = dup.id AND dup.id <> dup.keep_id
        """
    )
    op.execute(
        """
        DELETE FROM archivos a
        USING archivos b
        WHERE a.periodo_id IS NOT DISTINCT FROM b.periodo_id
          AND a.ruta_relativa = b.ruta_relativa
          AND a.id > b.id
        """
    )
    op.create_unique_constraint(
        "uq_archivos_periodo_ruta", "archivos", ["periodo_id", "ruta_relativa"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_archivos_periodo_ruta", "archivos", type_="unique")
