"""Alcance N:M de cuentas de coordinación por equipo ejecutor y/o sede."""

from __future__ import annotations

from app import db
from app.helpers import utc_now


class CoordinadorAlcance(db.Model):
    """Define qué equipos ejecutores o sedes gestiona por defecto un coordinador."""

    __tablename__ = 'coordinador_alcances'

    id = db.Column(db.Integer, primary_key=True)
    instructor_id = db.Column(
        db.Integer,
        db.ForeignKey('instructores.id', ondelete='CASCADE', name='fk_coord_alcance_instructor'),
        nullable=False,
        index=True,
    )
    equipo_id = db.Column(
        db.Integer,
        db.ForeignKey('equipos_ejecutores.id', ondelete='CASCADE', name='fk_coord_alcance_equipo'),
        nullable=True,
        index=True,
    )
    sede = db.Column(db.String(120), nullable=True, index=True)
    creado_en = db.Column(db.DateTime, nullable=False, default=utc_now)

    instructor = db.relationship(
        'Instructor',
        foreign_keys=[instructor_id],
        backref=db.backref('alcances_coordinacion', lazy='select', cascade='all, delete-orphan'),
    )
    equipo = db.relationship('EquipoEjecutor', foreign_keys=[equipo_id])

    __table_args__ = (
        db.CheckConstraint(
            'equipo_id IS NOT NULL OR sede IS NOT NULL',
            name='ck_coord_alcance_objetivo',
        ),
    )

    def __repr__(self):
        objetivo = f'equipo={self.equipo_id}' if self.equipo_id is not None else f'sede={self.sede}'
        return f'<CoordinadorAlcance instructor={self.instructor_id} {objetivo}>'
