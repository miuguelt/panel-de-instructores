"""Cola durable (outbox) para envíos de correo electrónico."""

from app import db
from app.helpers import utc_now


class CorreoPendiente(db.Model):
    """Mensaje pendiente o procesado de envío vía SMTP fuera del hilo HTTP."""

    __tablename__ = 'correos_pendientes'

    id = db.Column(db.Integer, primary_key=True)
    destinatario = db.Column(db.String(255), nullable=False, index=True)
    asunto = db.Column(db.String(255), nullable=False)
    cuerpo = db.Column(db.Text, nullable=False)
    origen = db.Column(db.String(40), nullable=False, default='sistema', server_default='sistema')
    estado = db.Column(db.String(20), nullable=False, default='pendiente', server_default='pendiente', index=True)
    intentos = db.Column(db.Integer, nullable=False, default=0, server_default='0')
    max_intentos = db.Column(db.Integer, nullable=False, default=3, server_default='3')
    proximo_intento = db.Column(db.DateTime, nullable=False, default=utc_now, index=True)
    ultimo_error = db.Column(db.Text, nullable=True)
    creado_en = db.Column(db.DateTime, nullable=False, default=utc_now)
    enviado_en = db.Column(db.DateTime, nullable=True)
