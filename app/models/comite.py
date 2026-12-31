"""Remisiones de aprendices al comité de evaluación y seguimiento.

Una remisión es el expediente del informe o queja (Acuerdo 009 de 2024,
Art. 51): causales con su evidencia, relato de los hechos, soportes y la
bitácora de todo lo ocurrido hasta que el aprendiz sale del comité.
"""

from app import db
from app.helpers import utc_now

ESTADO_BORRADOR = 'borrador'
ESTADO_RADICADA = 'radicada'
ESTADO_CITADA = 'citada'
ESTADO_DECIDIDA = 'decidida'
ESTADO_CUMPLIMIENTO = 'en_cumplimiento'
ESTADO_CERRADA = 'cerrada'
ESTADO_ANULADA = 'anulada'

ESTADOS_REMISION = {
    ESTADO_BORRADOR: 'Borrador',
    ESTADO_RADICADA: 'Radicada en coordinación',
    ESTADO_CITADA: 'Citada a comité',
    ESTADO_DECIDIDA: 'Con recomendación del comité',
    ESTADO_CUMPLIMIENTO: 'En cumplimiento',
    ESTADO_CERRADA: 'Fuera del comité',
    ESTADO_ANULADA: 'Anulada',
}

# Mientras la remisión está en alguno de estos estados, el aprendiz está "en comité".
ESTADOS_ACTIVOS = (ESTADO_RADICADA, ESTADO_CITADA, ESTADO_DECIDIDA, ESTADO_CUMPLIMIENTO)

TIPOS_FALTA = {
    'academica': 'Académica',
    'disciplinaria': 'Disciplinaria',
    'desercion': 'Deserción',
    'academica_disciplinaria': 'Académica y disciplinaria',
}

CALIFICACIONES = {
    'leve': 'Leve',
    'grave': 'Grave',
    'gravisima': 'Gravísima',
}

TIPOS_CIERRE = {
    'cumplio': 'Cumplió las condiciones fijadas por el comité',
    'sin_merito': 'El comité no encontró mérito (sin sanción)',
    'archivo': 'Archivo del caso',
    'cancelacion': 'Cancelación de matrícula en firme',
    'levantamiento': 'Levantamiento del condicionamiento',
}


class LoteRemision(db.Model):
    """Remisión masiva de varios aprendices de una ficha en un mismo informe."""

    __tablename__ = 'lotes_remision_comite'

    id = db.Column(db.Integer, primary_key=True)
    ficha_id = db.Column(db.Integer, db.ForeignKey('fichas.id'), nullable=False, index=True)
    relato_comun = db.Column(db.Text, nullable=True)
    creado_por = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=True)
    creado_en = db.Column(db.DateTime, nullable=False, default=utc_now)

    ficha = db.relationship('Ficha')
    remisiones = db.relationship('RemisionComite', back_populates='lote', lazy='selectin')


