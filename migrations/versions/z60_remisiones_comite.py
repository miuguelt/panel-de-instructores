"""Remisiones a comité: expediente, causales, evidencias, bitácora y lotes.

Revision ID: z60remisioncomite
Revises: z59indicesfluid
Create Date: 2026-12-10 19:30:00

"""
from alembic import op
import sqlalchemy as sa


revision = 'z60remisioncomite'
down_revision = 'z59indicesfluid'
branch_labels = None
depends_on = None


def _tablas():
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade():
    tablas = _tablas()
    if 'lotes_remision_comite' not in tablas:
        op.create_table(
            'lotes_remision_comite',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('ficha_id', sa.Integer(), sa.ForeignKey('fichas.id'), nullable=False),
            sa.Column('relato_comun', sa.Text(), nullable=True),
            sa.Column('creado_por', sa.Integer(), sa.ForeignKey('instructores.id'), nullable=True),
            sa.Column('creado_en', sa.DateTime(), nullable=False),
        )
        op.create_index('ix_lotes_remision_comite_ficha_id', 'lotes_remision_comite', ['ficha_id'])

    if 'remisiones_comite' not in tablas:
        op.create_table(
            'remisiones_comite',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('ficha_id', sa.Integer(), sa.ForeignKey('fichas.id'), nullable=False),
            sa.Column('aprendiz_id', sa.Integer(), sa.ForeignKey('aprendices.id'), nullable=False),
            sa.Column('lote_id', sa.Integer(), sa.ForeignKey('lotes_remision_comite.id'), nullable=True),
            sa.Column('estado', sa.String(20), nullable=False, server_default='borrador'),
            sa.Column('tipo_falta', sa.String(30), nullable=False, server_default='academica'),
            sa.Column('calificacion_provisional', sa.String(20), nullable=False, server_default='leve'),
            sa.Column('relato_hechos', sa.Text(), nullable=True),
            sa.Column('soportes_texto', sa.Text(), nullable=True),
            sa.Column('lugar', sa.String(120), nullable=True),
            sa.Column('fecha_informe', sa.Date(), nullable=True),
            sa.Column('fecha_citacion', sa.Date(), nullable=True),
            sa.Column('lugar_hora_sesion', sa.String(200), nullable=True),
            sa.Column('acta_numero', sa.String(60), nullable=True),
            sa.Column('decision', sa.String(40), nullable=True),
            sa.Column('decision_detalle', sa.Text(), nullable=True),
            sa.Column('fecha_decision', sa.Date(), nullable=True),
            sa.Column('condiciones_salida', sa.Text(), nullable=True),
            sa.Column('fecha_limite_cumplimiento', sa.Date(), nullable=True),
            sa.Column('tipo_cierre', sa.String(30), nullable=True),
            sa.Column('motivo_cierre', sa.Text(), nullable=True),
            sa.Column('fecha_cierre', sa.DateTime(), nullable=True),
            sa.Column('documento_ruta', sa.String(500), nullable=True),
            sa.Column('documento_sha256', sa.String(64), nullable=True),
            sa.Column('creada_por', sa.Integer(), sa.ForeignKey('instructores.id'), nullable=True),
            sa.Column('decidida_por', sa.Integer(), sa.ForeignKey('instructores.id'), nullable=True),
            sa.Column('cerrada_por', sa.Integer(), sa.ForeignKey('instructores.id'), nullable=True),
            sa.Column('creada_en', sa.DateTime(), nullable=False),
            sa.Column('actualizada_en', sa.DateTime(), nullable=False),
        )
        for columna in ('ficha_id', 'aprendiz_id', 'lote_id', 'estado'):
            op.create_index(f'ix_remisiones_comite_{columna}', 'remisiones_comite', [columna])

    if 'remisiones_comite_causales' not in tablas:
        op.create_table(
            'remisiones_comite_causales',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('remision_id', sa.Integer(),
                      sa.ForeignKey('remisiones_comite.id', ondelete='CASCADE'), nullable=False),
            sa.Column('clave', sa.String(60), nullable=False),
            sa.Column('origen', sa.String(10), nullable=False, server_default='auto'),
            sa.Column('titulo', sa.String(200), nullable=False),
            sa.Column('tipo_falta', sa.String(30), nullable=False, server_default='academica'),
            sa.Column('descripcion_instructor', sa.Text(), nullable=True),
            sa.Column('redaccion', sa.Text(), nullable=True),
            sa.Column('evidencia_json', sa.JSON(), nullable=True),
            sa.Column('fundamentos_json', sa.JSON(), nullable=True),
            sa.Column('orden', sa.Integer(), nullable=False, server_default='0'),
        )
        op.create_index('ix_remisiones_comite_causales_remision_id', 'remisiones_comite_causales',
                        ['remision_id'])

    if 'remisiones_comite_evidencias' not in tablas:
        op.create_table(
            'remisiones_comite_evidencias',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('remision_id', sa.Integer(),
                      sa.ForeignKey('remisiones_comite.id', ondelete='CASCADE'), nullable=False),
            sa.Column('tipo', sa.String(10), nullable=False, server_default='imagen'),
            sa.Column('ruta', sa.String(500), nullable=True),
            sa.Column('url', sa.String(500), nullable=True),
            sa.Column('nombre_original', sa.String(200), nullable=True),
            sa.Column('descripcion', sa.Text(), nullable=False),
            sa.Column('orden', sa.Integer(), nullable=False, server_default='0'),
            sa.Column('subida_por', sa.Integer(), sa.ForeignKey('instructores.id'), nullable=True),
            sa.Column('creada_en', sa.DateTime(), nullable=False),
        )
        op.create_index('ix_remisiones_comite_evidencias_remision_id', 'remisiones_comite_evidencias',
                        ['remision_id'])

    if 'remisiones_comite_eventos' not in tablas:
        op.create_table(
            'remisiones_comite_eventos',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('remision_id', sa.Integer(),
                      sa.ForeignKey('remisiones_comite.id', ondelete='CASCADE'), nullable=False),
            sa.Column('accion', sa.String(40), nullable=False),
            sa.Column('estado_anterior', sa.String(20), nullable=True),
            sa.Column('estado_nuevo', sa.String(20), nullable=True),
            sa.Column('nota', sa.Text(), nullable=True),
            sa.Column('actor_id', sa.Integer(), sa.ForeignKey('instructores.id'), nullable=True),
            sa.Column('fecha', sa.DateTime(), nullable=False),
        )
        op.create_index('ix_remisiones_comite_eventos_remision_id', 'remisiones_comite_eventos',
                        ['remision_id'])

    columnas = {c['name'] for c in sa.inspect(op.get_bind()).get_columns('alertas')}
    if 'remision_id' not in columnas:
        with op.batch_alter_table('alertas') as batch:
            batch.add_column(sa.Column('remision_id', sa.Integer(), nullable=True))
            batch.create_foreign_key('fk_alertas_remision_comite', 'remisiones_comite',
                                     ['remision_id'], ['id'], ondelete='SET NULL')
            batch.create_index('ix_alertas_remision_id', ['remision_id'])


def downgrade():
    columnas = {c['name'] for c in sa.inspect(op.get_bind()).get_columns('alertas')}
    if 'remision_id' in columnas:
        with op.batch_alter_table('alertas') as batch:
            batch.drop_index('ix_alertas_remision_id')
            batch.drop_constraint('fk_alertas_remision_comite', type_='foreignkey')
            batch.drop_column('remision_id')
    tablas = _tablas()
    for tabla in ('remisiones_comite_eventos', 'remisiones_comite_evidencias',
                  'remisiones_comite_causales', 'remisiones_comite', 'lotes_remision_comite'):
        if tabla in tablas:
            op.drop_table(tabla)
