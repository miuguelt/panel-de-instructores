import base64
import hashlib

from cryptography.fernet import Fernet
from flask import current_app

from app.helpers import utc_now

from app import db


class ConfiguracionAlertas(db.Model):
    __tablename__ = 'configuracion_alertas'

    id = db.Column(db.Integer, primary_key=True)
    ficha_id = db.Column(db.Integer, db.ForeignKey('fichas.id'), nullable=False, unique=True)
    umbral_amarillo = db.Column(db.Integer, default=3)
    umbral_rojo = db.Column(db.Integer, default=6)
    max_fallas_trimestre_laboral = db.Column(db.Integer, default=3)


class ConfiguracionAlertasComite(db.Model):
    __tablename__ = 'configuracion_alertas_comite'

    id = db.Column(db.Integer, primary_key=True)
    ficha_id = db.Column(db.Integer, db.ForeignKey('fichas.id'), nullable=False, unique=True)

    # --- Valores de referencia del Acuerdo 009 de 2024 ---
    umbral_fallas_consecutivas = db.Column(db.Integer, nullable=False, default=3)
    umbral_fallas_acumuladas = db.Column(db.Integer, nullable=False, default=5)
    umbral_fallas_esporadicas = db.Column(db.Integer, nullable=False, default=5)
    periodo_dias_esporadicas = db.Column(db.Integer, nullable=False, default=90)
    umbral_tareas_incumplidas = db.Column(db.Integer, nullable=False, default=3)
    dias_plazo_justificacion = db.Column(db.Integer, nullable=False, default=5, server_default="5")

    # --- Umbrales preventivos configurables del panel ---
    porcentaje_minimo_asistencia = db.Column(db.Integer, nullable=False, default=75)
    auto_escalar_dias = db.Column(db.Integer, nullable=False, default=15)

    # --- Formación integral (observador del aprendiz) ---
    # Llamados de atención en la ventana que abren un caso de seguimiento.
    # En 0 la regla queda desactivada: hay fichas donde la bitácora se usa como
    # registro descriptivo y no debe generar alertas por sí sola.
    umbral_notas_negativas = db.Column(
        db.Integer, nullable=False, default=3, server_default='3'
    )
    periodo_dias_notas = db.Column(
        db.Integer, nullable=False, default=30, server_default='30'
    )

    correo_habilitado = db.Column(db.Boolean, nullable=False, default=False)
    actualizada_en = db.Column(db.DateTime, nullable=False, default=utc_now,
                               onupdate=utc_now)


class Alerta(db.Model):
    __tablename__ = 'alertas'

    id = db.Column(db.Integer, primary_key=True)
    # Puede ser una alerta individual o un aviso general del cronograma de la ficha.
    aprendiz_id = db.Column(db.Integer, db.ForeignKey('aprendices.id'), nullable=True, index=True)
    ficha_id = db.Column(db.Integer, db.ForeignKey('fichas.id'), nullable=False, index=True)
    tipo = db.Column(db.String(30), nullable=False, default='asistencia')
    nivel = db.Column(db.String(20), nullable=False, default='amarilla')
    titulo = db.Column(db.String(180), nullable=False)
    mensaje = db.Column(db.Text, nullable=False)
    detalle_json = db.Column(db.JSON, nullable=True)
    fecha_generada = db.Column(db.DateTime, nullable=False, default=utc_now, index=True)
    estado = db.Column(db.String(30), nullable=False, default='activa', index=True)
    observaciones = db.Column(db.Text, nullable=True)
    fecha_resuelta = db.Column(db.DateTime, nullable=True)
    resuelta_por = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=True)
    fecha_escalada = db.Column(db.DateTime, nullable=True)
    escalada_por = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=True)
    auto_escalada = db.Column(db.Boolean, nullable=False, default=False)
    fecha_ultima_evaluacion = db.Column(db.DateTime, nullable=True)
    origen_manual = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    fecha_informe_comite = db.Column(db.Date, nullable=True)
    fecha_citacion_comite = db.Column(db.Date, nullable=True)
    acta_comite = db.Column(db.String(60), nullable=True)
    decision_comite = db.Column(db.String(40), nullable=True)
    reabierta_en = db.Column(db.DateTime, nullable=True)
    reabierta_por = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=True)
    motivo_reapertura = db.Column(db.Text, nullable=True)
    # Remisión formal a comité que absorbió esta alerta (expediente con formato de queja).
    remision_id = db.Column(db.Integer, db.ForeignKey('remisiones_comite.id', ondelete='SET NULL'),
                            nullable=True, index=True)

    aprendiz = db.relationship('Aprendiz', backref=db.backref('alertas', lazy='dynamic'))
    ficha = db.relationship('Ficha', backref=db.backref('alertas', lazy='dynamic'))

    __table_args__ = (
        db.Index('ix_alertas_ficha_estado', 'ficha_id', 'estado'),
    )


