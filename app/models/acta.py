"""Modelo de actas institucionales por ficha (GOR-F-084 V02)."""

from __future__ import annotations

from app import db
from app.helpers import utc_now
from app.models.archivo_ficha import TIPO_JSON_ESTRUCTURADO

TIPO_ACTA_INICIO = 'inicio'
TIPO_ACTA_AVANCE = 'avance'
TIPO_ACTA_CIERRE = 'cierre'

TIPOS_ACTA = {
    TIPO_ACTA_INICIO: 'Acta de inicio',
    TIPO_ACTA_AVANCE: 'Acta de avance',
    TIPO_ACTA_CIERRE: 'Acta de cierre',
}

ORDEN_TIPOS_ACTA = (TIPO_ACTA_INICIO, TIPO_ACTA_AVANCE, TIPO_ACTA_CIERRE)

ESTADO_ACTA_BORRADOR = 'borrador'
ESTADO_ACTA_APROBADA = 'aprobada'

ESTADOS_ACTA = {
    ESTADO_ACTA_BORRADOR: 'Borrador',
    ESTADO_ACTA_APROBADA: 'Aprobada',
}


class ActaFicha(db.Model):
    """Registro persistente de un acta de inicio, avance o cierre asociada a una ficha."""

    __tablename__ = 'actas_ficha'

    id = db.Column(db.Integer, primary_key=True)
    ficha_id = db.Column(db.Integer, db.ForeignKey('fichas.id', ondelete='CASCADE'), nullable=False, index=True)
    corte_id = db.Column(db.Integer, db.ForeignKey('cortes.id', ondelete='SET NULL'), nullable=True, index=True)
    creado_por_id = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=False, index=True)
    aprobado_por_id = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=True, index=True)

    tipo = db.Column(db.String(20), nullable=False, index=True)
    version = db.Column(db.Integer, nullable=False, default=1)
    es_vigente = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())
    estado = db.Column(db.String(20), nullable=False, default=ESTADO_ACTA_BORRADOR, index=True)

    numero_acta = db.Column(db.String(30), nullable=False)
    titulo_reunion = db.Column(db.String(300), nullable=False)
    ciudad = db.Column(db.String(120), nullable=False, default='Vélez, Santander')
    fecha_reunion = db.Column(db.Date, nullable=False)
    hora_inicio = db.Column(db.String(20), nullable=False, default='08:00')
    hora_fin = db.Column(db.String(20), nullable=False, default='10:00')
    lugar_enlace = db.Column(db.String(255), nullable=False, default='')
    direccion_regional_centro = db.Column(
        db.String(255),
        nullable=False,
        default='Regional Santander / Centro de Gestión Agroempresarial del Oriente',
    )

    agenda = db.Column(db.Text, nullable=False, default='')
    objetivos = db.Column(db.Text, nullable=False, default='')
    desarrollo = db.Column(db.Text, nullable=False, default='')
    conclusiones = db.Column(db.Text, nullable=False, default='')
    anexos_texto = db.Column(db.Text, nullable=False, default='')

    # Almacena compromisos, asistentes (con rutas de firmas), imágenes de anexos y
    # metadatos propios de inicio, avance o cierre.
    datos_especificos_json = db.Column(TIPO_JSON_ESTRUCTURADO, nullable=True)

    archivo_docx_ruta = db.Column(db.String(500), nullable=True)
    archivo_docx_nombre = db.Column(db.String(255), nullable=True)
    archivo_docx_hash = db.Column(db.String(64), nullable=True)

    aprobada_en = db.Column(db.DateTime, nullable=True)
    creada_en = db.Column(db.DateTime, nullable=False, default=utc_now)
    actualizada_en = db.Column(db.DateTime, nullable=False, default=utc_now, onupdate=utc_now)

    ficha = db.relationship('Ficha', back_populates='actas')
    corte = db.relationship('Corte', foreign_keys=[corte_id])
    creado_por = db.relationship('Instructor', foreign_keys=[creado_por_id])
    aprobado_por = db.relationship('Instructor', foreign_keys=[aprobado_por_id])

    __table_args__ = (
        db.Index('ix_actas_ficha_tipo_estado', 'ficha_id', 'tipo', 'estado', 'es_vigente'),
    )

    @property
    def tipo_etiqueta(self) -> str:
        return TIPOS_ACTA.get(self.tipo, self.tipo)

    @property
    def estado_etiqueta(self) -> str:
        return ESTADOS_ACTA.get(self.estado, self.estado)

    @property
    def esta_aprobada(self) -> bool:
        return self.estado == ESTADO_ACTA_APROBADA

    @property
    def datos_dict(self) -> dict:
        return self.datos_especificos_json if isinstance(self.datos_especificos_json, dict) else {}

    @property
    def compromisos(self) -> list[dict]:
        valor = self.datos_dict.get('compromisos')
        return valor if isinstance(valor, list) else []

    @property
    def asistentes(self) -> list[dict]:
        valor = self.datos_dict.get('asistentes')
        return valor if isinstance(valor, list) else []

    @property
    def anexos_imagenes(self) -> list[dict]:
        valor = self.datos_dict.get('anexos_imagenes')
        return valor if isinstance(valor, list) else []

    def __repr__(self) -> str:
        return f'<ActaFicha {self.tipo} No.{self.numero_acta} v{self.version} ficha={self.ficha_id}>'
