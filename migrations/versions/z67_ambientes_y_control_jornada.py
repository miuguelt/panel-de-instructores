"""Ambientes de formación, reservas puntuales, novedades y control de jornada.

Revision ID: z67ambientescontrol
Revises: z66horasvinculacion
Create Date: 2026-12-30 18:15:00
"""

from alembic import op
import sqlalchemy as sa


revision = 'z67ambientescontrol'
down_revision = 'z66horasvinculacion'
branch_labels = None
depends_on = None


def _inspector():
    return sa.inspect(op.get_bind())


def _columnas(tabla: str) -> set[str]:
    return {col['name'] for col in _inspector().get_columns(tabla)}


def _indices(tabla: str) -> set[str]:
    return {ix['name'] for ix in _inspector().get_indexes(tabla)}


def upgrade():
    tablas = set(_inspector().get_table_names())

    if 'ambientes' not in tablas:
        op.create_table(
            'ambientes',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('codigo', sa.String(length=40), nullable=True),
            sa.Column('nombre', sa.String(length=120), nullable=False),
            sa.Column('sede', sa.String(length=120), nullable=True),
            sa.Column('bloque', sa.String(length=80), nullable=True),
            sa.Column('piso', sa.String(length=40), nullable=True),
            sa.Column('tipo', sa.String(length=30), nullable=False, server_default='aula'),
            sa.Column('capacidad', sa.Integer(), nullable=True),
            sa.Column('dotacion', sa.String(length=300), nullable=True),
            sa.Column('estado', sa.String(length=20), nullable=False, server_default='disponible'),
            sa.Column('observaciones', sa.String(length=400), nullable=True),
            sa.Column('creado_por_id', sa.Integer(), nullable=True),
            sa.Column('creado_en', sa.DateTime(), nullable=False),
            sa.Column('actualizado_en', sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(['creado_por_id'], ['instructores.id'], ondelete='SET NULL', name='fk_ambiente_creado_por'),
            sa.CheckConstraint(
                "tipo IN ('aula', 'sala_sistemas', 'laboratorio', 'taller', 'auditorio', 'biblioteca', 'externo', 'virtual')",
                name='ck_ambiente_tipo',
            ),
            sa.CheckConstraint(
                "estado IN ('disponible', 'mantenimiento', 'inactivo')",
                name='ck_ambiente_estado',
            ),
            sa.CheckConstraint('capacidad IS NULL OR capacidad > 0', name='ck_ambiente_capacidad'),
        )
        op.create_index('ix_ambientes_codigo', 'ambientes', ['codigo'], unique=False)
        op.create_index('ix_ambientes_estado_sede_nombre', 'ambientes', ['estado', 'sede', 'nombre'], unique=False)

    if 'reservas_ambientes' not in tablas:
        op.create_table(
            'reservas_ambientes',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('ambiente_id', sa.Integer(), nullable=False),
            sa.Column('fecha', sa.Date(), nullable=False),
            sa.Column('jornada', sa.String(length=10), nullable=False),
            sa.Column('tipo_actividad', sa.String(length=30), nullable=False, server_default='reunion'),
            sa.Column('titulo', sa.String(length=160), nullable=False),
            sa.Column('motivo', sa.String(length=300), nullable=True),
            sa.Column('ficha_id', sa.Integer(), nullable=True),
            sa.Column('solicitante_id', sa.Integer(), nullable=True),
            sa.Column('estado', sa.String(length=20), nullable=False, server_default='activa'),
            sa.Column('cancelada_por_id', sa.Integer(), nullable=True),
            sa.Column('cancelada_en', sa.DateTime(), nullable=True),
            sa.Column('motivo_cancelacion', sa.String(length=300), nullable=True),
            sa.Column('creado_en', sa.DateTime(), nullable=False),
            sa.Column('actualizado_en', sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(['ambiente_id'], ['ambientes.id'], ondelete='CASCADE', name='fk_reserva_ambiente'),
            sa.ForeignKeyConstraint(['ficha_id'], ['fichas.id'], ondelete='SET NULL', name='fk_reserva_ficha'),
            sa.ForeignKeyConstraint(['solicitante_id'], ['instructores.id'], ondelete='SET NULL', name='fk_reserva_solicitante'),
            sa.ForeignKeyConstraint(['cancelada_por_id'], ['instructores.id'], ondelete='SET NULL', name='fk_reserva_cancelada_por'),
            sa.CheckConstraint("jornada IN ('manana', 'tarde', 'noche')", name='ck_reserva_jornada'),
            sa.CheckConstraint("estado IN ('activa', 'cancelada')", name='ck_reserva_estado'),
        )
        op.create_index('ix_reservas_ambientes_ambiente_id', 'reservas_ambientes', ['ambiente_id'], unique=False)
        op.create_index('ix_reservas_ambientes_fecha', 'reservas_ambientes', ['fecha'], unique=False)
        op.create_index('ix_reservas_ambientes_ficha_id', 'reservas_ambientes', ['ficha_id'], unique=False)
        op.create_index('ix_reservas_ambientes_solicitante_id', 'reservas_ambientes', ['solicitante_id'], unique=False)
        op.create_index('ix_reserva_amb_fecha_jornada', 'reservas_ambientes', ['ambiente_id', 'fecha', 'jornada', 'estado'], unique=False)

    if 'novedades_ambientes' not in tablas:
        op.create_table(
            'novedades_ambientes',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('ambiente_id', sa.Integer(), nullable=False),
            sa.Column('reportado_por_id', sa.Integer(), nullable=True),
            sa.Column('categoria', sa.String(length=30), nullable=False, server_default='equipos'),
            sa.Column('severidad', sa.String(length=20), nullable=False, server_default='media'),
            sa.Column('descripcion', sa.String(length=500), nullable=False),
            sa.Column('estado', sa.String(length=20), nullable=False, server_default='abierta'),
            sa.Column('resolucion', sa.String(length=400), nullable=True),
            sa.Column('resuelto_por_id', sa.Integer(), nullable=True),
            sa.Column('creado_en', sa.DateTime(), nullable=False),
            sa.Column('resuelto_en', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['ambiente_id'], ['ambientes.id'], ondelete='CASCADE', name='fk_novedad_ambiente'),
            sa.ForeignKeyConstraint(['reportado_por_id'], ['instructores.id'], ondelete='SET NULL', name='fk_novedad_reportado_por'),
            sa.ForeignKeyConstraint(['resuelto_por_id'], ['instructores.id'], ondelete='SET NULL', name='fk_novedad_resuelto_por'),
            sa.CheckConstraint("severidad IN ('baja', 'media', 'alta')", name='ck_novedad_amb_severidad'),
            sa.CheckConstraint("estado IN ('abierta', 'en_atencion', 'resuelta')", name='ck_novedad_amb_estado'),
        )
        op.create_index('ix_novedades_ambientes_ambiente_id', 'novedades_ambientes', ['ambiente_id'], unique=False)
        op.create_index('ix_novedades_ambientes_reportado_por_id', 'novedades_ambientes', ['reportado_por_id'], unique=False)
        op.create_index('ix_novedades_ambientes_creado_en', 'novedades_ambientes', ['creado_en'], unique=False)
        op.create_index('ix_novedad_amb_estado', 'novedades_ambientes', ['ambiente_id', 'estado', 'severidad'], unique=False)

    if 'fichas' in tablas:
        cols_ficha = _columnas('fichas')
        if 'ambiente_id' not in cols_ficha:
            with op.batch_alter_table('fichas') as batch_op:
                batch_op.add_column(sa.Column('ambiente_id', sa.Integer(), nullable=True))
                batch_op.create_foreign_key('fk_ficha_ambiente', 'ambientes', ['ambiente_id'], ['id'], ondelete='SET NULL')
        if 'ix_fichas_ambiente_id' not in _indices('fichas'):
            op.create_index('ix_fichas_ambiente_id', 'fichas', ['ambiente_id'], unique=False)

    if 'asignaciones_programacion' in tablas:
        cols_asig = _columnas('asignaciones_programacion')
        with op.batch_alter_table('asignaciones_programacion') as batch_op:
            if 'ambiente_id' not in cols_asig:
                batch_op.add_column(sa.Column('ambiente_id', sa.Integer(), nullable=True))
                batch_op.create_foreign_key('fk_asig_prog_ambiente', 'ambientes', ['ambiente_id'], ['id'], ondelete='SET NULL')
            if 'permitir_compartir_ambiente' not in cols_asig:
                batch_op.add_column(
                    sa.Column('permitir_compartir_ambiente', sa.Boolean(), nullable=False, server_default=sa.false()),
                )
            if 'motivo_ambiente_compartido' not in cols_asig:
                batch_op.add_column(sa.Column('motivo_ambiente_compartido', sa.String(length=300), nullable=True))
        ix_asig = _indices('asignaciones_programacion')
        if 'ix_asignaciones_programacion_ambiente_id' not in ix_asig:
            op.create_index('ix_asignaciones_programacion_ambiente_id', 'asignaciones_programacion', ['ambiente_id'], unique=False)
        if 'ix_asig_amb_jornada_fechas' not in ix_asig:
            op.create_index(
                'ix_asig_amb_jornada_fechas',
                'asignaciones_programacion',
                ['ambiente_id', 'jornada', 'fecha_inicio', 'fecha_fin'],
                unique=False,
            )

    if 'sesiones_asistencia' in tablas:
        cols_ses = _columnas('sesiones_asistencia')
        with op.batch_alter_table('sesiones_asistencia') as batch_op:
            if 'jornada' not in cols_ses:
                batch_op.add_column(sa.Column('jornada', sa.String(length=10), nullable=True))
            if 'ambiente_id' not in cols_ses:
                batch_op.add_column(sa.Column('ambiente_id', sa.Integer(), nullable=True))
                batch_op.create_foreign_key('fk_sesion_ambiente', 'ambientes', ['ambiente_id'], ['id'], ondelete='SET NULL')
            if 'ambiente_texto' not in cols_ses:
                batch_op.add_column(sa.Column('ambiente_texto', sa.String(length=150), nullable=True))
            if 'ambiente_programado_id' not in cols_ses:
                batch_op.add_column(sa.Column('ambiente_programado_id', sa.Integer(), nullable=True))
                batch_op.create_foreign_key('fk_sesion_ambiente_prog', 'ambientes', ['ambiente_programado_id'], ['id'], ondelete='SET NULL')
            if 'cambio_ambiente' not in cols_ses:
                batch_op.add_column(
                    sa.Column('cambio_ambiente', sa.Boolean(), nullable=False, server_default=sa.false()),
                )
            if 'motivo_cambio_ambiente' not in cols_ses:
                batch_op.add_column(sa.Column('motivo_cambio_ambiente', sa.String(length=300), nullable=True))
            if 'registrado_por_id' not in cols_ses:
                batch_op.add_column(sa.Column('registrado_por_id', sa.Integer(), nullable=True))
                batch_op.create_foreign_key('fk_sesion_registrado_por', 'instructores', ['registrado_por_id'], ['id'], ondelete='SET NULL')
            if 'actualizado_por_id' not in cols_ses:
                batch_op.add_column(sa.Column('actualizado_por_id', sa.Integer(), nullable=True))
                batch_op.create_foreign_key('fk_sesion_actualizado_por', 'instructores', ['actualizado_por_id'], ['id'], ondelete='SET NULL')
            if 'actualizada_en' not in cols_ses:
                batch_op.add_column(sa.Column('actualizada_en', sa.DateTime(), nullable=True))
        ix_ses = _indices('sesiones_asistencia')
        if 'ix_sesiones_asistencia_ambiente_id' not in ix_ses:
            op.create_index('ix_sesiones_asistencia_ambiente_id', 'sesiones_asistencia', ['ambiente_id'], unique=False)
        if 'ix_sesiones_asistencia_registrado_por_id' not in ix_ses:
            op.create_index('ix_sesiones_asistencia_registrado_por_id', 'sesiones_asistencia', ['registrado_por_id'], unique=False)


def downgrade():
    tablas = set(_inspector().get_table_names())

    if 'sesiones_asistencia' in tablas:
        ix_ses = _indices('sesiones_asistencia')
        for nombre_ix in ('ix_sesiones_asistencia_registrado_por_id', 'ix_sesiones_asistencia_ambiente_id'):
            if nombre_ix in ix_ses:
                op.drop_index(nombre_ix, table_name='sesiones_asistencia')
        cols_ses = _columnas('sesiones_asistencia')
        with op.batch_alter_table('sesiones_asistencia') as batch_op:
            for fk in ('fk_sesion_actualizado_por', 'fk_sesion_registrado_por', 'fk_sesion_ambiente_prog', 'fk_sesion_ambiente'):
                try:
                    batch_op.drop_constraint(fk, type_='foreignkey')
                except Exception:
                    pass
            for col in (
                'actualizada_en',
                'actualizado_por_id',
                'registrado_por_id',
                'motivo_cambio_ambiente',
                'cambio_ambiente',
                'ambiente_programado_id',
                'ambiente_texto',
                'ambiente_id',
                'jornada',
            ):
                if col in cols_ses:
                    batch_op.drop_column(col)

    if 'asignaciones_programacion' in tablas:
        ix_asig = _indices('asignaciones_programacion')
        for nombre_ix in ('ix_asig_amb_jornada_fechas', 'ix_asignaciones_programacion_ambiente_id'):
            if nombre_ix in ix_asig:
                op.drop_index(nombre_ix, table_name='asignaciones_programacion')
        cols_asig = _columnas('asignaciones_programacion')
        with op.batch_alter_table('asignaciones_programacion') as batch_op:
            try:
                batch_op.drop_constraint('fk_asig_prog_ambiente', type_='foreignkey')
            except Exception:
                pass
            for col in ('motivo_ambiente_compartido', 'permitir_compartir_ambiente', 'ambiente_id'):
                if col in cols_asig:
                    batch_op.drop_column(col)

    if 'fichas' in tablas:
        if 'ix_fichas_ambiente_id' in _indices('fichas'):
            op.drop_index('ix_fichas_ambiente_id', table_name='fichas')
        if 'ambiente_id' in _columnas('fichas'):
            with op.batch_alter_table('fichas') as batch_op:
                try:
                    batch_op.drop_constraint('fk_ficha_ambiente', type_='foreignkey')
                except Exception:
                    pass
                batch_op.drop_column('ambiente_id')

    for tabla in ('novedades_ambientes', 'reservas_ambientes', 'ambientes'):
        if tabla in tablas:
            op.drop_table(tabla)
