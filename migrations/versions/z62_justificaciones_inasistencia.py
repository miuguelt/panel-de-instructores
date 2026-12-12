"""Justificaciones de inasistencia con plazos y cierre acorde al Acuerdo 009.

Revision ID: z62justificaciones
Revises: z61planesdp
Create Date: 2026-12-11 14:25:00
"""

from alembic import op
import sqlalchemy as sa


revision = 'z62justificaciones'
down_revision = 'z61planesdp'
branch_labels = None
depends_on = None


def _tablas():
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade():
    tablas = _tablas()
    if 'justificaciones_inasistencia' not in tablas:
        op.create_table(
            'justificaciones_inasistencia',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('ficha_id', sa.Integer(), sa.ForeignKey('fichas.id', ondelete='CASCADE'), nullable=False),
            sa.Column('aprendiz_id', sa.Integer(), sa.ForeignKey('aprendices.id', ondelete='CASCADE'), nullable=False),
            sa.Column(
                'registro_id',
                sa.Integer(),
                sa.ForeignKey('registros_asistencia.id', ondelete='CASCADE'),
                nullable=True,
            ),
            sa.Column('fecha_falta', sa.Date(), nullable=False),
            sa.Column('fecha_limite', sa.Date(), nullable=False),
            sa.Column('tipo_ausencia', sa.String(20), nullable=False, server_default='no_programada'),
            sa.Column('causal', sa.String(40), nullable=False, server_default='OTRA'),
            sa.Column('explicacion', sa.Text(), nullable=True),
            sa.Column('soporte_url', sa.String(500), nullable=True),
            sa.Column('soporte_nombre', sa.String(255), nullable=True),
            sa.Column('declara_veracidad', sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column('estado', sa.String(30), nullable=False, server_default='en_revision'),
            sa.Column('es_extemporanea', sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column('intento', sa.Integer(), nullable=False, server_default='1'),
            sa.Column('estado_asistencia_aplicado', sa.String(25), nullable=True),
            sa.Column('respuesta_instructor', sa.Text(), nullable=True),
            sa.Column('revisada_por', sa.Integer(), sa.ForeignKey('instructores.id'), nullable=True),
            sa.Column('revisada_en', sa.DateTime(), nullable=True),
            sa.Column('creada_en', sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column('actualizada_en', sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column('cerrada_en', sa.DateTime(), nullable=True),
        )
        op.create_index('ix_justificaciones_inasistencia_ficha_id', 'justificaciones_inasistencia', ['ficha_id'])
        op.create_index('ix_justificaciones_inasistencia_aprendiz_id', 'justificaciones_inasistencia', ['aprendiz_id'])
        op.create_index('ix_justificaciones_inasistencia_registro_id', 'justificaciones_inasistencia', ['registro_id'])
        op.create_index('ix_justificaciones_ficha_estado', 'justificaciones_inasistencia', ['ficha_id', 'estado'])
        op.create_index('ix_justificaciones_aprendiz_fecha', 'justificaciones_inasistencia', ['aprendiz_id', 'fecha_falta'])


def downgrade():
    if 'justificaciones_inasistencia' in _tablas():
        op.drop_index('ix_justificaciones_aprendiz_fecha', table_name='justificaciones_inasistencia')
        op.drop_index('ix_justificaciones_ficha_estado', table_name='justificaciones_inasistencia')
        op.drop_index('ix_justificaciones_inasistencia_registro_id', table_name='justificaciones_inasistencia')
        op.drop_index('ix_justificaciones_inasistencia_aprendiz_id', table_name='justificaciones_inasistencia')
        op.drop_index('ix_justificaciones_inasistencia_ficha_id', table_name='justificaciones_inasistencia')
        op.drop_table('justificaciones_inasistencia')
