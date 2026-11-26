"""programación mensual y perspectivas: competencia opcional, apoyo transversal e índices compuestos

Revision ID: z52programacionmensual
Revises: z51fichaequipo
Create Date: 2026-11-26 10:00:00

"""
from alembic import op
import sqlalchemy as sa


revision = 'z52programacionmensual'
down_revision = 'z51fichaequipo'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('asignaciones_programacion') as batch:
        batch.alter_column(
            'competencia',
            existing_type=sa.String(length=300),
            existing_nullable=False,
            nullable=True,
        )
        batch.add_column(
            sa.Column(
                'es_apoyo_transversal',
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )
        batch.create_index(
            'ix_asig_inst_jornada_fechas',
            ['instructor_id', 'jornada', 'fecha_inicio', 'fecha_fin'],
        )
        batch.create_index(
            'ix_asig_ficha_fechas',
            ['ficha_id', 'fecha_inicio', 'fecha_fin'],
        )


def downgrade():
    op.execute(
        "UPDATE asignaciones_programacion "
        "SET competencia = CASE WHEN es_apoyo_transversal THEN 'Apoyo transversal' ELSE 'Formación en ficha' END "
        "WHERE competencia IS NULL OR TRIM(competencia) = ''"
    )
    with op.batch_alter_table('asignaciones_programacion') as batch:
        batch.drop_index('ix_asig_ficha_fechas')
        batch.drop_index('ix_asig_inst_jornada_fechas')
        batch.drop_column('es_apoyo_transversal')
        batch.alter_column(
            'competencia',
            existing_type=sa.String(length=300),
            existing_nullable=True,
            nullable=False,
        )
