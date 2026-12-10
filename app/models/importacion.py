from app.helpers import utc_now

from app import db


class ImportacionJob(db.Model):
    """Trabajo durable para procesar reportes Excel fuera de Gunicorn."""

    __tablename__ = 'importaciones_jobs'

    id = db.Column(db.Integer, primary_key=True)
    ficha_id = db.Column(db.Integer, db.ForeignKey('fichas.id'), nullable=True, index=True)
    instructor_id = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=False, index=True)
    tipo_trabajo = db.Column(
        db.String(30), nullable=False, default='importar_reporte',
        server_default='importar_reporte',
    )
    aprendiz_administrativo_id = db.Column(
        db.Integer, db.ForeignKey('aprendices.id'), nullable=True, index=True
    )
    archivo_version_id = db.Column(db.Integer, db.ForeignKey('archivos_ficha_versiones.id'), nullable=True, index=True)
    archivo_path = db.Column(db.String(500), nullable=False)
    nombre_archivo = db.Column(db.String(255), nullable=False)
    estado = db.Column(db.String(20), nullable=False, default='encolado', index=True)
    resultado = db.Column(db.Text, nullable=True)
    error = db.Column(db.Text, nullable=True)
    creado_en = db.Column(db.DateTime, nullable=False, default=utc_now)
    iniciado_en = db.Column(db.DateTime, nullable=True)
    terminado_en = db.Column(db.DateTime, nullable=True)

    ficha = db.relationship('Ficha', backref=db.backref('importaciones', lazy='dynamic'))
    instructor = db.relationship('Instructor', backref=db.backref('importaciones', lazy='dynamic'))
    aprendiz_administrativo = db.relationship('Aprendiz')
    archivo_version = db.relationship('ArchivoFichaVersion', backref=db.backref('importacion', uselist=False))

    __table_args__ = (
        # Coalescing lookup in importacion_jobs._encolar_trabajo_unico.
        db.Index('ix_importaciones_jobs_ficha_tipo_estado', 'ficha_id', 'tipo_trabajo', 'estado'),
    )
