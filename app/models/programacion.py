"""Asignaciones de programación: qué instructor orienta qué competencia, en qué ficha y cuándo."""

import sqlalchemy as sa

from app import db
from app.helpers import utc_now

# Días de la semana como máscara de bits (lunes=0 ... sábado=5). El domingo no se programa.
DIAS_SEMANA = (
    (0, 'L', 'Lunes'), (1, 'M', 'Martes'), (2, 'X', 'Miércoles'),
    (3, 'J', 'Jueves'), (4, 'V', 'Viernes'), (5, 'S', 'Sábado'),
)
MASCARA_LUNES_A_VIERNES = 0b011111
MASCARA_MAXIMA = 0b111111

JORNADAS = {'manana': 'Mañana', 'tarde': 'Tarde', 'noche': 'Noche'}
HORAS_POR_JORNADA = {'manana': 6.0, 'tarde': 6.0, 'noche': 4.0}


class AsignacionProgramacion(db.Model):
    __tablename__ = 'asignaciones_programacion'

    id = db.Column(db.Integer, primary_key=True)
    instructor_id = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=False, index=True)
    ficha_id = db.Column(db.Integer, db.ForeignKey('fichas.id'), nullable=False, index=True)
    competencia = db.Column(db.String(300), nullable=True)
    es_apoyo_transversal = db.Column(db.Boolean, nullable=False, default=False, server_default=sa.false())
    permitir_traslape_ficha = db.Column(db.Boolean, nullable=False, default=False, server_default=sa.false())
    ambiente_id = db.Column(
        db.Integer,
        db.ForeignKey('ambientes.id', ondelete='SET NULL', name='fk_asig_prog_ambiente'),
        nullable=True,
        index=True,
    )
    permitir_compartir_ambiente = db.Column(db.Boolean, nullable=False, default=False, server_default=sa.false())
    motivo_ambiente_compartido = db.Column(db.String(300), nullable=True)
    fecha_inicio = db.Column(db.Date, nullable=False, index=True)
    fecha_fin = db.Column(db.Date, nullable=False, index=True)
    dias_semana = db.Column(db.Integer, nullable=False, default=MASCARA_LUNES_A_VIERNES)
    jornada = db.Column(db.String(10), nullable=False, default='manana')
    horas_sesion = db.Column(db.Float, nullable=True)
    observacion = db.Column(db.String(300), nullable=True)
    excepcion_horas = db.Column(db.Boolean, nullable=False, default=False, server_default=sa.false())
    motivo_excepcion_horas = db.Column(db.String(300), nullable=True)
    excepcion_autorizada_por_id = db.Column(
        db.Integer,
        db.ForeignKey('instructores.id', ondelete='SET NULL', name='fk_asig_prog_exc_autorizada_por'),
        nullable=True,
    )
    creado_por_id = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=True)
    creado_en = db.Column(db.DateTime, nullable=False, default=utc_now)
    actualizado_en = db.Column(db.DateTime, nullable=False, default=utc_now, onupdate=utc_now)

    instructor = db.relationship('Instructor', foreign_keys=[instructor_id],
                                 backref=db.backref('asignaciones', lazy='dynamic'))
    creado_por = db.relationship('Instructor', foreign_keys=[creado_por_id])
    excepcion_autorizada_por = db.relationship('Instructor', foreign_keys=[excepcion_autorizada_por_id])
    ficha = db.relationship('Ficha', backref=db.backref(
        'asignaciones_programacion', lazy='dynamic', cascade='all, delete-orphan'))
    ambiente = db.relationship(
        'Ambiente',
        foreign_keys=[ambiente_id],
        backref=db.backref('asignaciones_programacion', lazy='dynamic'),
    )

    __table_args__ = (
        db.CheckConstraint('fecha_fin >= fecha_inicio', name='ck_asignacion_fechas'),
        db.CheckConstraint('dias_semana > 0 AND dias_semana < 64', name='ck_asignacion_dias'),
        db.CheckConstraint("jornada IN ('manana', 'tarde', 'noche')", name='ck_asignacion_jornada'),
        db.CheckConstraint(
            'horas_sesion IS NULL OR (horas_sesion > 0 AND horas_sesion <= 24)',
            name='ck_asignacion_horas_sesion',
        ),
        db.Index('ix_asig_inst_jornada_fechas', 'instructor_id', 'jornada', 'fecha_inicio', 'fecha_fin'),
        db.Index('ix_asig_ficha_fechas', 'ficha_id', 'fecha_inicio', 'fecha_fin'),
        db.Index('ix_asig_amb_jornada_fechas', 'ambiente_id', 'jornada', 'fecha_inicio', 'fecha_fin'),
    )

    def incluye_dia(self, dia_semana: int) -> bool:
        """Indica si el día (0=lunes) está marcado en la máscara."""
        return 0 <= dia_semana <= 5 and bool(self.dias_semana & (1 << dia_semana))

    @property
    def jornada_etiqueta(self) -> str:
        return JORNADAS.get(self.jornada, self.jornada)

    @property
    def ambiente_efectivo(self):
        """Ambiente explícito del bloque o, si no se definió, el habitual de la ficha."""
        if self.ambiente_id is not None:
            if self.ambiente is not None and self.ambiente.id == self.ambiente_id:
                return self.ambiente
            from app.models.ambiente import Ambiente
            return db.session.get(Ambiente, self.ambiente_id)
        return self.ficha.ambiente if self.ficha is not None else None

    @property
    def ambiente_efectivo_id(self):
        """ID del ambiente efectivo (explícito o heredado de la ficha)."""
        if self.ambiente_id is not None:
            return self.ambiente_id
        return self.ficha.ambiente_id if self.ficha is not None else None

    @property
    def horas_sesion_efectivas(self) -> float:
        """Horas por sesión: valor puntual si existe o duración estándar de la jornada."""
        if self.horas_sesion is not None and self.horas_sesion > 0:
            return float(self.horas_sesion)
        return float(HORAS_POR_JORNADA.get(self.jornada, 6.0))

    @property
    def dias_etiqueta(self) -> str:
        return ' '.join(letra for bit, letra, _ in DIAS_SEMANA if self.dias_semana & (1 << bit))

    @property
    def etiqueta_competencia(self) -> str:
        """Etiqueta legible de competencia o apoyo cuando la asignación no detalla competencia."""
        if self.competencia and self.competencia.strip():
            return self.competencia
        return 'Apoyo transversal' if self.es_apoyo_transversal else 'Formación en ficha'


