"""Training catalogue: node -> knowledge area -> executing team, careers and programmes."""

from app import db


class NodoFormacion(db.Model):
    __tablename__ = 'nodos_formacion'

    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(150), nullable=False, unique=True)
    orden = db.Column(db.Integer, nullable=False, default=0)

    areas = db.relationship('AreaFormacion', back_populates='nodo', order_by='AreaFormacion.nombre')


class AreaFormacion(db.Model):
    __tablename__ = 'areas_formacion'

    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(150), nullable=False, unique=True)
    nodo_id = db.Column(db.Integer, db.ForeignKey('nodos_formacion.id', ondelete='CASCADE'),
                        nullable=False, index=True)
    # Several areas may share a team when coordination merges them.
    equipo_id = db.Column(db.Integer, db.ForeignKey('equipos_ejecutores.id', ondelete='SET NULL'),
                          nullable=True, index=True)
    palabras_clave = db.Column(db.Text, nullable=False, default='')

    nodo = db.relationship('NodoFormacion', back_populates='areas')
    equipo = db.relationship('EquipoEjecutor', foreign_keys=[equipo_id])

    @property
    def palabras(self):
        return [p for p in (self.palabras_clave or '').split('|') if p]


class Carrera(db.Model):
    __tablename__ = 'carreras'

    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(150), nullable=False, unique=True)
    area_id = db.Column(db.Integer, db.ForeignKey('areas_formacion.id', ondelete='SET NULL'),
                        nullable=True, index=True)

    area = db.relationship('AreaFormacion')


class ProgramaFormacion(db.Model):
    __tablename__ = 'programas_formacion'

    id = db.Column(db.Integer, primary_key=True)
    codigo = db.Column(db.String(30), nullable=True, index=True)
    nombre = db.Column(db.String(200), nullable=False, unique=True)
    nivel = db.Column(db.String(40), nullable=True)
    area_id = db.Column(db.Integer, db.ForeignKey('areas_formacion.id', ondelete='SET NULL'),
                        nullable=True, index=True)

    area = db.relationship('AreaFormacion')
