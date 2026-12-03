"""actas institucionales por ficha en formato GOR-F-084 V02

Revision ID: z53actasficha
Revises: z52programacionmensual
Create Date: 2026-12-03 12:00:00

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 'z53actasficha'
down_revision = 'z52programacionmensual'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'actas_ficha',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('ficha_id', sa.Integer(), nullable=False),
        sa.Column('corte_id', sa.Integer(), nullable=True),
        sa.Column('creado_por_id', sa.Integer(), nullable=False),
        sa.Column('aprobado_por_id', sa.Integer(), nullable=True),
        sa.Column('tipo', sa.String(length=20), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('es_vigente', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('estado', sa.String(length=20), nullable=False, server_default='borrador'),
        sa.Column('numero_acta', sa.String(length=30), nullable=False),
        sa.Column('titulo_reunion', sa.String(length=300), nullable=False),
        sa.Column('ciudad', sa.String(length=120), nullable=False, server_default='Vélez, Santander'),
        sa.Column('fecha_reunion', sa.Date(), nullable=False),
        sa.Column('hora_inicio', sa.String(length=20), nullable=False, server_default='08:00'),
        sa.Column('hora_fin', sa.String(length=20), nullable=False, server_default='10:00'),
        sa.Column('lugar_enlace', sa.String(length=255), nullable=False, server_default=''),
        sa.Column(
            'direccion_regional_centro',
            sa.String(length=255),
            nullable=False,
            server_default='Regional Santander / Centro de Gestión Agroempresarial del Oriente',
        ),
        sa.Column('agenda', sa.Text(), nullable=False, server_default=''),
        sa.Column('objetivos', sa.Text(), nullable=False, server_default=''),
        sa.Column('desarrollo', sa.Text(), nullable=False, server_default=''),
        sa.Column('conclusiones', sa.Text(), nullable=False, server_default=''),
        sa.Column('anexos_texto', sa.Text(), nullable=False, server_default=''),
        sa.Column(
            'datos_especificos_json',
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'),
            nullable=True,
        ),
        sa.Column('archivo_docx_ruta', sa.String(length=500), nullable=True),
        sa.Column('archivo_docx_nombre', sa.String(length=255), nullable=True),
        sa.Column('archivo_docx_hash', sa.String(length=64), nullable=True),
        sa.Column('aprobada_en', sa.DateTime(), nullable=True),
        sa.Column('creada_en', sa.DateTime(), nullable=False),
        sa.Column('actualizada_en', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['aprobado_por_id'], ['instructores.id']),
        sa.ForeignKeyConstraint(['corte_id'], ['cortes.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['creado_por_id'], ['instructores.id']),
        sa.ForeignKeyConstraint(['ficha_id'], ['fichas.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_actas_ficha_ficha_id', 'actas_ficha', ['ficha_id'])
    op.create_index('ix_actas_ficha_corte_id', 'actas_ficha', ['corte_id'])
    op.create_index('ix_actas_ficha_creado_por_id', 'actas_ficha', ['creado_por_id'])
    op.create_index('ix_actas_ficha_aprobado_por_id', 'actas_ficha', ['aprobado_por_id'])
    op.create_index('ix_actas_ficha_tipo', 'actas_ficha', ['tipo'])
    op.create_index('ix_actas_ficha_estado', 'actas_ficha', ['estado'])
    op.create_index(
        'ix_actas_ficha_tipo_estado',
        'actas_ficha',
        ['ficha_id', 'tipo', 'estado', 'es_vigente'],
    )


def downgrade():
    op.drop_index('ix_actas_ficha_tipo_estado', table_name='actas_ficha')
    op.drop_index('ix_actas_ficha_estado', table_name='actas_ficha')
    op.drop_index('ix_actas_ficha_tipo', table_name='actas_ficha')
    op.drop_index('ix_actas_ficha_aprobado_por_id', table_name='actas_ficha')
    op.drop_index('ix_actas_ficha_creado_por_id', table_name='actas_ficha')
    op.drop_index('ix_actas_ficha_corte_id', table_name='actas_ficha')
    op.drop_index('ix_actas_ficha_ficha_id', table_name='actas_ficha')
    op.drop_table('actas_ficha')