class Notificacion(db.Model):
    __tablename__ = 'notificaciones'

    id = db.Column(db.Integer, primary_key=True)
    destinatario_tipo = db.Column(db.String(20), nullable=False, index=True)
    destinatario_id = db.Column(db.Integer, nullable=False, index=True)
    ficha_id = db.Column(db.Integer, db.ForeignKey('fichas.id'), nullable=True, index=True)
    mensaje = db.Column(db.Text, nullable=False)
    tipo = db.Column(db.String(40), nullable=False, default='general')
    url = db.Column(db.String(500), nullable=True)
    clave = db.Column(db.String(180), nullable=False)
    fecha_creada = db.Column(db.DateTime, nullable=False, default=utc_now, index=True)
    leida = db.Column(db.Boolean, nullable=False, default=False, index=True)
    leida_en = db.Column(db.DateTime, nullable=True)

    ficha = db.relationship('Ficha', backref=db.backref('notificaciones', lazy='dynamic'))

    __table_args__ = (
        db.UniqueConstraint('destinatario_tipo', 'destinatario_id', 'clave',
                            name='uq_notificacion_destinatario_clave'),
        db.Index(
            'ix_notificaciones_destinatario_leida',
            'destinatario_tipo', 'destinatario_id', 'leida',
        ),
    )


class PushSubscription(db.Model):
    """Suscripción voluntaria de Web Push vinculada a una sesión de aprendiz."""

    __tablename__ = 'aprendiz_push_subscriptions'

    id = db.Column(db.Integer, primary_key=True)
    aprendiz_id = db.Column(
        db.Integer, db.ForeignKey('aprendices.id', ondelete='CASCADE'),
        nullable=False, index=True,
    )
    ficha_id = db.Column(
        db.Integer, db.ForeignKey('fichas.id', ondelete='CASCADE'),
        nullable=False, index=True,
    )
    endpoint_hash = db.Column(db.String(64), nullable=False, unique=True)
    endpoint_cifrado = db.Column(db.Text, nullable=False)
    p256dh_cifrado = db.Column(db.Text, nullable=False)
    auth_cifrado = db.Column(db.Text, nullable=False)
    creada_en = db.Column(db.DateTime, nullable=False, default=utc_now)
    actualizada_en = db.Column(db.DateTime, nullable=False, default=utc_now, onupdate=utc_now)

    aprendiz = db.relationship('Aprendiz', backref=db.backref(
        'suscripciones_push', lazy='dynamic', cascade='all, delete-orphan'
    ))

    def _cifrador(self):
        secreto = current_app.config.get('SECRET_KEY')
        if not secreto:
            raise RuntimeError('Falta SECRET_KEY para proteger las suscripciones Web Push.')
        derivada = hashlib.sha256(
            ('panel-aprendiz-web-push:' + str(secreto)).encode('utf-8')
        ).digest()
        return Fernet(base64.urlsafe_b64encode(derivada))

    def _cifrar(self, valor):
        return self._cifrador().encrypt(str(valor).encode('utf-8')).decode('ascii')

    def _descifrar(self, valor):
        return self._cifrador().decrypt(valor.encode('ascii')).decode('utf-8')

    @property
    def endpoint(self):
        return self._descifrar(self.endpoint_cifrado)

    @endpoint.setter
    def endpoint(self, valor):
        self.endpoint_hash = hashlib.sha256(str(valor).encode('utf-8')).hexdigest()
        self.endpoint_cifrado = self._cifrar(valor)

    @property
    def p256dh(self):
        return self._descifrar(self.p256dh_cifrado)

    @p256dh.setter
    def p256dh(self, valor):
        self.p256dh_cifrado = self._cifrar(valor)

    @property
    def auth(self):
        return self._descifrar(self.auth_cifrado)

    @auth.setter
    def auth(self, valor):
        self.auth_cifrado = self._cifrar(valor)


