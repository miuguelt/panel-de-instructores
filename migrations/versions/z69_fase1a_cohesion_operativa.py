"""Fase 1A: excepciones auditadas de horas, origen de programación de competencias y actividades complementarias.

Revision ID: z69fase1acohesion
Revises: z68fase0estabilizacion
Create Date: 2026-12-31 09:30:00
"""

from alembic import op
import sqlalchemy as sa


revision = 'z69fase1acohesion'
down_revision = 'z68fase0estabilizacion'
branch_labels = None
depends_on = None


def _inspector():
    return sa.inspect(op.get_bind())


def _tablas() -> set[str]:
    return set(_inspector().get_table_names())


def _columnas(tabla: str) -> set[str]:
    return {col['name'] for col in _inspector().get_columns(tabla)}


def _indices(tabla: str) -> set[str]:
    return {ix['name'] for ix in _inspector().get_indexes(tabla)}


def upgrade():
    tablas = _tablas()
    if 'asignaciones_programacion' in tablas:
        cols_asig = _columnas('asignaciones_programacion')
        with op.batch_alter_table('asignaciones_programacion') as batch_op:
            if 'excepcion_horas' not in cols_asig:
                batch_op.add_column(sa.Column(
                    'excepcion_horas', sa.Boolean(), nullable=False, server_default=sa.false(),
                ))
            if 'motivo_excepcion_horas' not in cols_asig:
                batch_op.add_column(sa.Column('motivo_excepcion_horas', sa.String(length=300), nullable=True))
            if 'excepcion_autorizada_por_id' not in cols_asig:
                batch_op.add_column(sa.Column('excepcion_autorizada_por_id', sa.Integer(), nullable=True))
                batch_op.create_foreign_key(
                    'fk_asig_prog_exc_autorizada_por',
                    'instructores',
                    ['excepcion_autorizada_por_id'],
                    ['id'],
                    ondelete='SET NULL',
                )

    if 'fichas_competencias_programacion' in tablas:
        cols_comp = _columnas('fichas_competencias_programacion')
        if 'origen_programacion' not in cols_comp:
            with op.batch_alter_table('fichas_competencias_programacion') as batch_op:
                batch_op.add_column(sa.Column(
                    'origen_programacion', sa.String(length=20), nullable=False, server_default='manual',
                ))

    if 'actividades_complementarias_instructor' not in tablas:
        op.create_table(
            'actividades_complementarias_instructor',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column(
                'instructor_id',
                sa.Integer(),
                sa.ForeignKey('instructores.id', ondelete='CASCADE'),
                nullable=False,
            ),
            sa.Column('fecha_inicio', sa.Date(), nullable=False),
            sa.Column('fecha_fin', sa.Date(), nullable=False),
            sa.Column('tipo', sa.String(length=40), nullable=False),
            sa.Column('horas_semana', sa.Float(), nullable=False),
            sa.Column('descripcion', sa.String(length=300), nullable=True),
            sa.Column(
                'creado_por_id',
                sa.Integer(),
                sa.ForeignKey('instructores.id', ondelete='SET NULL'),
                nullable=True,
            ),
            sa.Column('creado_en', sa.DateTime(), nullable=False),
            sa.CheckConstraint('fecha_fin >= fecha_inicio', name='ck_act_comp_fechas'),
            sa.CheckConstraint('horas_semana > 0 AND horas_semana <= 42.5', name='ck_act_comp_horas'),
        )
    ix_comp = _indices('actividades_complementarias_instructor')
    for nombre, cols in (
        ('ix_act_comp_instructor_id', ['instructor_id']),
        ('ix_act_comp_fecha_inicio', ['fecha_inicio']),
        ('ix_act_comp_fecha_fin', ['fecha_fin']),
    ):
        if nombre not in ix_comp:
            op.create_index(nombre, 'actividades_complementarias_instructor', cols)


def downgrade():
    tablas = _tablas()
    if 'actividades_complementarias_instructor' in tablas:
        op.drop_table('actividades_complementarias_instructor')

    if 'fichas_competencias_programacion' in tablas:
        cols_comp = _columnas('fichas_competencias_programacion')
        if 'origen_programacion' in cols_comp:
            with op.batch_alter_table('fichas_competencias_programacion') as batch_op:
                batch_op.drop_column('origen_programacion')

    if 'asignaciones_programacion' in tablas:
        cols_asig = _columnas('asignaciones_programacion')
        with op.batch_alter_table('asignaciones_programacion') as batch_op:
            if 'excepcion_autorizada_por_id' in cols_asig:
                batch_op.drop_constraint('fk_asig_prog_exc_autorizada_por', type_='foreignkey')
                batch_op.drop_column('excepcion_autorizada_por_id')
            if 'motivo_excepcion_horas' in cols_asig:
                batch_op.drop_column('motivo_excepcion_horas')
            if 'excepcion_horas' in cols_asig:
                batch_op.drop_column('excepcion_horas')
