"""Fase 0: nivel/modalidad de ficha, PIN/Ley 1581 en aprendiz y multi-jornada en asistencia.

Revision ID: z68fase0estabilizacion
Revises: z67ambientescontrol
Create Date: 2026-12-31 08:25:00
"""

from alembic import op
import sqlalchemy as sa


revision = 'z68fase0estabilizacion'
down_revision = 'z67ambientescontrol'
branch_labels = None
depends_on = None


def _inspector():
    return sa.inspect(op.get_bind())


def _columnas(tabla: str) -> set[str]:
    return {col['name'] for col in _inspector().get_columns(tabla)}


def _indices(tabla: str) -> set[str]:
    return {ix['name'] for ix in _inspector().get_indexes(tabla)}


def _restricciones_unicas(tabla: str) -> set[str]:
    return {uc['name'] for uc in _inspector().get_unique_constraints(tabla) if uc.get('name')}


def upgrade():
    cols_fichas = _columnas('fichas')
    with op.batch_alter_table('fichas') as batch_op:
        if 'nivel_formacion' not in cols_fichas:
            batch_op.add_column(sa.Column('nivel_formacion', sa.String(length=30), nullable=True))
        if 'modalidad' not in cols_fichas:
            batch_op.add_column(sa.Column(
                'modalidad', sa.String(length=20), nullable=False, server_default='presencial',
            ))
        if 'estrategia' not in cols_fichas:
            batch_op.add_column(sa.Column(
                'estrategia', sa.String(length=30), nullable=False, server_default='regular',
            ))
        if 'regimen_reglamento' not in cols_fichas:
            batch_op.add_column(sa.Column(
                'regimen_reglamento', sa.String(length=25), nullable=False,
                server_default='acuerdo_009_2024',
            ))

    ix_fichas = _indices('fichas')
    if 'ix_fichas_nivel_formacion' not in ix_fichas:
        op.create_index('ix_fichas_nivel_formacion', 'fichas', ['nivel_formacion'])
    if 'ix_fichas_modalidad' not in ix_fichas:
        op.create_index('ix_fichas_modalidad', 'fichas', ['modalidad'])
    if 'ix_fichas_estrategia' not in ix_fichas:
        op.create_index('ix_fichas_estrategia', 'fichas', ['estrategia'])

    cols_aprendices = _columnas('aprendices')
    with op.batch_alter_table('aprendices') as batch_op:
        if 'pin_hash' not in cols_aprendices:
            batch_op.add_column(sa.Column('pin_hash', sa.String(length=256), nullable=True))
        if 'pin_actualizado_en' not in cols_aprendices:
            batch_op.add_column(sa.Column('pin_actualizado_en', sa.DateTime(), nullable=True))
        if 'acepto_habeas_data_en' not in cols_aprendices:
            batch_op.add_column(sa.Column('acepto_habeas_data_en', sa.DateTime(), nullable=True))
        if 'acudiente_nombre' not in cols_aprendices:
            batch_op.add_column(sa.Column('acudiente_nombre', sa.String(length=150), nullable=True))
        if 'acudiente_documento' not in cols_aprendices:
            batch_op.add_column(sa.Column('acudiente_documento', sa.String(length=30), nullable=True))
        if 'acudiente_autorizacion_en' not in cols_aprendices:
            batch_op.add_column(sa.Column('acudiente_autorizacion_en', sa.DateTime(), nullable=True))

    ucs_sesiones = _restricciones_unicas('sesiones_asistencia')
    with op.batch_alter_table('sesiones_asistencia') as batch_op:
        if 'uq_sesion_corte_fecha' in ucs_sesiones:
            batch_op.drop_constraint('uq_sesion_corte_fecha', type_='unique')
        if 'uq_sesion_ficha_corte_fecha_jornada' not in ucs_sesiones:
            batch_op.create_unique_constraint(
                'uq_sesion_ficha_corte_fecha_jornada',
                ['ficha_id', 'corte_id', 'fecha', 'jornada'],
            )


def downgrade():
    ucs_sesiones = _restricciones_unicas('sesiones_asistencia')
    with op.batch_alter_table('sesiones_asistencia') as batch_op:
        if 'uq_sesion_ficha_corte_fecha_jornada' in ucs_sesiones:
            batch_op.drop_constraint('uq_sesion_ficha_corte_fecha_jornada', type_='unique')
        if 'uq_sesion_corte_fecha' not in ucs_sesiones:
            batch_op.create_unique_constraint('uq_sesion_corte_fecha', ['corte_id', 'fecha'])

    cols_aprendices = _columnas('aprendices')
    with op.batch_alter_table('aprendices') as batch_op:
        for col in (
            'acudiente_autorizacion_en',
            'acudiente_documento',
            'acudiente_nombre',
            'acepto_habeas_data_en',
            'pin_actualizado_en',
            'pin_hash',
        ):
            if col in cols_aprendices:
                batch_op.drop_column(col)

    ix_fichas = _indices('fichas')
    for ix in ('ix_fichas_estrategia', 'ix_fichas_modalidad', 'ix_fichas_nivel_formacion'):
        if ix in ix_fichas:
            op.drop_index(ix, table_name='fichas')

    cols_fichas = _columnas('fichas')
    with op.batch_alter_table('fichas') as batch_op:
        for col in ('regimen_reglamento', 'estrategia', 'modalidad', 'nivel_formacion'):
            if col in cols_fichas:
                batch_op.drop_column(col)
