from app import db
from app.helpers import utc_now


# Modalidades de trabajo de una tarea.
#   evidencia -> el aprendiz entrega algo (archivo y/o enlace) desde su panel.
#   clase     -> la actividad se revisa presencialmente; el instructor aprueba
#                en el sistema y el aprendiz no sube nada.
MODALIDAD_EVIDENCIA = 'evidencia'
MODALIDAD_CLASE = 'clase'
MODALIDADES_TAREA = (MODALIDAD_EVIDENCIA, MODALIDAD_CLASE)


class Tarea(db.Model):
    __tablename__ = 'tareas'

    id = db.Column(db.Integer, primary_key=True)
    ficha_id = db.Column(db.Integer, db.ForeignKey('fichas.id'), nullable=False, index=True)
    corte_id = db.Column(db.Integer, db.ForeignKey('cortes.id'), nullable=True, index=True)
    instructor_id = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=False, index=True)
    titulo = db.Column(db.String(200), nullable=False)
    descripcion = db.Column(db.Text, nullable=True)
    enlace_externo = db.Column(db.String(500), nullable=True)
    material_apoyo_url = db.Column(db.String(500), nullable=True)
    fecha_limite = db.Column(db.DateTime, nullable=True)
    requiere_archivo = db.Column(db.Boolean, default=True)
    modalidad = db.Column(
        db.String(20), nullable=False, default=MODALIDAD_EVIDENCIA, server_default=MODALIDAD_EVIDENCIA
    )
    es_grupal = db.Column(
        db.Boolean, nullable=False, default=False, server_default=db.false()
    )
    creada_en = db.Column(db.DateTime, default=utc_now)
    actualizada_en = db.Column(db.DateTime, nullable=True)
    competencia_codigo = db.Column(db.String(80), nullable=True)
    rap_codigo = db.Column(db.String(80), nullable=True)
    guia_gfpi_f135 = db.Column(db.String(120), nullable=True)
    sla_revision_dias_habiles = db.Column(db.Integer, nullable=False, default=2, server_default='2')

    entregas = db.relationship('Entrega', backref='tarea', lazy='dynamic',
                                cascade='all, delete-orphan')
    grupos = db.relationship(
        'Grupo',
        secondary='tarea_grupo',
        back_populates='tareas_grupales',
    )
    prorrogas = db.relationship('ProrrogaTarea', backref='tarea', lazy='dynamic',
                                cascade='all, delete-orphan')
    corte = db.relationship('Corte', back_populates='tareas')
    creador = db.relationship(
        'Instructor',
        foreign_keys=[instructor_id],
        backref=db.backref('tareas_creadas', lazy='dynamic'),
    )

    __table_args__ = (
        db.Index('ix_tareas_ficha_instructor', 'ficha_id', 'instructor_id'),
    )

    @property
    def es_actividad_clase(self):
        """La actividad se aprueba en el aula y no admite entregas del aprendiz."""
        return self.modalidad == MODALIDAD_CLASE

    @property
    def progreso_tiempo(self):
        """Progreso temporal respecto a su fecha límite para indicadores y barras de avance."""
        if hasattr(self, '_progreso_tiempo_cache'):
            return self._progreso_tiempo_cache
        from app.services.tareas import calcular_progreso_tiempo_tarea
        return calcular_progreso_tiempo_tarea(self)

    @property
    def resumen_entregas(self):
        """Métricas de entregas asociadas a la tarea."""
        if hasattr(self, 'stats_entregas'):
            return self.stats_entregas
        total = self.entregas.count()
        calificadas = self.entregas.filter_by(calificada=True).count()
        return {'total': total, 'calificadas': calificadas, 'pendientes': max(0, total - calificadas)}

    def __repr__(self):
        return f'<Tarea {self.titulo}>'


