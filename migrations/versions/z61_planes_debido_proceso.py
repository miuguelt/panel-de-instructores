"""Columnas de debido proceso, modalidad y remisión para planes de mejoramiento.

Revision ID: z61planesdp
Revises: z60remisioncomite
Create Date: 2026-12-11 14:15:00

"""
from alembic import op
import sqlalchemy as sa


revision = 'z61planesdp'
down_revision = 'z60remisioncomite'
branch_labels = None
depends_on = None


_COLUMNAS_PLANES = (
    ('tipo', sa.String(length=20), {'nullable': False, 'server_default': 'academico'}),
    ('modalidad_cierre', sa.String(length=25), {'nullable': False, 'server_default': 'evidencia_digital'}),
    ('criterios_evaluacion', sa.Text(), {'nullable': True}),
    ('motivo_excepcion_llamados', sa.Text(), {'nullable': True}),
    ('llamados_vinculados_json', sa.JSON(), {'nullable': True}),
    ('acuse_aprendiz_en', sa.DateTime(), {'nullable': True}),
    ('observacion_concertacion_aprendiz', sa.Text(), {'nullable': True}),
    ('remision_id', sa.Integer(), {'nullable': True}),
)


def _columnas_existentes(inspector, tabla):
    return {col['name'] for col in inspector.get_columns(tabla)}


def _indices_existentes(inspector, tabla):
    return {idx['name'] for idx in inspector.get_indexes(tabla)}


def _fks_existentes(inspector, tabla):
    return {fk.get('name') for fk in inspector.get_foreign_keys(tabla) if fk.get('name')}


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tablas = set(inspector.get_table_names())
    if 'planes_mejoramiento' not in tablas:
        return

    existentes = _columnas_existentes(inspector, 'planes_mejoramiento')
    with op.batch_alter_table('planes_mejoramiento') as batch_op:
        for nombre, tipo, kwargs in _COLUMNAS_PLANES:
            if nombre not in existentes:
                batch_op.add_column(sa.Column(nombre, tipo, **kwargs))

    inspector = sa.inspect(bind)
    indices = _indices_existentes(inspector, 'planes_mejoramiento')
    if 'ix_planes_mejoramiento_remision_id' not in indices:
        op.create_index('ix_planes_mejoramiento_remision_id', 'planes_mejoramiento', ['remision_id'])

    fks = _fks_existentes(inspector, 'planes_mejoramiento')
    if 'remisiones_comite' in tablas and 'fk_planes_mejoramiento_remision_id' not in fks:
        with op.batch_alter_table('planes_mejoramiento') as batch_op:
            batch_op.create_foreign_key(
                'fk_planes_mejoramiento_remision_id',
                'remisiones_comite',
                ['remision_id'],
                ['id'],
                ondelete='SET NULL',
            )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tablas = set(inspector.get_table_names())
    if 'planes_mejoramiento' not in tablas:
        return

    fks = _fks_existentes(inspector, 'planes_mejoramiento')
    if 'fk_planes_mejoramiento_remision_id' in fks:
        with op.batch_alter_table('planes_mejoramiento') as batch_op:
            batch_op.drop_constraint('fk_planes_mejoramiento_remision_id', type_='foreignkey')

    indices = _indices_existentes(inspector, 'planes_mejoramiento')
    if 'ix_planes_mejoramiento_remision_id' in indices:
        op.drop_index('ix_planes_mejoramiento_remision_id', table_name='planes_mejoramiento')

    existentes = _columnas_existentes(inspector, 'planes_mejoramiento')
    with op.batch_alter_table('planes_mejoramiento') as batch_op:
        for nombre, _tipo, _kwargs in reversed(_COLUMNAS_PLANES):
            if nombre in existentes:
                batch_op.drop_column(nombre)
