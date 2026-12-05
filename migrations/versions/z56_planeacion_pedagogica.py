"""Tabla de planeaciones pedagógicas GFPI-F-134 V05 por ficha.

Revision ID: z56planeacionped
Revises: z55ultimaconexion
Create Date: 2026-12-05 13:00:00

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 'z56planeacionped'
down_revision = 'z55ultimaconexion'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'planeaciones_pedagogicas',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('ficha_id', sa.Integer(), nullable=False),
        sa.Column('creado_por_id', sa.Integer(), nullable=False),
        sa.Column('actualizado_por_id', sa.Integer(), nullable=True),
        sa.Column('version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('es_vigente', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('estado', sa.String(length=20), nullable=False, server_default='borrador'),
        sa.Column('clasificacion_informacion', sa.String(length=30), nullable=False, server_default='publica'),
        sa.Column('fecha_elaboracion', sa.Date(), nullable=False),
        sa.Column('denominacion_programa', sa.String(length=250), nullable=False, server_default=''),
        sa.Column('modalidad_formacion', sa.String(length=60), nullable=False, server_default='Presencial'),
        sa.Column('tipo_formacion', sa.String(length=40), nullable=False, server_default='Titulada'),
        sa.Column('codigo_version_programa', sa.String(length=60), nullable=False, server_default=''),
        sa.Column('codigo_programa_base', sa.String(length=30), nullable=True),
        sa.Column('nombre_proyecto', sa.Text(), nullable=False, server_default=''),
        sa.Column('codigo_proyecto', sa.String(length=60), nullable=False, server_default=''),
        sa.Column(
            'regional_centro',
            sa.String(length=250),
            nullable=False,
            server_default='Regional Santander, Centro de Gestión Agroempresarial del Oriente',
        ),
        sa.Column('porcentaje_directo', sa.Integer(), nullable=False, server_default='80'),
        sa.Column('incluir_etapa_practica', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            'equipo_curricular_json',
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'),
            nullable=True,
        ),
        sa.Column(
            'filas_json',
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'),
            nullable=True,
        ),
        sa.Column('version_archivo_publicada_id', sa.Integer(), nullable=True),
        sa.Column('creada_en', sa.DateTime(), nullable=False),
        sa.Column('actualizada_en', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['actualizado_por_id'], ['instructores.id']),
        sa.ForeignKeyConstraint(['creado_por_id'], ['instructores.id']),
        sa.ForeignKeyConstraint(['ficha_id'], ['fichas.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['version_archivo_publicada_id'], ['archivos_ficha_versiones.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_planeaciones_pedagogicas_ficha_id', 'planeaciones_pedagogicas', ['ficha_id'])
    op.create_index('ix_planeaciones_pedagogicas_creado_por_id', 'planeaciones_pedagogicas', ['creado_por_id'])
    op.create_index('ix_planeaciones_pedagogicas_actualizado_por_id', 'planeaciones_pedagogicas', ['actualizado_por_id'])
    op.create_index('ix_planeaciones_pedagogicas_estado', 'planeaciones_pedagogicas', ['estado'])
    op.create_index('ix_planeaciones_pedagogicas_codigo_programa_base', 'planeaciones_pedagogicas', ['codigo_programa_base'])
    op.create_index(
        'ix_planeaciones_pedagogicas_version_archivo_publicada_id',
        'planeaciones_pedagogicas',
        ['version_archivo_publicada_id'],
    )
    op.create_index(
        'ix_planeacion_ped_ficha_vigente',
        'planeaciones_pedagogicas',
        ['ficha_id', 'es_vigente', 'version'],
    )


def downgrade():
    op.drop_index('ix_planeacion_ped_ficha_vigente', table_name='planeaciones_pedagogicas')
    op.drop_index('ix_planeaciones_pedagogicas_version_archivo_publicada_id', table_name='planeaciones_pedagogicas')
    op.drop_index('ix_planeaciones_pedagogicas_codigo_programa_base', table_name='planeaciones_pedagogicas')
    op.drop_index('ix_planeaciones_pedagogicas_estado', table_name='planeaciones_pedagogicas')
    op.drop_index('ix_planeaciones_pedagogicas_actualizado_por_id', table_name='planeaciones_pedagogicas')
    op.drop_index('ix_planeaciones_pedagogicas_creado_por_id', table_name='planeaciones_pedagogicas')
    op.drop_index('ix_planeaciones_pedagogicas_ficha_id', table_name='planeaciones_pedagogicas')
    op.drop_table('planeaciones_pedagogicas')
