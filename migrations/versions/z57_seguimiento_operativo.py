"""Columnas operativas para seguimiento de casos, comité y planes de mejoramiento.

Revision ID: z57seguimientoop
Revises: z56planeacionped
Create Date: 2026-12-07 10:40:00

"""
from alembic import op
import sqlalchemy as sa


revision = 'z57seguimientoop'
down_revision = 'z56planeacionped'
branch_labels = None
depends_on = None


_COLUMNAS_ALERTAS = (
    ('origen_manual', sa.Boolean(), {'nullable': False, 'server_default': sa.false()}),
    ('fecha_informe_comite', sa.Date(), {'nullable': True}),
    ('fecha_citacion_comite', sa.Date(), {'nullable': True}),
    ('acta_comite', sa.String(length=60), {'nullable': True}),
    ('decision_comite', sa.String(length=40), {'nullable': True}),
    ('reabierta_en', sa.DateTime(), {'nullable': True}),
    ('reabierta_por', sa.Integer(), {'nullable': True}),
    ('motivo_reapertura', sa.Text(), {'nullable': True}),
)

_COLUMNAS_PLANES = (
    ('devuelto_en', sa.DateTime(), {'nullable': True}),
    ('anulado_en', sa.DateTime(), {'nullable': True}),
    ('anulado_por', sa.Integer(), {'nullable': True}),
    ('motivo_anulacion', sa.Text(), {'nullable': True}),
    ('actualizado_en', sa.DateTime(), {'nullable': True}),
)


def _columnas_existentes(inspector, tabla):
    return {col['name'] for col in inspector.get_columns(tabla)}


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tablas = set(inspector.get_table_names())

    if 'alertas' in tablas:
        existentes = _columnas_existentes(inspector, 'alertas')
        with op.batch_alter_table('alertas') as batch_op:
            for nombre, tipo, kwargs in _COLUMNAS_ALERTAS:
                if nombre not in existentes:
                    batch_op.add_column(sa.Column(nombre, tipo, **kwargs))

    if 'planes_mejoramiento' in tablas:
        existentes = _columnas_existentes(inspector, 'planes_mejoramiento')
        with op.batch_alter_table('planes_mejoramiento') as batch_op:
            for nombre, tipo, kwargs in _COLUMNAS_PLANES:
                if nombre not in existentes:
                    batch_op.add_column(sa.Column(nombre, tipo, **kwargs))


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tablas = set(inspector.get_table_names())

    if 'planes_mejoramiento' in tablas:
        existentes = _columnas_existentes(inspector, 'planes_mejoramiento')
        with op.batch_alter_table('planes_mejoramiento') as batch_op:
            for nombre, _tipo, _kwargs in reversed(_COLUMNAS_PLANES):
                if nombre in existentes:
                    batch_op.drop_column(nombre)

    if 'alertas' in tablas:
        existentes = _columnas_existentes(inspector, 'alertas')
        with op.batch_alter_table('alertas') as batch_op:
            for nombre, _tipo, _kwargs in reversed(_COLUMNAS_ALERTAS):
                if nombre in existentes:
                    batch_op.drop_column(nombre)
