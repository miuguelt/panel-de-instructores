"""Vinculación laboral, meta horaria, fechas de contrato y horas por sesión.

Revision ID: z66horasvinculacion
Revises: z65programaciontraslape
Create Date: 2026-12-30 14:00:00
"""

from alembic import op
import sqlalchemy as sa


revision = 'z66horasvinculacion'
down_revision = 'z65programaciontraslape'
branch_labels = None
depends_on = None


_COLUMNAS_INSTRUCTORES = (
    ('tipo_vinculacion', sa.String(20), {'nullable': True}),
    ('horas_objetivo', sa.Float(), {'nullable': True}),
    ('contrato_inicio', sa.Date(), {'nullable': True}),
    ('contrato_fin', sa.Date(), {'nullable': True}),
    ('observacion_horas', sa.String(300), {'nullable': True}),
)


def _inspector():
    return sa.inspect(op.get_bind())


def _columnas(tabla: str) -> set[str]:
    return {col['name'] for col in _inspector().get_columns(tabla)}


def _indices(tabla: str) -> set[str]:
    return {ix['name'] for ix in _inspector().get_indexes(tabla)}


def upgrade():
    tablas = set(_inspector().get_table_names())
    if 'instructores' in tablas:
        cols_inst = _columnas('instructores')
        for nombre, tipo, kwargs in _COLUMNAS_INSTRUCTORES:
            if nombre not in cols_inst:
                op.add_column('instructores', sa.Column(nombre, tipo, **kwargs))
        if 'ix_instructores_tipo_vinculacion' not in _indices('instructores'):
            op.create_index(
                'ix_instructores_tipo_vinculacion',
                'instructores',
                ['tipo_vinculacion'],
                unique=False,
            )

    if 'asignaciones_programacion' in tablas:
        cols_asig = _columnas('asignaciones_programacion')
        if 'horas_sesion' not in cols_asig:
            op.add_column(
                'asignaciones_programacion',
                sa.Column('horas_sesion', sa.Float(), nullable=True),
            )


def downgrade():
    tablas = set(_inspector().get_table_names())
    if 'asignaciones_programacion' in tablas:
        cols_asig = _columnas('asignaciones_programacion')
        if 'horas_sesion' in cols_asig:
            with op.batch_alter_table('asignaciones_programacion') as batch_op:
                batch_op.drop_column('horas_sesion')

    if 'instructores' in tablas:
        if 'ix_instructores_tipo_vinculacion' in _indices('instructores'):
            op.drop_index('ix_instructores_tipo_vinculacion', table_name='instructores')
        cols_inst = _columnas('instructores')
        a_quitar = [nombre for nombre, _tipo, _kwargs in reversed(_COLUMNAS_INSTRUCTORES) if nombre in cols_inst]
        if a_quitar:
            with op.batch_alter_table('instructores') as batch_op:
                for nombre in a_quitar:
                    batch_op.drop_column(nombre)