class PushDispatch(db.Model):
    """Buzón transaccional para enviar avisos sin bloquear la calificación."""

    __tablename__ = 'aprendiz_push_dispatches'

    id = db.Column(db.Integer, primary_key=True)
    notificacion_id = db.Column(
        db.Integer, db.ForeignKey('notificaciones.id', ondelete='CASCADE'),
        nullable=False, index=True,
    )
    aprendiz_id = db.Column(
        db.Integer, db.ForeignKey('aprendices.id', ondelete='CASCADE'),
        nullable=False, index=True,
    )
    ficha_id = db.Column(
        db.Integer, db.ForeignKey('fichas.id', ondelete='CASCADE'),
        nullable=False, index=True,
    )
    suscripcion_id = db.Column(
        db.Integer,
        db.ForeignKey('aprendiz_push_subscriptions.id', ondelete='SET NULL'),
        nullable=True, index=True,
    )
    estado = db.Column(db.String(20), nullable=False, default='pendiente', index=True)
    intentos = db.Column(db.Integer, nullable=False, default=0)
    disponible_en = db.Column(db.DateTime, nullable=False, default=utc_now, index=True)
    creado_en = db.Column(db.DateTime, nullable=False, default=utc_now)
    enviado_en = db.Column(db.DateTime, nullable=True)
    ultimo_error = db.Column(db.String(80), nullable=True)

    notificacion = db.relationship('Notificacion')

    __table_args__ = (
        db.UniqueConstraint(
            'notificacion_id', 'suscripcion_id', name='uq_push_dispatch_notificacion_suscripcion'
        ),
    )


