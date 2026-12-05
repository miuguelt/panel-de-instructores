"""Modelo de planeación pedagógica GFPI-F-134 Versión 05 por ficha."""

from __future__ import annotations

from app import db
from app.helpers import utc_now
from app.models.archivo_ficha import TIPO_JSON_ESTRUCTURADO

ESTADO_PLANEACION_BORRADOR = 'borrador'
ESTADO_PLANEACION_PUBLICADA = 'publicada'

ESTADOS_PLANEACION = {
    ESTADO_PLANEACION_BORRADOR: 'Borrador',
    ESTADO_PLANEACION_PUBLICADA: 'Publicada en la ficha',
}

CLASIFICACIONES_INFORMACION = {
    'publica': 'Pública',
    'publica_clasificada': 'Pública Clasificada',
    'publica_reservada': 'Pública Reservada',
}

REGIONAL_CENTRO_DEFECTO = (
    'Regional Santander, Centro de Gestión Agroempresarial del Oriente'
)


class PlaneacionPedagogica(db.Model):
    """Borrador o versión publicada del formato GFPI-F-134 V05 asociado a una ficha."""

    __tablename__ = 'planeaciones_pedagogicas'

    id = db.Column(db.Integer, primary_key=True)
    ficha_id = db.Column(
        db.Integer,
        db.ForeignKey('fichas.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    creado_por_id = db.Column(
        db.Integer,
        db.ForeignKey('instructores.id'),
        nullable=False,
        index=True,
    )
    actualizado_por_id = db.Column(
        db.Integer,
        db.ForeignKey('instructores.id'),
        nullable=True,
        index=True,
    )
    version = db.Column(db.Integer, nullable=False, default=1)
    es_vigente = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())
    estado = db.Column(
        db.String(20),
        nullable=False,
        default=ESTADO_PLANEACION_BORRADOR,
        index=True,
    )

    clasificacion_informacion = db.Column(
        db.String(30),
        nullable=False,
        default='publica',
    )
    fecha_elaboracion = db.Column(db.Date, nullable=False)
    denominacion_programa = db.Column(db.String(250), nullable=False, default='')
    modalidad_formacion = db.Column(db.String(60), nullable=False, default='Presencial')
    tipo_formacion = db.Column(db.String(40), nullable=False, default='Titulada')
    codigo_version_programa = db.Column(db.String(60), nullable=False, default='')
    codigo_programa_base = db.Column(db.String(30), nullable=True, index=True)
    nombre_proyecto = db.Column(db.Text, nullable=False, default='')
    codigo_proyecto = db.Column(db.String(60), nullable=False, default='')
    regional_centro = db.Column(
        db.String(250),
        nullable=False,
        default=REGIONAL_CENTRO_DEFECTO,
    )
    porcentaje_directo = db.Column(db.Integer, nullable=False, default=80)
    incluir_etapa_practica = db.Column(
        db.Boolean,
        nullable=False,
        default=True,
        server_default=db.true(),
    )

    equipo_curricular_json = db.Column(TIPO_JSON_ESTRUCTURADO, nullable=True)
    filas_json = db.Column(TIPO_JSON_ESTRUCTURADO, nullable=True)

    version_archivo_publicada_id = db.Column(
        db.Integer,
        db.ForeignKey('archivos_ficha_versiones.id', ondelete='SET NULL'),
        nullable=True,
        index=True,
    )

    creada_en = db.Column(db.DateTime, nullable=False, default=utc_now)
    actualizada_en = db.Column(db.DateTime, nullable=False, default=utc_now, onupdate=utc_now)

    ficha = db.relationship('Ficha', back_populates='planeaciones_pedagogicas')
    creado_por = db.relationship('Instructor', foreign_keys=[creado_por_id])
    actualizado_por = db.relationship('Instructor', foreign_keys=[actualizado_por_id])
    version_archivo_publicada = db.relationship(
        'ArchivoFichaVersion',
        foreign_keys=[version_archivo_publicada_id],
    )

    __table_args__ = (
        db.Index(
            'ix_planeacion_ped_ficha_vigente',
            'ficha_id',
            'es_vigente',
            'version',
        ),
    )

    @property
    def estado_etiqueta(self) -> str:
        return ESTADOS_PLANEACION.get(self.estado, self.estado)

    @property
    def esta_publicada(self) -> bool:
        return self.estado == ESTADO_PLANEACION_PUBLICADA

    @property
    def clasificacion_etiqueta(self) -> str:
        return CLASIFICACIONES_INFORMACION.get(
            self.clasificacion_informacion,
            'Pública',
        )

    @property
    def equipo_curricular(self) -> list[dict]:
        valor = self.equipo_curricular_json
        return valor if isinstance(valor, list) else []

    @property
    def filas(self) -> list[dict]:
        valor = self.filas_json
        return valor if isinstance(valor, list) else []

    def __repr__(self) -> str:
        return f'<PlaneacionPedagogica ficha={self.ficha_id} v{self.version} ({self.estado})>'
