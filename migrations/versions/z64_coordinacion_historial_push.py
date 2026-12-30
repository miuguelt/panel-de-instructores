"""Bitácora de cambios en programación y Web Push para instructores y coordinación.

Revision ID: z64coordhistorialpush
Revises: z63googlecatalogo
Create Date: 2026-12-30 12:00:00
"""

from alembic import op
import sqlalchemy as sa


revision = 'z64coordhistorialpush'
down_revision = 'z63googlecatalogo'
branch_labels = None
depends_on = None


def _inspector():
    return sa.inspect(op.get_bind())


def upgrade():
    tablas = set(_inspector().get_table_names())
    if 'cambios_programacion' not in tablas:
        op.create_table(
            'cambios_programacion',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column(
                'asignacion_id', sa.Integer(),
                sa.ForeignKey('asignaciones_programacion.id', ondelete='SET NULL', name='fk_cambio_prog_asignacion'),
                nullable=True,
            ),
            sa.Column(
                'equipo_id', sa.Integer(),
                sa.ForeignKey('equipos_ejecutores.id', ondelete='SET NULL', name='fk_cambio_prog_equipo'),
                nullable=True,
            ),
            sa.Column(
                'ficha_id', sa.Integer(),
                sa.ForeignKey('fichas.id', ondelete='SET NULL', name='fk_cambio_prog_ficha'),
                nullable=True,
            ),
            sa.Column(
                'instructor_id', sa.Integer(),
                sa.ForeignKey('instructores.id', ondelete='SET NULL', name='fk_cambio_prog_instructor'),
                nullable=True,
            ),
            sa.Column(
                'instructor_anterior_id', sa.Integer(),
                sa.ForeignKey('instructores.id', ondelete='SET NULL', name='fk_cambio_prog_inst_anterior'),
                nullable=True,
            ),
            sa.Column('accion', sa.String(30), nullable=False),
            sa.Column(
                'actor_id', sa.Integer(),
                sa.ForeignKey('instructores.id', ondelete='SET NULL', name='fk_cambio_prog_actor'),
                nullable=True,
            ),
            sa.Column('actor_rol', sa.String(20), nullable=False, server_default='lider'),
            sa.Column('resumen', sa.String(300), nullable=False),
            sa.Column('motivo', sa.String(300), nullable=True),
            sa.Column('antes_json', sa.JSON(), nullable=True),
            sa.Column('despues_json', sa.JSON(), nullable=True),
            sa.Column('creado_en', sa.DateTime(), nullable=False),
            sa.Column('revisado_en', sa.DateTime(), nullable=True),
            sa.Column(
                'revisado_por_id', sa.Integer(),
                sa.ForeignKey('instructores.id', ondelete='SET NULL', name='fk_cambio_prog_revisado_por'),
                nullable=True,
            ),
        )
        for col in (
            'asignacion_id', 'equipo_id', 'ficha_id', 'instructor_id',
            'instructor_anterior_id', 'accion', 'actor_id', 'creado_en', 'revisado_en',
        ):
            op.create_index(f'ix_cambios_programacion_{col}', 'cambios_programacion', [col])

    if 'instructor_push_subscriptions' not in tablas:
        op.create_table(
            'instructor_push_subscriptions',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column(
                'instructor_id', sa.Integer(),
                sa.ForeignKey('instructores.id', ondelete='CASCADE', name='fk_inst_push_sub_instructor'),
                nullable=False,
            ),
            sa.Column('endpoint_hash', sa.String(64), nullable=False, unique=True),
            sa.Column('endpoint_cifrado', sa.Text(), nullable=False),
            sa.Column('p256dh_cifrado', sa.Text(), nullable=False),
            sa.Column('auth_cifrado', sa.Text(), nullable=False),
            sa.Column('creada_en', sa.DateTime(), nullable=False),
            sa.Column('actualizada_en', sa.DateTime(), nullable=False),
        )
        op.create_index(
            'ix_instructor_push_subscriptions_instructor_id',
            'instructor_push_subscriptions', ['instructor_id'],
        )

    if 'instructor_push_dispatches' not in tablas:
        op.create_table(
            'instructor_push_dispatches',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column(
                'notificacion_id', sa.Integer(),
                sa.ForeignKey('notificaciones.id', ondelete='CASCADE', name='fk_inst_push_disp_notif'),
                nullable=False,
            ),
            sa.Column(
                'instructor_id', sa.Integer(),
                sa.ForeignKey('instructores.id', ondelete='CASCADE', name='fk_inst_push_disp_instructor'),
                nullable=False,
            ),
            sa.Column(
                'suscripcion_id', sa.Integer(),
                sa.ForeignKey('instructor_push_subscriptions.id', ondelete='SET NULL', name='fk_inst_push_disp_susc'),
                nullable=True,
            ),
            sa.Column('estado', sa.String(20), nullable=False, server_default='pendiente'),
            sa.Column('intentos', sa.Integer(), nullable=False, server_default='0'),
            sa.Column('disponible_en', sa.DateTime(), nullable=False),
            sa.Column('creado_en', sa.DateTime(), nullable=False),
            sa.Column('enviado_en', sa.DateTime(), nullable=True),
            sa.Column('ultimo_error', sa.String(80), nullable=True),
            sa.UniqueConstraint(
                'notificacion_id', 'suscripcion_id', name='uq_inst_push_dispatch_notif_susc',
            ),
        )
        for col in ('notificacion_id', 'instructor_id', 'suscripcion_id', 'estado', 'disponible_en'):
            op.create_index(f'ix_instructor_push_dispatches_{col}', 'instructor_push_dispatches', [col])


def downgrade():
    tablas = set(_inspector().get_table_names())
    for tabla in ('instructor_push_dispatches', 'instructor_push_subscriptions', 'cambios_programacion'):
        if tabla in tablas:
            op.drop_table(tabla)
