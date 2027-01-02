"""Fase 3 Panorámica: instantáneas históricas y metas institucionales del centro."""

from alembic import op
import sqlalchemy as sa

revision = 'z73historicosmetas'
down_revision = 'z72gobernanzacoord'
branch_labels = None
depends_on = None


def upgrade():
    insp = sa.inspect(op.get_bind())
    tablas = set(insp.get_table_names())
    if 'instantaneas_centro' not in tablas:
        op.create_table(
            'instantaneas_centro',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('fecha_corte', sa.Date(), nullable=False),
            sa.Column('periodicidad', sa.String(length=15), nullable=False, server_default='semanal'),
            sa.Column('equipo_id', sa.Integer(), nullable=True),
            sa.Column('sede', sa.String(length=120), nullable=True),
            sa.Column('estrategia', sa.String(length=30), nullable=True),
            sa.Column('fichas_activas', sa.Integer(), nullable=False, server_default='0'),
            sa.Column('aprendices_activos', sa.Integer(), nullable=False, server_default='0'),
            sa.Column('tasa_retencion', sa.Float(), nullable=True),
            sa.Column('tasa_desercion', sa.Float(), nullable=True),
            sa.Column('avance_raps_pct', sa.Float(), nullable=True),
            sa.Column('asistencia_pct', sa.Float(), nullable=True),
            sa.Column('ocupacion_ambientes_pct', sa.Float(), nullable=True),
            sa.Column('ejecucion_horas_pct', sa.Float(), nullable=True),
            sa.Column('alertas_rojas', sa.Integer(), nullable=False, server_default='0'),
            sa.Column('fichas_sofia_al_dia_pct', sa.Float(), nullable=True),
            sa.Column('cumplimiento_documental_pct', sa.Float(), nullable=True),
            sa.Column('creado_en', sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(
                ['equipo_id'], ['equipos_ejecutores.id'],
                name='fk_instantanea_equipo', ondelete='SET NULL',
            ),
        )
        op.create_index('ix_instantaneas_centro_fecha_corte', 'instantaneas_centro', ['fecha_corte'])
        op.create_index('ix_instantaneas_centro_equipo_id', 'instantaneas_centro', ['equipo_id'])

    if 'metas_centro' not in tablas:
        op.create_table(
            'metas_centro',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('vigencia', sa.Integer(), nullable=False),
            sa.Column('trimestre', sa.Integer(), nullable=False, server_default='0'),
            sa.Column('estrategia', sa.String(length=30), nullable=False, server_default='todas'),
            sa.Column('equipo_id', sa.Integer(), nullable=True),
            sa.Column('sede', sa.String(length=120), nullable=True),
            sa.Column('indicador', sa.String(length=40), nullable=False),
            sa.Column('valor_meta', sa.Float(), nullable=False),
            sa.Column('unidad', sa.String(length=20), nullable=False, server_default='%'),
            sa.Column('observacion', sa.String(length=300), nullable=True),
            sa.Column('actualizado_por_id', sa.Integer(), nullable=True),
            sa.Column('actualizado_en', sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(
                ['equipo_id'], ['equipos_ejecutores.id'],
                name='fk_meta_equipo', ondelete='SET NULL',
            ),
            sa.ForeignKeyConstraint(
                ['actualizado_por_id'], ['instructores.id'],
                name='fk_meta_actor', ondelete='SET NULL',
            ),
        )
        op.create_index('ix_metas_centro_vigencia', 'metas_centro', ['vigencia'])


def downgrade():
    insp = sa.inspect(op.get_bind())
    tablas = set(insp.get_table_names())
    if 'metas_centro' in tablas:
        op.drop_table('metas_centro')
    if 'instantaneas_centro' in tablas:
        op.drop_table('instantaneas_centro')
