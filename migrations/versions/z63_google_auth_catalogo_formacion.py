"""Google sign-in, instructor career and training catalogue (node -> area -> team).

Revision ID: z63googlecatalogo
Revises: z62justificaciones
Create Date: 2026-12-12 10:00:00
"""

from alembic import op
import sqlalchemy as sa


revision = 'z63googlecatalogo'
down_revision = 'z62justificaciones'
branch_labels = None
depends_on = None


def _inspector():
    return sa.inspect(op.get_bind())


def upgrade():
    tablas = set(_inspector().get_table_names())
    if 'nodos_formacion' not in tablas:
        op.create_table(
            'nodos_formacion',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('nombre', sa.String(150), nullable=False, unique=True),
            sa.Column('orden', sa.Integer(), nullable=False, server_default='0'),
        )
    if 'areas_formacion' not in tablas:
        op.create_table(
            'areas_formacion',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('nombre', sa.String(150), nullable=False, unique=True),
            sa.Column('nodo_id', sa.Integer(), sa.ForeignKey('nodos_formacion.id', ondelete='CASCADE'),
                      nullable=False),
            sa.Column('equipo_id', sa.Integer(), sa.ForeignKey('equipos_ejecutores.id', ondelete='SET NULL'),
                      nullable=True),
            sa.Column('palabras_clave', sa.Text(), nullable=False, server_default=''),
        )
        op.create_index('ix_areas_formacion_nodo_id', 'areas_formacion', ['nodo_id'])
        op.create_index('ix_areas_formacion_equipo_id', 'areas_formacion', ['equipo_id'])
    if 'carreras' not in tablas:
        op.create_table(
            'carreras',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('nombre', sa.String(150), nullable=False, unique=True),
            sa.Column('area_id', sa.Integer(), sa.ForeignKey('areas_formacion.id', ondelete='SET NULL'),
                      nullable=True),
        )
        op.create_index('ix_carreras_area_id', 'carreras', ['area_id'])
    if 'programas_formacion' not in tablas:
        op.create_table(
            'programas_formacion',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('codigo', sa.String(30), nullable=True),
            sa.Column('nombre', sa.String(200), nullable=False, unique=True),
            sa.Column('nivel', sa.String(40), nullable=True),
            sa.Column('area_id', sa.Integer(), sa.ForeignKey('areas_formacion.id', ondelete='SET NULL'),
                      nullable=True),
        )
        op.create_index('ix_programas_formacion_codigo', 'programas_formacion', ['codigo'])
        op.create_index('ix_programas_formacion_area_id', 'programas_formacion', ['area_id'])

    columnas = {c['name'] for c in _inspector().get_columns('instructores')}
    with op.batch_alter_table('instructores') as batch:
        if 'google_sub' not in columnas:
            batch.add_column(sa.Column('google_sub', sa.String(255), nullable=True))
            batch.create_index('ix_instructores_google_sub', ['google_sub'], unique=True)
        if 'origen' not in columnas:
            batch.add_column(sa.Column('origen', sa.String(10), nullable=False, server_default='local'))
        if 'carrera_id' not in columnas:
            batch.add_column(sa.Column('carrera_id', sa.Integer(), nullable=True))
            batch.create_foreign_key('fk_instructor_carrera', 'carreras', ['carrera_id'], ['id'],
                                     ondelete='SET NULL')
            batch.create_index('ix_instructores_carrera_id', ['carrera_id'])
        if 'carrera_otra' not in columnas:
            batch.add_column(sa.Column('carrera_otra', sa.String(150), nullable=True))
        if 'perfil_completo' not in columnas:
            batch.add_column(sa.Column('perfil_completo', sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade():
    columnas = {c['name'] for c in _inspector().get_columns('instructores')}
    with op.batch_alter_table('instructores') as batch:
        if 'carrera_id' in columnas:
            batch.drop_index('ix_instructores_carrera_id')
            batch.drop_constraint('fk_instructor_carrera', type_='foreignkey')
            batch.drop_column('carrera_id')
        if 'google_sub' in columnas:
            batch.drop_index('ix_instructores_google_sub')
            batch.drop_column('google_sub')
        for nombre in ('origen', 'carrera_otra', 'perfil_completo'):
            if nombre in columnas:
                batch.drop_column(nombre)
    tablas = set(_inspector().get_table_names())
    for tabla in ('programas_formacion', 'carreras', 'areas_formacion', 'nodos_formacion'):
        if tabla in tablas:
            op.drop_table(tabla)
