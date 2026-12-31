"""Fase 1B: quórum/representación Acuerdo 002/2026 en comité y autogestión de novedades del aprendiz.

Revision ID: z70fase1bcomiteriesgo
Revises: z69fase1acohesion
Create Date: 2026-12-31 10:22:00
"""

from alembic import op
import sqlalchemy as sa


revision = 'z70fase1bcomiteriesgo'
down_revision = 'z69fase1acohesion'
branch_labels = None
depends_on = None


def _inspector():
    return sa.inspect(op.get_bind())


def _tablas() -> set[str]:
    return set(_inspector().get_table_names())


def _columnas(tabla: str) -> set[str]:
    return {col['name'] for col in _inspector().get_columns(tabla)}


_COLS_REMISIONES = (
    ('descargos_texto', lambda: sa.Column('descargos_texto', sa.Text(), nullable=True)),
    ('descargos_en', lambda: sa.Column('descargos_en', sa.DateTime(), nullable=True)),
    ('acta_comite_quorum', lambda: sa.Column('acta_comite_quorum', sa.Boolean(), nullable=True)),
    ('representante_aprendices', lambda: sa.Column('representante_aprendices', sa.String(length=150), nullable=True)),
    ('vocero_aprendices', lambda: sa.Column('vocero_aprendices', sa.String(length=150), nullable=True)),
    ('fecha_recurso_reposicion', lambda: sa.Column('fecha_recurso_reposicion', sa.Date(), nullable=True)),
    ('recurso_reposicion_texto', lambda: sa.Column('recurso_reposicion_texto', sa.Text(), nullable=True)),
    ('fecha_firmeza', lambda: sa.Column('fecha_firmeza', sa.Date(), nullable=True)),
    ('origen_normativo', lambda: sa.Column(
        'origen_normativo', sa.String(length=40), nullable=True, server_default='acuerdo_009_2024',
    )),
)

_COLS_NOVEDADES = (
    ('solicitada_por_aprendiz', lambda: sa.Column(
        'solicitada_por_aprendiz', sa.Boolean(), nullable=False, server_default=sa.false(),
    )),
    ('soporte_url', lambda: sa.Column('soporte_url', sa.String(length=300), nullable=True)),
    ('motivo_aprendiz', lambda: sa.Column('motivo_aprendiz', sa.Text(), nullable=True)),
)


def upgrade():
    tablas = _tablas()
    if 'remisiones_comite' in tablas:
        existentes = _columnas('remisiones_comite')
        with op.batch_alter_table('remisiones_comite') as batch_op:
            for nombre, fabrica in _COLS_REMISIONES:
                if nombre not in existentes:
                    batch_op.add_column(fabrica())

    if 'novedades_aprendiz' in tablas:
        existentes = _columnas('novedades_aprendiz')
        with op.batch_alter_table('novedades_aprendiz') as batch_op:
            for nombre, fabrica in _COLS_NOVEDADES:
                if nombre not in existentes:
                    batch_op.add_column(fabrica())


def downgrade():
    tablas = _tablas()
    if 'novedades_aprendiz' in tablas:
        existentes = _columnas('novedades_aprendiz')
        with op.batch_alter_table('novedades_aprendiz') as batch_op:
            for nombre, _ in _COLS_NOVEDADES:
                if nombre in existentes:
                    batch_op.drop_column(nombre)

    if 'remisiones_comite' in tablas:
        existentes = _columnas('remisiones_comite')
        with op.batch_alter_table('remisiones_comite') as batch_op:
            for nombre, _ in _COLS_REMISIONES:
                if nombre in existentes:
                    batch_op.drop_column(nombre)
