import secrets
from app.helpers import utc_now

from app import db


class JuicioEvaluativo(db.Model):
    __tablename__ = 'juicios_evaluativos'

    id = db.Column(db.Integer, primary_key=True)
    ficha_id = db.Column(db.Integer, db.ForeignKey('fichas.id'), nullable=False, index=True)
    aprendiz_id = db.Column(db.Integer, db.ForeignKey('aprendices.id'), nullable=False, index=True)
    competencia = db.Column(db.String(300), nullable=True)
    tipo_competencia = db.Column(db.String(20), nullable=True)
    resultado_aprendizaje = db.Column(db.Text, nullable=True)
    juicio = db.Column(db.String(80), nullable=True)
    fecha_juicio = db.Column(db.DateTime, nullable=True, index=True)
    fecha_fuente_texto = db.Column(db.String(80), nullable=True)
    funcionario_registro = db.Column(db.String(200), nullable=True)
    fuente_archivo = db.Column(db.String(255), nullable=True)
    huella = db.Column(db.String(64), nullable=False, unique=True, index=True, default=lambda: secrets.token_hex(32))
    importado_en = db.Column(db.DateTime, nullable=False, default=utc_now)

    ficha = db.relationship('Ficha', back_populates='juicios_evaluativos')
    aprendiz = db.relationship('Aprendiz', backref=db.backref('juicios_evaluativos', lazy='dynamic'))
    instructores = db.relationship('JuicioEvaluativoInstructor', back_populates='juicio',
                                    lazy='dynamic', cascade='all, delete-orphan')

    __table_args__ = (
        db.Index('ix_juicios_ficha_aprendiz', 'ficha_id', 'aprendiz_id'),
    )


class JuicioEvaluativoInstructor(db.Model):
    __tablename__ = 'juicios_evaluativos_instructores'

    id = db.Column(db.Integer, primary_key=True)
    juicio_id = db.Column(db.Integer, db.ForeignKey('juicios_evaluativos.id'), nullable=False, index=True)
    instructor_id = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=False, index=True)
    fecha_importacion = db.Column(db.DateTime, nullable=False, default=utc_now)

    juicio = db.relationship('JuicioEvaluativo', back_populates='instructores')
    instructor = db.relationship('Instructor', backref=db.backref('juicios_importados', lazy='dynamic'))

    __table_args__ = (
        db.UniqueConstraint('juicio_id', 'instructor_id', name='uq_juicio_instructor'),
    )


class FichaCompetenciaSeleccionada(db.Model):
    __tablename__ = 'fichas_competencias_seleccionadas'

    id = db.Column(db.Integer, primary_key=True)
    ficha_id = db.Column(db.Integer, db.ForeignKey('fichas.id'), nullable=False, index=True)
    competencia = db.Column(db.String(300), nullable=False)
    instructor_id = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=False, index=True)
    fecha_seleccion = db.Column(db.DateTime, nullable=False, default=utc_now)

    ficha = db.relationship('Ficha', backref=db.backref('competencias_seleccionadas', lazy='dynamic', cascade='all, delete-orphan'))
    instructor = db.relationship('Instructor', backref=db.backref('competencias_seleccionadas', lazy='dynamic'))

    __table_args__ = (
        db.UniqueConstraint('ficha_id', 'competencia', name='uq_ficha_competencia_sel'),
    )



class FichaCompetenciaProgramacion(db.Model):
    __tablename__ = 'fichas_competencias_programacion'

    id = db.Column(db.Integer, primary_key=True)
    ficha_id = db.Column(db.Integer, db.ForeignKey('fichas.id'), nullable=False, index=True)
    competencia = db.Column(db.String(300), nullable=False)
    fecha_inicio = db.Column(db.Date, nullable=True)
    fecha_fin = db.Column(db.Date, nullable=True)
    instructor_id = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=True, index=True)
    observacion = db.Column(db.Text, nullable=True)
    origen_programacion = db.Column(
        db.String(20), nullable=False, default='manual', server_default='manual',
    )
    creado_en = db.Column(db.DateTime, nullable=False, default=utc_now)
    actualizado_en = db.Column(db.DateTime, nullable=False, default=utc_now, onupdate=utc_now)

    ficha = db.relationship('Ficha', backref=db.backref('competencias_programadas', lazy='dynamic', cascade='all, delete-orphan'))
    instructor = db.relationship('Instructor', backref=db.backref('competencias_programadas', lazy='dynamic'))

    __table_args__ = (
        db.UniqueConstraint('ficha_id', 'competencia', name='uq_ficha_comp_prog'),
        db.CheckConstraint(
            'fecha_fin IS NULL OR fecha_inicio IS NULL OR fecha_fin >= fecha_inicio',
            name='ck_ficha_comp_prog_fechas'
        ),
    )

    @property
    def dias_duracion(self) -> int | None:
        """Calcula los días calendario comprendidos entre fecha_inicio y fecha_fin."""
        if self.fecha_inicio and self.fecha_fin and self.fecha_fin >= self.fecha_inicio:
            return (self.fecha_fin - self.fecha_inicio).days + 1
        return None

    @property
    def semanas(self) -> float | None:
        """Calcula las semanas aproximadas de duración con un decimal."""
        dias = self.dias_duracion
        return round(dias / 7.0, 1) if dias is not None else None

    @property
    def esta_definida(self) -> bool:
        """Indica si ambas fechas de la competencia han sido fijadas."""
        return bool(self.fecha_inicio and self.fecha_fin)