class PlanMejoramiento(db.Model):
    __tablename__ = 'planes_mejoramiento'

    id = db.Column(db.Integer, primary_key=True)
    aprendiz_id = db.Column(db.Integer, db.ForeignKey('aprendices.id'), nullable=False, index=True)
    ficha_id = db.Column(db.Integer, db.ForeignKey('fichas.id'), nullable=False, index=True)
    alerta_id = db.Column(db.Integer, db.ForeignKey('alertas.id'), nullable=True)
    tarea_id = db.Column(db.Integer, db.ForeignKey('tareas.id'), nullable=True, index=True)
    fecha_creacion = db.Column(db.DateTime, nullable=False, default=utc_now)
    fecha_limite = db.Column(db.DateTime, nullable=True)
    fecha_cumplimiento = db.Column(db.DateTime, nullable=True)
    actividades = db.Column(db.Text, nullable=False)
    estado = db.Column(db.String(20), nullable=False, default='pendiente', index=True)
    observaciones_instructor = db.Column(db.Text, nullable=True)
    observaciones_aprendiz = db.Column(db.Text, nullable=True)
    evidencia_url = db.Column(db.String(500), nullable=True)
    evidencia_enviada_en = db.Column(db.DateTime, nullable=True)
    # Fase del proyecto formativo: el tope de planes es por fase (Art. 46, par. 1).
    fase = db.Column(db.String(30), nullable=True)
    tipo = db.Column(db.String(20), nullable=False, default='academico', server_default='academico')
    modalidad_cierre = db.Column(
        db.String(25), nullable=False, default='evidencia_digital', server_default='evidencia_digital'
    )
    criterios_evaluacion = db.Column(db.Text, nullable=True)
    motivo_excepcion_llamados = db.Column(db.Text, nullable=True)
    llamados_vinculados_json = db.Column(db.JSON, nullable=True)
    acuse_aprendiz_en = db.Column(db.DateTime, nullable=True)
    observacion_concertacion_aprendiz = db.Column(db.Text, nullable=True)
    remision_id = db.Column(
        db.Integer, db.ForeignKey('remisiones_comite.id', ondelete='SET NULL'),
        nullable=True, index=True,
    )
    creado_por = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=True)
    devuelto_en = db.Column(db.DateTime, nullable=True)
    anulado_en = db.Column(db.DateTime, nullable=True)
    anulado_por = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=True)
    motivo_anulacion = db.Column(db.Text, nullable=True)
    actualizado_en = db.Column(db.DateTime, nullable=True)

    aprendiz = db.relationship('Aprendiz', backref=db.backref('planes_mejoramiento', lazy='dynamic'))
    ficha = db.relationship('Ficha', backref=db.backref('planes_mejoramiento', lazy='dynamic'))
    alerta = db.relationship('Alerta', backref=db.backref('planes_mejoramiento', lazy='dynamic'))
    tarea = db.relationship('Tarea', backref=db.backref('planes_mejoramiento', lazy='dynamic'))
    remision = db.relationship('RemisionComite', backref=db.backref('planes_mejoramiento', lazy='dynamic'))

    @property
    def vigente(self):
        return self.anulado_en is None and self.estado != 'anulado'

    @property
    def esta_abierto(self):
        if not self.vigente:
            return False
        if self.estado in ('pendiente', 'requiere_ajustes'):
            return True
        return self.estado == 'vencido' and self.remision_id is None


class LlamadoAtencion(db.Model):
    """Llamado de atención escrito: medida formativa previa al plan de mejoramiento.

    Acuerdo 009 de 2024, Art. 46: hasta dos académicos por fase del proyecto
    formativo (num. 1, lit. a, pág. 37) y hasta dos disciplinarios durante el
    programa (num. 2, lit. a, pág. 38).
    """

    __tablename__ = 'llamados_atencion'

    id = db.Column(db.Integer, primary_key=True)
    aprendiz_id = db.Column(db.Integer, db.ForeignKey('aprendices.id'), nullable=False, index=True)
    ficha_id = db.Column(db.Integer, db.ForeignKey('fichas.id'), nullable=False, index=True)
    tipo = db.Column(db.String(20), nullable=False)
    etapa = db.Column(db.String(20), nullable=False, default='lectiva')
    fase = db.Column(db.String(30), nullable=True)
    numero = db.Column(db.Integer, nullable=False)
    fecha = db.Column(db.Date, nullable=False)
    descripcion = db.Column(db.Text, nullable=False)
    orientaciones = db.Column(db.Text, nullable=True)
    alerta_id = db.Column(db.Integer, db.ForeignKey('alertas.id'), nullable=True)
    creado_por = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=True)
    creado_en = db.Column(db.DateTime, nullable=False, default=utc_now)
    # Derecho de defensa: el aprendiz puede dejar sus descargos por escrito.
    descargos = db.Column(db.Text, nullable=True)
    descargos_en = db.Column(db.DateTime, nullable=True)
    # Un llamado mal registrado se anula con motivo; no se borra ni cuenta en el tope.
    anulado_en = db.Column(db.DateTime, nullable=True)
    anulado_por = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=True)
    motivo_anulacion = db.Column(db.Text, nullable=True)

    aprendiz = db.relationship('Aprendiz', backref=db.backref('llamados_atencion', lazy='dynamic'))

    @property
    def vigente(self):
        return self.anulado_en is None

    __table_args__ = (
        db.Index('ix_llamados_aprendiz_tipo', 'aprendiz_id', 'tipo'),
    )
