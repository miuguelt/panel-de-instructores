"""Modelos de Fase 3: bitácoras GFPI-F-147, bienestar cifrado, voceros, encuesta anónima, ENI y EPC."""

from __future__ import annotations

from app import db
from app.helpers import utc_now

ESTADOS_BITACORA = {
    'pendiente': 'Pendiente',
    'entregada': 'Entregada',
    'aprobada': 'Aprobada',
    'con_observaciones': 'Con observaciones',
}
ROLES_VOCERO = {
    'vocero_titular': 'Vocero titular',
    'vocero_suplente': 'Vocero suplente',
    'representante': 'Representante de aprendices',
}
ESTADOS_ENI = {
    'planeado': 'Planeado',
    'en_curso': 'En curso',
    'completado': 'Completado',
}
ESTADOS_EPC = {
    'operativo': 'Operativo',
    'pendiente': 'Pendiente',
    'vencido': 'Vencido',
}


class BitacoraProductiva(db.Model):
    """Bitácoras GFPI-F-147 (1 a 12) por etapa productiva."""

    __tablename__ = 'bitacoras_productiva'

    id = db.Column(db.Integer, primary_key=True)
    etapa_id = db.Column(db.Integer, db.ForeignKey('etapas_productivas.id'), nullable=False, index=True)
    numero = db.Column(db.Integer, nullable=False)
    fecha_entrega = db.Column(db.Date, nullable=True)
    estado = db.Column(db.String(25), nullable=False, default='pendiente')
    observacion = db.Column(db.Text, nullable=True)
    soporte_url = db.Column(db.String(300), nullable=True)
    creado_en = db.Column(db.DateTime, nullable=False, default=utc_now)

    __table_args__ = (
        db.UniqueConstraint('etapa_id', 'numero', name='uq_bitacora_etapa_numero'),
    )


class BienestarRegistro(db.Model):
    """Bóveda cifrada de Bienestar al Aprendiz (Res. 2203 de 2019)."""

    __tablename__ = 'bienestar_registros'

    id = db.Column(db.Integer, primary_key=True)
    ficha_id = db.Column(db.Integer, db.ForeignKey('fichas.id'), nullable=False, index=True)
    aprendiz_id = db.Column(db.Integer, db.ForeignKey('aprendices.id'), nullable=True, index=True)
    categoria = db.Column(db.String(60), nullable=False)
    confidencialidad = db.Column(db.String(30), nullable=False, default='restringida')
    resumen_cifrado = db.Column(db.Text, nullable=False)
    creado_por = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=True)
    creado_en = db.Column(db.DateTime, nullable=False, default=utc_now)


class VoceroFicha(db.Model):
    """Registro de voceros y representantes de aprendices por ficha."""

    __tablename__ = 'voceros_ficha'

    id = db.Column(db.Integer, primary_key=True)
    ficha_id = db.Column(db.Integer, db.ForeignKey('fichas.id'), nullable=False, index=True)
    aprendiz_id = db.Column(db.Integer, db.ForeignKey('aprendices.id'), nullable=False, index=True)
    rol = db.Column(db.String(30), nullable=False)
    fecha_eleccion = db.Column(db.Date, nullable=True)
    activo = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())
    creado_en = db.Column(db.DateTime, nullable=False, default=utc_now)

    aprendiz = db.relationship('Aprendiz')
    __table_args__ = (
        db.UniqueConstraint('ficha_id', 'aprendiz_id', 'rol', name='uq_vocero_ficha_aprendiz_rol'),
    )


class EncuestaDocenteRespuesta(db.Model):
    """Respuesta anónima de satisfacción docente (no almacena aprendiz_id)."""

    __tablename__ = 'encuestas_docente_respuesta'

    id = db.Column(db.Integer, primary_key=True)
    ficha_id = db.Column(db.Integer, db.ForeignKey('fichas.id'), nullable=False, index=True)
    instructor_id = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=False, index=True)
    periodo = db.Column(db.String(20), nullable=False)
    hash_participacion = db.Column(db.String(64), nullable=False)
    claridad = db.Column(db.Integer, nullable=False)
    puntualidad = db.Column(db.Integer, nullable=False)
    acompanamiento = db.Column(db.Integer, nullable=False)
    comentario = db.Column(db.Text, nullable=True)
    creado_en = db.Column(db.DateTime, nullable=False, default=utc_now)

    __table_args__ = (
        db.UniqueConstraint(
            'ficha_id', 'instructor_id', 'periodo', 'hash_participacion',
            name='uq_encuesta_docente_participacion',
        ),
    )


class PlanEni(db.Model):
    """Plan de formación pedagógica ENI (Res. 309 de 2026, GOR-F-012)."""

    __tablename__ = 'planes_eni'

    id = db.Column(db.Integer, primary_key=True)
    instructor_id = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=False, index=True)
    vigencia = db.Column(db.Integer, nullable=False)
    curso_titulo = db.Column(db.String(200), nullable=False)
    horas_meta = db.Column(db.Integer, nullable=False, default=40)
    horas_cumplidas = db.Column(db.Integer, nullable=False, default=0)
    estado = db.Column(db.String(20), nullable=False, default='planeado')
    evidencia_url = db.Column(db.String(300), nullable=True)
    creado_en = db.Column(db.DateTime, nullable=False, default=utc_now)

    instructor = db.relationship('Instructor')


class EpcRegistro(db.Model):
    """Registro de elementos de protección y calidad (Res. 184 de 2013)."""

    __tablename__ = 'epc_registros'

    id = db.Column(db.Integer, primary_key=True)
    ficha_id = db.Column(db.Integer, db.ForeignKey('fichas.id'), nullable=False, index=True)
    elemento = db.Column(db.String(160), nullable=False)
    cantidad = db.Column(db.Integer, nullable=False, default=1)
    estado = db.Column(db.String(20), nullable=False, default='operativo')
    responsable = db.Column(db.String(120), nullable=True)
    fecha_verificacion = db.Column(db.Date, nullable=True)
    observacion = db.Column(db.Text, nullable=True)
    creado_en = db.Column(db.DateTime, nullable=False, default=utc_now)
