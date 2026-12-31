import sqlalchemy as sa

from app import db
from app.helpers import utc_now


ESTADOS_ASISTENCIA = [
    ('ASISTE', 'Asiste'),
    ('FALTA', 'Falta'),
    ('FALTA_JUSTIFICADA', 'Falta justificada'),
    ('EXCUSA_MEDICA', 'Excusa médica'),
    ('TARDANZA', 'Tardanza'),
]

CAUSALES_JUSTIFICADAS = [
    ('CITA_MEDICA', 'Cita médica'),
    ('INCAPACIDAD_MEDICA', 'Incapacidad médica'),
    ('CALAMIDAD_DOMESTICA', 'Calamidad doméstica'),
    ('DILIGENCIA_ELECTORAL', 'Diligencia electoral o gubernamental'),
    ('ASUNTO_JUDICIAL', 'Citación o asunto judicial'),
    ('REQUERIMIENTO_LABORAL', 'Requerimiento laboral excepcional'),
    ('REPRESENTACION_INSTITUCIONAL', 'Representación institucional SENA'),
    ('OTRA', 'Otra causal justificada'),
]

CAUSALES_MEDICAS = frozenset({'CITA_MEDICA', 'INCAPACIDAD_MEDICA'})

TIPOS_AUSENCIA = {
    'no_programada': 'Inasistencia no programada (Art. 28, par. 3)',
    'programada': 'Inasistencia programada / aviso previo (Art. 28)',
}

ESTADOS_JUSTIFICACION = {
    'en_revision': 'En revisión',
    'aprobada': 'Aprobada',
    'rechazada': 'Rechazada (subsanable en plazo)',
    'cerrada_rechazada': 'Cerrada — Rechazada',
    'cerrada_vencida': 'Cerrada — Plazo vencido',
}

ESTADOS_JUSTIFICACION_CERRADOS = frozenset({'aprobada', 'cerrada_rechazada', 'cerrada_vencida'})

MOTIVOS_RECHAZO_SUGERIDOS = (
    'El soporte adjunto no es legible o está incompleto.',
    'El soporte no corresponde a la fecha de la sesión de formación.',
    'La razón informada no configura justa causa según el Acuerdo 009 de 2024 (Art. 29).',
    'Solicitud presentada fuera del plazo de cinco (5) días hábiles sin acreditación de fuerza mayor.',
)


class SesionAsistencia(db.Model):
    __tablename__ = 'sesiones_asistencia'

    id = db.Column(db.Integer, primary_key=True)
    ficha_id = db.Column(db.Integer, db.ForeignKey('fichas.id'), nullable=False, index=True)
    corte_id = db.Column(db.Integer, db.ForeignKey('cortes.id'), nullable=True, index=True)
    fecha = db.Column(db.Date, nullable=False)
    observaciones = db.Column(db.Text, nullable=True)
    creada_en = db.Column(db.DateTime, default=utc_now)
    jornada = db.Column(db.String(10), nullable=True)
    ambiente_id = db.Column(
        db.Integer,
        db.ForeignKey('ambientes.id', ondelete='SET NULL', name='fk_sesion_ambiente'),
        nullable=True,
        index=True,
    )
    ambiente_texto = db.Column(db.String(150), nullable=True)
    ambiente_programado_id = db.Column(
        db.Integer,
        db.ForeignKey('ambientes.id', ondelete='SET NULL', name='fk_sesion_ambiente_prog'),
        nullable=True,
    )
    cambio_ambiente = db.Column(db.Boolean, nullable=False, default=False, server_default=sa.false())
    motivo_cambio_ambiente = db.Column(db.String(300), nullable=True)
    registrado_por_id = db.Column(
        db.Integer,
        db.ForeignKey('instructores.id', ondelete='SET NULL', name='fk_sesion_registrado_por'),
        nullable=True,
        index=True,
    )
    actualizado_por_id = db.Column(
        db.Integer,
        db.ForeignKey('instructores.id', ondelete='SET NULL', name='fk_sesion_actualizado_por'),
        nullable=True,
    )
    actualizada_en = db.Column(db.DateTime, nullable=True)

    registros = db.relationship('RegistroAsistencia', backref='sesion', lazy='dynamic',
                                cascade='all, delete-orphan')
    corte = db.relationship('Corte', back_populates='sesiones')
    ambiente = db.relationship('Ambiente', foreign_keys=[ambiente_id])
    ambiente_programado = db.relationship('Ambiente', foreign_keys=[ambiente_programado_id])
    registrado_por = db.relationship('Instructor', foreign_keys=[registrado_por_id])
    actualizado_por = db.relationship('Instructor', foreign_keys=[actualizado_por_id])

    __table_args__ = (
        db.UniqueConstraint(
            'ficha_id', 'corte_id', 'fecha', 'jornada',
            name='uq_sesion_ficha_corte_fecha_jornada',
        ),
        db.Index('ix_sesiones_ficha_fecha', 'ficha_id', 'fecha'),
    )

    @property
    def etiqueta_ambiente(self):
        """Nombre legible del ambiente real o lugar libre registrado en la sesión."""
        if self.ambiente_id is not None:
            if self.ambiente is not None and self.ambiente.id == self.ambiente_id:
                return self.ambiente.etiqueta_completa
            from app.models.ambiente import Ambiente
            amb = db.session.get(Ambiente, self.ambiente_id)
            if amb is not None:
                return amb.etiqueta_completa
        return (self.ambiente_texto or '').strip()

    def __repr__(self):
        return f'<Sesion {self.fecha} - Ficha {self.ficha_id}>'


