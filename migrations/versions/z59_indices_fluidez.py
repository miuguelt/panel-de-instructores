"""Índices para consultas de asistencia por aprendiz y coalescencia de jobs.

Revision ID: z59indicesfluid
Revises: z58asincroniacor
Create Date: 2026-12-09 18:00:00

"""
from alembic import op
import sqlalchemy as sa


revision = 'z59indicesfluid'
down_revision = 'z58asincroniacor'
branch_labels = None
depends_on = None


INDICES = (
    ('ix_registros_asistencia_aprendiz', 'registros_asistencia', ['aprendiz_id']),
    ('ix_importaciones_jobs_ficha_tipo_estado', 'importaciones_jobs', ['ficha_id', 'tipo_trabajo', 'estado']),
)


def _existentes(inspector, tabla):
    return {indice['name'] for indice in inspector.get_indexes(tabla)}


def upgrade():
    inspector = sa.inspect(op.get_bind())
    tablas = set(inspector.get_table_names())
    for nombre, tabla, columnas in INDICES:
        if tabla in tablas and nombre not in _existentes(inspector, tabla):
            op.create_index(nombre, tabla, columnas)


def downgrade():
    inspector = sa.inspect(op.get_bind())
    tablas = set(inspector.get_table_names())
    for nombre, tabla, _columnas in INDICES:
        if tabla in tablas and nombre in _existentes(inspector, tabla):
            op.drop_index(nombre, table_name=tabla)