ACCIONES_CAMBIO_PROGRAMACION = {
    'crear': 'Creación',
    'editar': 'Edición',
    'liberar_tramo': 'Tramo liberado',
    'reemplazar': 'Reemplazo',
    'eliminar': 'Eliminación',
    'copiar_bloque': 'Copia de periodo',
    'intercambiar': 'Intercambio',
    'duplicar': 'Duplicación',
}


class CambioProgramacion(db.Model):
    """Bitácora persistente de cambios realizados sobre la programación de instructores."""

    __tablename__ = 'cambios_programacion'

    id = db.Column(db.Integer, primary_key=True)
    asignacion_id = db.Column(
        db.Integer,
        db.ForeignKey('asignaciones_programacion.id', ondelete='SET NULL', name='fk_cambio_prog_asignacion'),
        nullable=True, index=True,
    )
    equipo_id = db.Column(
        db.Integer,
        db.ForeignKey('equipos_ejecutores.id', ondelete='SET NULL', name='fk_cambio_prog_equipo'),
        nullable=True, index=True,
    )
    ficha_id = db.Column(
        db.Integer,
        db.ForeignKey('fichas.id', ondelete='SET NULL', name='fk_cambio_prog_ficha'),
        nullable=True, index=True,
    )
    instructor_id = db.Column(
        db.Integer,
        db.ForeignKey('instructores.id', ondelete='SET NULL', name='fk_cambio_prog_instructor'),
        nullable=True, index=True,
    )
    instructor_anterior_id = db.Column(
        db.Integer,
        db.ForeignKey('instructores.id', ondelete='SET NULL', name='fk_cambio_prog_inst_anterior'),
        nullable=True, index=True,
    )
    accion = db.Column(db.String(30), nullable=False, index=True)
    actor_id = db.Column(
        db.Integer,
        db.ForeignKey('instructores.id', ondelete='SET NULL', name='fk_cambio_prog_actor'),
        nullable=True, index=True,
    )
    actor_rol = db.Column(db.String(20), nullable=False, default='lider')
    resumen = db.Column(db.String(300), nullable=False)
    motivo = db.Column(db.String(300), nullable=True)
    antes_json = db.Column(db.JSON, nullable=True)
    despues_json = db.Column(db.JSON, nullable=True)
    creado_en = db.Column(db.DateTime, nullable=False, default=utc_now, index=True)
    revisado_en = db.Column(db.DateTime, nullable=True, index=True)
    revisado_por_id = db.Column(
        db.Integer,
        db.ForeignKey('instructores.id', ondelete='SET NULL', name='fk_cambio_prog_revisado_por'),
        nullable=True,
    )

    asignacion = db.relationship('AsignacionProgramacion', foreign_keys=[asignacion_id])
    equipo = db.relationship('EquipoEjecutor', foreign_keys=[equipo_id])
    ficha = db.relationship('Ficha', foreign_keys=[ficha_id])
    instructor = db.relationship('Instructor', foreign_keys=[instructor_id])
    instructor_anterior = db.relationship('Instructor', foreign_keys=[instructor_anterior_id])
    actor = db.relationship('Instructor', foreign_keys=[actor_id])
    revisado_por = db.relationship('Instructor', foreign_keys=[revisado_por_id])

    @property
    def pendiente_revision(self) -> bool:
        """Indica si el cambio aún no ha sido marcado como revisado por coordinación."""
        return self.revisado_en is None

    @property
    def accion_etiqueta(self) -> str:
        """Etiqueta legible en español de la acción registrada."""
        return ACCIONES_CAMBIO_PROGRAMACION.get(self.accion, self.accion)


