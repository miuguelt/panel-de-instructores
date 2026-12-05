"""Agrega columna ultima_conexion al modelo de instructores

Revision ID: z55ultimaconexion
Revises: z54ordenfichas
Create Date: 2026-12-04 22:00:00

"""
from alembic import op
import sqlalchemy as sa

revision = 'z55ultimaconexion'
down_revision = 'z54ordenfichas'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('instructores', sa.Column('ultima_conexion', sa.DateTime(), nullable=True))
    op.create_index(
        'ix_instructores_ultima_conexion',
        'instructores',
        ['ultima_conexion'],
        unique=False,
    )


def downgrade():
    op.drop_index('ix_instructores_ultima_conexion', table_name='instructores')
    op.drop_column('instructores', 'ultima_conexion')
