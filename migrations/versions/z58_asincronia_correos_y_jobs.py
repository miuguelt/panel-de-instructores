"""Cola durable de correos SMTP y ficha_id opcional para nuevas fichas asíncronas.

Revision ID: z58asincroniacor
Revises: z57seguimientoop
Create Date: 2026-12-09 15:35:00

"""
from alembic import op
import sqlalchemy as sa


revision = 'z58asincroniacor'
down_revision = 'z57seguimientoop'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tablas = set(inspector.get_table_names())

    if 'correos_pendientes' not in tablas:
        op.create_table(
            'correos_pendientes',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('destinatario', sa.String(length=255), nullable=False),
            sa.Column('asunto', sa.String(length=255), nullable=False),
            sa.Column('cuerpo', sa.Text(), nullable=False),
            sa.Column('origen', sa.String(length=40), nullable=False, server_default='sistema'),
            sa.Column('estado', sa.String(length=20), nullable=False, server_default='pendiente'),
            sa.Column('intentos', sa.Integer(), nullable=False, server_default='0'),
            sa.Column('max_intentos', sa.Integer(), nullable=False, server_default='3'),
            sa.Column('proximo_intento', sa.DateTime(), nullable=False),
            sa.Column('ultimo_error', sa.Text(), nullable=True),
            sa.Column('creado_en', sa.DateTime(), nullable=False),
            sa.Column('enviado_en', sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index('ix_correos_pendientes_destinatario', 'correos_pendientes', ['destinatario'])
        op.create_index('ix_correos_pendientes_estado', 'correos_pendientes', ['estado'])
        op.create_index('ix_correos_pendientes_proximo_intento', 'correos_pendientes', ['proximo_intento'])

    if 'importaciones_jobs' in tablas:
        with op.batch_alter_table('importaciones_jobs') as batch_op:
            batch_op.alter_column('ficha_id', existing_type=sa.Integer(), nullable=True)


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tablas = set(inspector.get_table_names())

    if 'importaciones_jobs' in tablas:
        with op.batch_alter_table('importaciones_jobs') as batch_op:
            batch_op.alter_column('ficha_id', existing_type=sa.Integer(), nullable=False)

    if 'correos_pendientes' in tablas:
        op.drop_index('ix_correos_pendientes_proximo_intento', table_name='correos_pendientes')
        op.drop_index('ix_correos_pendientes_estado', table_name='correos_pendientes')
        op.drop_index('ix_correos_pendientes_destinatario', table_name='correos_pendientes')
        op.drop_table('correos_pendientes')
