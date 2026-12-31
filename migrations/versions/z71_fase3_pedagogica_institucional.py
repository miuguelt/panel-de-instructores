"""Fase 3: etapa productiva completa, bienestar cifrado, voceros, encuesta anónima, ENI y EPC."""

from alembic import op
import sqlalchemy as sa

revision = 'z71fase3pedagogica'
down_revision = 'z70fase1bcomiteriesgo'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('etapas_productivas') as batch_op:
        batch_op.add_column(sa.Column('gfpi_f023_url', sa.String(length=300), nullable=True))
        batch_op.add_column(sa.Column('sgva_contrato_id', sa.String(length=80), nullable=True))
        batch_op.add_column(sa.Column('fecha_fin_lectiva', sa.Date(), nullable=True))
        batch_op.add_column(sa.Column('alerta_vencimiento_estado', sa.String(length=25), nullable=True))

    with op.batch_alter_table('tareas') as batch_op:
        batch_op.add_column(sa.Column('competencia_codigo', sa.String(length=80), nullable=True))
        batch_op.add_column(sa.Column('rap_codigo', sa.String(length=80), nullable=True))
        batch_op.add_column(sa.Column('guia_gfpi_f135', sa.String(length=120), nullable=True))
        batch_op.add_column(
            sa.Column('sla_revision_dias_habiles', sa.Integer(), nullable=False, server_default='2')
        )

    with op.batch_alter_table('materiales_ficha') as batch_op:
        batch_op.add_column(sa.Column('competencia_codigo', sa.String(length=80), nullable=True))
        batch_op.add_column(sa.Column('rap_codigo', sa.String(length=80), nullable=True))
        batch_op.add_column(sa.Column('fase_proyecto', sa.String(length=60), nullable=True))

    op.create_table(
        'bitacoras_productiva',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('etapa_id', sa.Integer(), sa.ForeignKey('etapas_productivas.id'), nullable=False),
        sa.Column('numero', sa.Integer(), nullable=False),
        sa.Column('fecha_entrega', sa.Date(), nullable=True),
        sa.Column('estado', sa.String(length=25), nullable=False, server_default='pendiente'),
        sa.Column('observacion', sa.Text(), nullable=True),
        sa.Column('soporte_url', sa.String(length=300), nullable=True),
        sa.Column('creado_en', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('etapa_id', 'numero', name='uq_bitacora_etapa_numero'),
    )
    op.create_index('ix_bitacoras_productiva_etapa_id', 'bitacoras_productiva', ['etapa_id'])

    op.create_table(
        'bienestar_registros',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('ficha_id', sa.Integer(), sa.ForeignKey('fichas.id'), nullable=False),
        sa.Column('aprendiz_id', sa.Integer(), sa.ForeignKey('aprendices.id'), nullable=True),
        sa.Column('categoria', sa.String(length=60), nullable=False),
        sa.Column('confidencialidad', sa.String(length=30), nullable=False, server_default='restringida'),
        sa.Column('resumen_cifrado', sa.Text(), nullable=False),
        sa.Column('creado_por', sa.Integer(), sa.ForeignKey('instructores.id'), nullable=True),
        sa.Column('creado_en', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_bienestar_registros_ficha_id', 'bienestar_registros', ['ficha_id'])
    op.create_index('ix_bienestar_registros_aprendiz_id', 'bienestar_registros', ['aprendiz_id'])

    op.create_table(
        'voceros_ficha',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('ficha_id', sa.Integer(), sa.ForeignKey('fichas.id'), nullable=False),
        sa.Column('aprendiz_id', sa.Integer(), sa.ForeignKey('aprendices.id'), nullable=False),
        sa.Column('rol', sa.String(length=30), nullable=False),
        sa.Column('fecha_eleccion', sa.Date(), nullable=True),
        sa.Column('activo', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('creado_en', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('ficha_id', 'aprendiz_id', 'rol', name='uq_vocero_ficha_aprendiz_rol'),
    )
    op.create_index('ix_voceros_ficha_ficha_id', 'voceros_ficha', ['ficha_id'])
    op.create_index('ix_voceros_ficha_aprendiz_id', 'voceros_ficha', ['aprendiz_id'])

    op.create_table(
        'encuestas_docente_respuesta',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('ficha_id', sa.Integer(), sa.ForeignKey('fichas.id'), nullable=False),
        sa.Column('instructor_id', sa.Integer(), sa.ForeignKey('instructores.id'), nullable=False),
        sa.Column('periodo', sa.String(length=20), nullable=False),
        sa.Column('hash_participacion', sa.String(length=64), nullable=False),
        sa.Column('claridad', sa.Integer(), nullable=False),
        sa.Column('puntualidad', sa.Integer(), nullable=False),
        sa.Column('acompanamiento', sa.Integer(), nullable=False),
        sa.Column('comentario', sa.Text(), nullable=True),
        sa.Column('creado_en', sa.DateTime(), nullable=False),
        sa.UniqueConstraint(
            'ficha_id', 'instructor_id', 'periodo', 'hash_participacion',
            name='uq_encuesta_docente_participacion',
        ),
    )
    op.create_index('ix_encuestas_docente_respuesta_ficha_id', 'encuestas_docente_respuesta', ['ficha_id'])
    op.create_index(
        'ix_encuestas_docente_respuesta_instructor_id', 'encuestas_docente_respuesta', ['instructor_id']
    )

    op.create_table(
        'planes_eni',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('instructor_id', sa.Integer(), sa.ForeignKey('instructores.id'), nullable=False),
        sa.Column('vigencia', sa.Integer(), nullable=False),
        sa.Column('curso_titulo', sa.String(length=200), nullable=False),
        sa.Column('horas_meta', sa.Integer(), nullable=False, server_default='40'),
        sa.Column('horas_cumplidas', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('estado', sa.String(length=20), nullable=False, server_default='planeado'),
        sa.Column('evidencia_url', sa.String(length=300), nullable=True),
        sa.Column('creado_en', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_planes_eni_instructor_id', 'planes_eni', ['instructor_id'])

    op.create_table(
        'epc_registros',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('ficha_id', sa.Integer(), sa.ForeignKey('fichas.id'), nullable=False),
        sa.Column('elemento', sa.String(length=160), nullable=False),
        sa.Column('cantidad', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('estado', sa.String(length=20), nullable=False, server_default='operativo'),
        sa.Column('responsable', sa.String(length=120), nullable=True),
        sa.Column('fecha_verificacion', sa.Date(), nullable=True),
        sa.Column('observacion', sa.Text(), nullable=True),
        sa.Column('creado_en', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_epc_registros_ficha_id', 'epc_registros', ['ficha_id'])


def downgrade():
    op.drop_table('epc_registros')
    op.drop_table('planes_eni')
    op.drop_table('encuestas_docente_respuesta')
    op.drop_table('voceros_ficha')
    op.drop_table('bienestar_registros')
    op.drop_table('bitacoras_productiva')
    with op.batch_alter_table('materiales_ficha') as batch_op:
        batch_op.drop_column('fase_proyecto')
        batch_op.drop_column('rap_codigo')
        batch_op.drop_column('competencia_codigo')
    with op.batch_alter_table('tareas') as batch_op:
        batch_op.drop_column('sla_revision_dias_habiles')
        batch_op.drop_column('guia_gfpi_f135')
        batch_op.drop_column('rap_codigo')
        batch_op.drop_column('competencia_codigo')
    with op.batch_alter_table('etapas_productivas') as batch_op:
        batch_op.drop_column('alerta_vencimiento_estado')
        batch_op.drop_column('fecha_fin_lectiva')
        batch_op.drop_column('sgva_contrato_id')
        batch_op.drop_column('gfpi_f023_url')
