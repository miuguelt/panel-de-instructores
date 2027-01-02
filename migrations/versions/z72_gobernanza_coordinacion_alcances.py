"""Fase 1 Panorámica: tabla de alcance N:M de coordinación por equipo ejecutor y/o sede."""

from alembic import op
import sqlalchemy as sa

revision = 'z72gobernanzacoord'
down_revision = 'z71fase3pedagogica'
branch_labels = None
depends_on = None


def upgrade():
    insp = sa.inspect(op.get_bind())
    if 'coordinador_alcances' not in insp.get_table_names():
        op.create_table(
            'coordinador_alcances',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('instructor_id', sa.Integer(), nullable=False),
            sa.Column('equipo_id', sa.Integer(), nullable=True),
            sa.Column('sede', sa.String(length=120), nullable=True),
            sa.Column('creado_en', sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(
                ['instructor_id'], ['instructores.id'],
                name='fk_coord_alcance_instructor', ondelete='CASCADE',
            ),
            sa.ForeignKeyConstraint(
                ['equipo_id'], ['equipos_ejecutores.id'],
                name='fk_coord_alcance_equipo', ondelete='CASCADE',
            ),
            sa.CheckConstraint(
                'equipo_id IS NOT NULL OR sede IS NOT NULL',
                name='ck_coord_alcance_objetivo',
            ),
        )
        op.create_index('ix_coordinador_alcances_instructor_id', 'coordinador_alcances', ['instructor_id'])
        op.create_index('ix_coordinador_alcances_equipo_id', 'coordinador_alcances', ['equipo_id'])
        op.create_index('ix_coordinador_alcances_sede', 'coordinador_alcances', ['sede'])


def downgrade():
    insp = sa.inspect(op.get_bind())
    if 'coordinador_alcances' in insp.get_table_names():
        op.drop_table('coordinador_alcances')
