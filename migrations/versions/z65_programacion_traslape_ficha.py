"""Permite traslape o co-docencia explícita en una ficha por jornada.

Revision ID: z65programaciontraslape
Revises: z64coordhistorialpush
Create Date: 2026-12-30 19:15:00
"""

from alembic import op
import sqlalchemy as sa


revision = 'z65programaciontraslape'
down_revision = 'z64coordhistorialpush'
branch_labels = None
depends_on = None


def _columnas(tabla: str) -> set[str]:
    inspector = sa.inspect(op.get_bind())
    return {col['name'] for col in inspector.get_columns(tabla)}


def upgrade():
    if 'permitir_traslape_ficha' not in _columnas('asignaciones_programacion'):
        op.add_column(
            'asignaciones_programacion',
            sa.Column(
                'permitir_traslape_ficha',
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
        )


def downgrade():
    if 'permitir_traslape_ficha' in _columnas('asignaciones_programacion'):
        with op.batch_alter_table('asignaciones_programacion') as batch_op:
            batch_op.drop_column('permitir_traslape_ficha')
