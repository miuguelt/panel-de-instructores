from app.helpers import utc_now

from app import db


class FichaInstructor(db.Model):
    """Vincula instructores colaboradores a una ficha compartida."""

    __tablename__ = 'fichas_instructores'

    id = db.Column(db.Integer, primary_key=True)
    ficha_id = db.Column(db.Integer, db.ForeignKey('fichas.id'), nullable=False, index=True)
    instructor_id = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=False, index=True)
    fecha_asignacion = db.Column(db.DateTime, nullable=False, default=utc_now)

    ficha = db.relationship('Ficha', back_populates='instructores_asociados')
    instructor = db.relationship('Instructor', back_populates='fichas_asociadas')

    __table_args__ = (
        db.UniqueConstraint('ficha_id', 'instructor_id', name='uq_ficha_instructor'),
    )


class OrdenFichaInstructor(db.Model):
    """Guarda la posición personalizada de cada ficha en «Mis fichas» por instructor."""

    __tablename__ = 'orden_fichas_instructor'

    id = db.Column(db.Integer, primary_key=True)
    instructor_id = db.Column(
        db.Integer,
        db.ForeignKey('instructores.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    ficha_id = db.Column(
        db.Integer,
        db.ForeignKey('fichas.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    posicion = db.Column(db.Integer, nullable=False, default=0)
    actualizado_en = db.Column(db.DateTime, nullable=False, default=utc_now)

    __table_args__ = (
        db.UniqueConstraint('instructor_id', 'ficha_id', name='uq_orden_ficha_instructor'),
    )


