"""orden personalizado de fichas en Mis fichas por instructor

Revision ID: z54ordenfichas
Revises: z53actasficha
Create Date: 2026-12-04 21:55:00

"""
from alembic import op
import sqlalchemy as sa

revision = 'z54ordenfichas'
down_revision = 'z53actasficha'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'orden_fichas_instructor',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('instructor_id', sa.Integer(), nullable=False),
        sa.Column('ficha_id', sa.Integer(), nullable=False),
        sa.Column('posicion', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('actualizado_en', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['ficha_id'], ['fichas.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['instructor_id'], ['instructores.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('instructor_id', 'ficha_id', name='uq_orden_ficha_instructor'),
    )
    op.create_index(
        'ix_orden_fichas_instructor_ficha_id',
        'orden_fichas_instructor',
        ['ficha_id'],
        unique=False,
    )
    op.create_index(
        'ix_orden_fichas_instructor_instructor_id',
        'orden_fichas_instructor',
        ['instructor_id'],
        unique=False,
    )


def downgrade():
    op.drop_index('ix_orden_fichas_instructor_instructor_id', table_name='orden_fichas_instructor')
    op.drop_index('ix_orden_fichas_instructor_ficha_id', table_name='orden_fichas_instructor')
    op.drop_table('orden_fichas_instructor')