TIPOS_ACTIVIDAD_COMPLEMENTARIA = {
    'planeacion': 'Planeación pedagógica y guías',
    'evaluacion': 'Evaluación y seguimiento de aprendices',
    'comite': 'Comité de evaluación y seguimiento',
    'investigacion': 'Investigación aplicada / SENNOVA',
    'permiso_sindical': 'Permiso sindical (Concepto 43348/2026)',
    'bienestar': 'Bienestar y acompañamiento',
    'otra': 'Otra actividad complementaria',
}


class ActividadComplementariaInstructor(db.Model):
    """Dedicación semanal complementaria (hasta 10,5 h según Res. 0642/2004) o permiso sindical."""

    __tablename__ = 'actividades_complementarias_instructor'

    id = db.Column(db.Integer, primary_key=True)
    instructor_id = db.Column(
        db.Integer,
        db.ForeignKey('instructores.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    fecha_inicio = db.Column(db.Date, nullable=False, index=True)
    fecha_fin = db.Column(db.Date, nullable=False, index=True)
    tipo = db.Column(db.String(40), nullable=False)
    horas_semana = db.Column(db.Float, nullable=False)
    descripcion = db.Column(db.String(300), nullable=True)
    creado_por_id = db.Column(
        db.Integer,
        db.ForeignKey('instructores.id', ondelete='SET NULL'),
        nullable=True,
    )
    creado_en = db.Column(db.DateTime, nullable=False, default=utc_now)

    instructor = db.relationship(
        'Instructor',
        foreign_keys=[instructor_id],
        backref=db.backref('actividades_complementarias', lazy='dynamic', cascade='all, delete-orphan'),
    )
    creado_por = db.relationship('Instructor', foreign_keys=[creado_por_id])

    __table_args__ = (
        db.CheckConstraint('fecha_fin >= fecha_inicio', name='ck_act_comp_fechas'),
        db.CheckConstraint('horas_semana > 0 AND horas_semana <= 42.5', name='ck_act_comp_horas'),
    )

    @property
    def etiqueta_tipo(self) -> str:
        return TIPOS_ACTIVIDAD_COMPLEMENTARIA.get(self.tipo, self.tipo)