class RemisionComite(db.Model):
    __tablename__ = 'remisiones_comite'

    id = db.Column(db.Integer, primary_key=True)
    ficha_id = db.Column(db.Integer, db.ForeignKey('fichas.id'), nullable=False, index=True)
    aprendiz_id = db.Column(db.Integer, db.ForeignKey('aprendices.id'), nullable=False, index=True)
    lote_id = db.Column(db.Integer, db.ForeignKey('lotes_remision_comite.id'), nullable=True, index=True)
    estado = db.Column(db.String(20), nullable=False, default=ESTADO_BORRADOR, index=True)
    tipo_falta = db.Column(db.String(30), nullable=False, default='academica')
    calificacion_provisional = db.Column(db.String(20), nullable=False, default='leve')
    relato_hechos = db.Column(db.Text, nullable=True)
    soportes_texto = db.Column(db.Text, nullable=True)
    lugar = db.Column(db.String(120), nullable=True)
    fecha_informe = db.Column(db.Date, nullable=True)
    fecha_citacion = db.Column(db.Date, nullable=True)
    lugar_hora_sesion = db.Column(db.String(200), nullable=True)
    acta_numero = db.Column(db.String(60), nullable=True)
    decision = db.Column(db.String(40), nullable=True)
    decision_detalle = db.Column(db.Text, nullable=True)
    fecha_decision = db.Column(db.Date, nullable=True)
    condiciones_salida = db.Column(db.Text, nullable=True)
    fecha_limite_cumplimiento = db.Column(db.Date, nullable=True)
    tipo_cierre = db.Column(db.String(30), nullable=True)
    motivo_cierre = db.Column(db.Text, nullable=True)
    fecha_cierre = db.Column(db.DateTime, nullable=True)
    documento_ruta = db.Column(db.String(500), nullable=True)
    documento_sha256 = db.Column(db.String(64), nullable=True)
    descargos_texto = db.Column(db.Text, nullable=True)
    descargos_en = db.Column(db.DateTime, nullable=True)
    acta_comite_quorum = db.Column(db.Boolean, nullable=True)
    representante_aprendices = db.Column(db.String(150), nullable=True)
    vocero_aprendices = db.Column(db.String(150), nullable=True)
    fecha_recurso_reposicion = db.Column(db.Date, nullable=True)
    recurso_reposicion_texto = db.Column(db.Text, nullable=True)
    fecha_firmeza = db.Column(db.Date, nullable=True)
    origen_normativo = db.Column(db.String(40), nullable=True, default='acuerdo_009_2024', server_default='acuerdo_009_2024')
    creada_por = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=True)
    decidida_por = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=True)
    cerrada_por = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=True)
    creada_en = db.Column(db.DateTime, nullable=False, default=utc_now)
    actualizada_en = db.Column(db.DateTime, nullable=False, default=utc_now, onupdate=utc_now)

    ficha = db.relationship('Ficha')
    aprendiz = db.relationship('Aprendiz')
    lote = db.relationship('LoteRemision', back_populates='remisiones')
    autor = db.relationship('Instructor', foreign_keys=[creada_por])
    causales = db.relationship('RemisionCausal', back_populates='remision', lazy='selectin',
                               cascade='all, delete-orphan', order_by='RemisionCausal.orden')
    evidencias = db.relationship('RemisionEvidencia', back_populates='remision', lazy='selectin',
                                 cascade='all, delete-orphan', order_by='RemisionEvidencia.orden')
    eventos = db.relationship('RemisionEvento', back_populates='remision', lazy='selectin',
                              cascade='all, delete-orphan', order_by='RemisionEvento.id')

    @property
    def activa(self):
        return self.estado in ESTADOS_ACTIVOS

    @property
    def etiqueta_estado(self):
        return ESTADOS_REMISION.get(self.estado, self.estado)

    @property
    def etiqueta_tipo_falta(self):
        return TIPOS_FALTA.get(self.tipo_falta, self.tipo_falta)

    @property
    def etiqueta_calificacion(self):
        return CALIFICACIONES.get(self.calificacion_provisional, self.calificacion_provisional)


class RemisionCausal(db.Model):
    __tablename__ = 'remisiones_comite_causales'

    id = db.Column(db.Integer, primary_key=True)
    remision_id = db.Column(db.Integer, db.ForeignKey('remisiones_comite.id', ondelete='CASCADE'),
                            nullable=False, index=True)
    clave = db.Column(db.String(60), nullable=False)
    origen = db.Column(db.String(10), nullable=False, default='auto')
    titulo = db.Column(db.String(200), nullable=False)
    tipo_falta = db.Column(db.String(30), nullable=False, default='academica')
    descripcion_instructor = db.Column(db.Text, nullable=True)
    redaccion = db.Column(db.Text, nullable=True)
    evidencia_json = db.Column(db.JSON, nullable=True)
    fundamentos_json = db.Column(db.JSON, nullable=True)
    orden = db.Column(db.Integer, nullable=False, default=0)

    remision = db.relationship('RemisionComite', back_populates='causales')


class RemisionEvidencia(db.Model):
    __tablename__ = 'remisiones_comite_evidencias'

    id = db.Column(db.Integer, primary_key=True)
    remision_id = db.Column(db.Integer, db.ForeignKey('remisiones_comite.id', ondelete='CASCADE'),
                            nullable=False, index=True)
    tipo = db.Column(db.String(10), nullable=False, default='imagen')
    ruta = db.Column(db.String(500), nullable=True)
    url = db.Column(db.String(500), nullable=True)
    nombre_original = db.Column(db.String(200), nullable=True)
    descripcion = db.Column(db.Text, nullable=False)
    orden = db.Column(db.Integer, nullable=False, default=0)
    subida_por = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=True)
    creada_en = db.Column(db.DateTime, nullable=False, default=utc_now)

    remision = db.relationship('RemisionComite', back_populates='evidencias')


class RemisionEvento(db.Model):
    """Bitácora inmutable: cada cambio de la remisión, con su autor."""

    __tablename__ = 'remisiones_comite_eventos'

    id = db.Column(db.Integer, primary_key=True)
    remision_id = db.Column(db.Integer, db.ForeignKey('remisiones_comite.id', ondelete='CASCADE'),
                            nullable=False, index=True)
    accion = db.Column(db.String(40), nullable=False)
    estado_anterior = db.Column(db.String(20), nullable=True)
    estado_nuevo = db.Column(db.String(20), nullable=True)
    nota = db.Column(db.Text, nullable=True)
    actor_id = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=True)
    fecha = db.Column(db.DateTime, nullable=False, default=utc_now)

    remision = db.relationship('RemisionComite', back_populates='eventos')
    actor = db.relationship('Instructor')