class RegistroAsistencia(db.Model):
    __tablename__ = 'registros_asistencia'

    id = db.Column(db.Integer, primary_key=True)
    sesion_id = db.Column(db.Integer, db.ForeignKey('sesiones_asistencia.id'), nullable=False)
    aprendiz_id = db.Column(db.Integer, db.ForeignKey('aprendices.id'), nullable=False)
    estado = db.Column(db.String(25), nullable=False, default='ASISTE')
    causal_justificacion = db.Column(db.String(30), nullable=True)
    nota = db.Column(db.Text, nullable=True)
    soporte_url = db.Column(db.String(500), nullable=True)

    __table_args__ = (
        db.UniqueConstraint('sesion_id', 'aprendiz_id', name='uq_registro_sesion_aprendiz'),
        # The unique constraint leads with sesion_id, so lookups by learner
        # alone (panel, history, alerts) need their own index.
        db.Index('ix_registros_asistencia_aprendiz', 'aprendiz_id'),
    )


class JustificacionInasistencia(db.Model):
    """Solicitud de justificación de inasistencia con trazabilidad normativa (Acuerdo 009, Art. 28-29)."""

    __tablename__ = 'justificaciones_inasistencia'

    id = db.Column(db.Integer, primary_key=True)
    ficha_id = db.Column(db.Integer, db.ForeignKey('fichas.id', ondelete='CASCADE'), nullable=False, index=True)
    aprendiz_id = db.Column(db.Integer, db.ForeignKey('aprendices.id', ondelete='CASCADE'), nullable=False, index=True)
    registro_id = db.Column(
        db.Integer, db.ForeignKey('registros_asistencia.id', ondelete='CASCADE'),
        nullable=True, index=True,
    )
    fecha_falta = db.Column(db.Date, nullable=False)
    fecha_limite = db.Column(db.Date, nullable=False)
    tipo_ausencia = db.Column(db.String(20), nullable=False, default='no_programada')
    causal = db.Column(db.String(40), nullable=False, default='OTRA')
    explicacion = db.Column(db.Text, nullable=True)
    soporte_url = db.Column(db.String(500), nullable=True)
    soporte_nombre = db.Column(db.String(255), nullable=True)
    declara_veracidad = db.Column(db.Boolean, nullable=False, default=False)
    estado = db.Column(db.String(30), nullable=False, default='en_revision')
    es_extemporanea = db.Column(db.Boolean, nullable=False, default=False)
    intento = db.Column(db.Integer, nullable=False, default=1)
    estado_asistencia_aplicado = db.Column(db.String(25), nullable=True)
    respuesta_instructor = db.Column(db.Text, nullable=True)
    revisada_por = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=True)
    revisada_en = db.Column(db.DateTime, nullable=True)
    creada_en = db.Column(db.DateTime, nullable=False, default=utc_now)
    actualizada_en = db.Column(db.DateTime, nullable=False, default=utc_now, onupdate=utc_now)
    cerrada_en = db.Column(db.DateTime, nullable=True)

    ficha = db.relationship('Ficha', backref=db.backref('justificaciones_inasistencia', lazy='dynamic'))
    aprendiz = db.relationship('Aprendiz', backref=db.backref('justificaciones_inasistencia', lazy='dynamic'))
    registro = db.relationship(
        'RegistroAsistencia',
        backref=db.backref('justificacion', uselist=False, cascade='all, delete-orphan'),
    )
    revisor = db.relationship('Instructor', foreign_keys=[revisada_por])

    __table_args__ = (
        db.Index('ix_justificaciones_ficha_estado', 'ficha_id', 'estado'),
        db.Index('ix_justificaciones_aprendiz_fecha', 'aprendiz_id', 'fecha_falta'),
    )

    @property
    def etiqueta_estado(self):
        return ESTADOS_JUSTIFICACION.get(self.estado, self.estado)

    @property
    def etiqueta_causal(self):
        return dict(CAUSALES_JUSTIFICADAS).get(self.causal, self.causal or 'Sin causal')

    @property
    def etiqueta_tipo_ausencia(self):
        return TIPOS_AUSENCIA.get(self.tipo_ausencia, self.tipo_ausencia)

    @property
    def esta_cerrada(self):
        return self.estado in ESTADOS_JUSTIFICACION_CERRADOS
