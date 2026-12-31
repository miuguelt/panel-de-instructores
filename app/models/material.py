from app import db
from app.helpers import utc_now

class MaterialFicha(db.Model):
    __tablename__ = 'materiales_ficha'

    id = db.Column(db.Integer, primary_key=True)
    ficha_id = db.Column(db.Integer, db.ForeignKey('fichas.id'), nullable=False, index=True)
    instructor_id = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=False, index=True)
    nombre_archivo = db.Column(db.String(255), nullable=False)
    url_archivo = db.Column(db.String(500), nullable=False)
    descripcion = db.Column(db.Text, nullable=True)
    competencia_codigo = db.Column(db.String(80), nullable=True)
    rap_codigo = db.Column(db.String(80), nullable=True)
    fase_proyecto = db.Column(db.String(60), nullable=True)
    subido_en = db.Column(db.DateTime, default=utc_now)

    # Relación con el instructor que lo subió
    subido_por = db.relationship('Instructor', backref=db.backref('materiales_subidos', lazy='dynamic'))

    def __repr__(self):
        return f'<MaterialFicha {self.nombre_archivo}>'