class ProrrogaTarea(db.Model):
    __tablename__ = 'prorrogas_tareas'

    id = db.Column(db.Integer, primary_key=True)
    tarea_id = db.Column(db.Integer, db.ForeignKey('tareas.id'), nullable=False, index=True)
    aprendiz_id = db.Column(db.Integer, db.ForeignKey('aprendices.id'), nullable=False, index=True)
    instructor_id = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=False, index=True)
    nueva_fecha_limite = db.Column(db.DateTime, nullable=False)
    motivo = db.Column(db.Text, nullable=True)
    creada_en = db.Column(db.DateTime, default=utc_now)
    actualizada_en = db.Column(db.DateTime, nullable=True)

    aprendiz = db.relationship('Aprendiz', backref=db.backref('prorrogas_tareas', lazy='dynamic'))
    instructor = db.relationship('Instructor', foreign_keys=[instructor_id])

    __table_args__ = (
        db.UniqueConstraint(
            'tarea_id',
            'aprendiz_id',
            name='uq_prorroga_tarea_aprendiz',
        ),
    )

    def __repr__(self):
        return f'<ProrrogaTarea tarea={self.tarea_id} aprendiz={self.aprendiz_id}>'


class Entrega(db.Model):
    __tablename__ = 'entregas'

    id = db.Column(db.Integer, primary_key=True)
    tarea_id = db.Column(db.Integer, db.ForeignKey('tareas.id'), nullable=False, index=True)
    aprendiz_id = db.Column(db.Integer, db.ForeignKey('aprendices.id'), nullable=False, index=True)
    grupo_id = db.Column(
        db.Integer, db.ForeignKey('grupos.id'), nullable=True, index=True
    )
    archivo_url = db.Column(db.String(500), nullable=True)
    enlace_repositorio = db.Column(db.String(500), nullable=True)
    justificacion_retraso = db.Column(db.Text, nullable=True)
    fecha_entrega = db.Column(db.DateTime, default=utc_now)
    calificada = db.Column(db.Boolean, default=False)
    calificacion = db.Column(db.String(10), nullable=True)
    feedback = db.Column(db.Text, nullable=True)
    estado_revision = db.Column(db.String(20), nullable=False, default='pendiente')
    revisada_en = db.Column(db.DateTime, nullable=True)
    # Registro creado por el instructor al aprobar una actividad de aula, no
    # por una subida del aprendiz. Distingue la evidencia digital del
    # desempeño verificado presencialmente.
    registrada_por_instructor = db.Column(
        db.Boolean, nullable=False, default=False, server_default=db.false()
    )
    revisada_por_id = db.Column(
        db.Integer, db.ForeignKey('instructores.id'), nullable=True, index=True
    )

    revisor = db.relationship('Instructor', foreign_keys=[revisada_por_id])
    grupo = db.relationship(
        'Grupo', backref=db.backref('entregas_grupales', lazy='dynamic')
    )

    __table_args__ = (
        db.UniqueConstraint(
            'tarea_id',
            'aprendiz_id',
            name='uq_entrega_tarea_aprendiz',
        ),
        db.UniqueConstraint(
            'tarea_id',
            'grupo_id',
            name='uq_entrega_tarea_grupo',
        ),
    )

    @property
    def entregada_a_tiempo(self):
        # La aprobación de una actividad de aula lleva la fecha en que el
        # instructor la registró, no la del desempeño del aprendiz. Marcarla
        # como retraso castigaría al aprendiz por el momento de la revisión.
        if self.registrada_por_instructor:
            return True
        # NOTA: Este property NO consulta prórrogas individuales para evitar
        # N+1 queries. Compara solo con la fecha_limite de la tarea.
        # Las rutas o servicios que necesiten considerar prórrogas deben calcular
        # el límite efectivo fuera del modelo (ver panel del aprendiz).
        limite_efectivo = self.tarea.fecha_limite if self.tarea else None
        if not limite_efectivo:
            return True
        return self.fecha_entrega <= limite_efectivo


    @property
    def entregada_con_retraso(self):
        if self.registrada_por_instructor:
            return False
        return not self.entregada_a_tiempo

    @property
    def es_extemporanea(self):
        """Indica si fue entregada después de la fecha límite original de la tarea."""
        if self.registrada_por_instructor:
            return False
        if not self.tarea or not self.tarea.fecha_limite:
            return False
        return self.fecha_entrega > self.tarea.fecha_limite
