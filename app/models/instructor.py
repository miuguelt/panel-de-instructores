import sqlalchemy as sa
from flask import current_app, has_app_context
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from app import db, login_manager
from app.helpers import utc_now

ROLES = {
    'colaborador': 'Instructor',
    'coordinacion': 'Coordinación',
    'subdireccion': 'Subdirección',
    'admin': 'Administrador',
}
ROLES_COORDINACION = {'coordinacion', 'subdireccion', 'admin'}

VINCULACION_PLANTA = 'planta'
VINCULACION_CONTRATISTA = 'contratista'
TIPOS_VINCULACION = {
    VINCULACION_PLANTA: 'Funcionario de planta',
    VINCULACION_CONTRATISTA: 'Contratista (OPS)',
}
HORAS_PLANTA_DIRECTAS_SEMANA = 32.0
HORAS_PLANTA_JORNADA_SEMANA = 42.5
MODALIDADES_CONTRATISTA_HORAS = (160, 120, 80)
HORAS_CONTRATISTA_DEFECTO_MES = 160.0


def metodo_hash_password():
    """Método configurado para generar hashes; None deja el de Werkzeug (scrypt)."""
    if has_app_context():
        return current_app.config.get('PASSWORD_HASH_METHOD')
    from config import Config
    return Config.PASSWORD_HASH_METHOD


class Instructor(UserMixin, db.Model):
    __tablename__ = 'instructores'

    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(150), nullable=False)
    correo = db.Column(db.String(150), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    auth_version = db.Column(db.Integer, nullable=False, default=1, server_default='1')
    debe_cambiar_password = db.Column(db.Boolean, default=False, nullable=False, server_default=sa.false())
    password_reset_token_hash = db.Column(
        db.String(64), unique=True, index=True, nullable=True
    )
    password_reset_expires_at = db.Column(db.DateTime, nullable=True)
    rol = db.Column(db.String(20), nullable=False, default='colaborador')
    activo = db.Column(db.Boolean, default=True)
    creado_en = db.Column(db.DateTime, default=utc_now)
    ultima_conexion = db.Column(db.DateTime, nullable=True, index=True)
    equipo_id = db.Column(db.Integer, db.ForeignKey('equipos_ejecutores.id', name='fk_instructor_equipo'),
                          nullable=True, index=True)
    # Google identity (OAuth 2.0 + PKCE). Null for local-only accounts.
    google_sub = db.Column(db.String(255), unique=True, nullable=True, index=True)
    origen = db.Column(db.String(10), nullable=False, default='local', server_default='local')
    carrera_id = db.Column(db.Integer, db.ForeignKey('carreras.id', name='fk_instructor_carrera', ondelete='SET NULL'),
                           nullable=True, index=True)
    carrera_otra = db.Column(db.String(150), nullable=True)
    # Existing accounts are complete; new sign-ups must declare their career first.
    perfil_completo = db.Column(db.Boolean, nullable=False, default=True, server_default=sa.true())
    tipo_vinculacion = db.Column(db.String(20), nullable=True, index=True)
    horas_objetivo = db.Column(db.Float, nullable=True)
    contrato_inicio = db.Column(db.Date, nullable=True)
    contrato_fin = db.Column(db.Date, nullable=True)
    observacion_horas = db.Column(db.String(300), nullable=True)

    carrera = db.relationship('Carrera', foreign_keys=[carrera_id])
    equipo = db.relationship('EquipoEjecutor', foreign_keys=[equipo_id], back_populates='miembros')
    fichas = db.relationship('Ficha', backref='instructor', lazy='dynamic')
    fichas_asociadas = db.relationship('FichaInstructor', back_populates='instructor',
                                       lazy='dynamic', cascade='all, delete-orphan')

    def set_password(self, password):
        metodo = metodo_hash_password()
        self.password_hash = (generate_password_hash(password, method=metodo)
                              if metodo else generate_password_hash(password))

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def get_id(self):
        """Ata sesiones y cookies recordadas a la versión actual de credenciales."""
        return f'{self.id}:{self.auth_version or 1}'

    @property
    def es_admin(self):
        return self.rol == 'admin'

    @property
    def es_subdireccion(self):
        return self.rol == 'subdireccion'

    @property
    def puede_autorizar_excepciones_horas(self):
        """Solo Administración y Subdirección autorizan excepciones normativas de horas."""
        return self.rol in ('admin', 'subdireccion')

    @property
    def es_coordinacion(self):
        """Coordinación académica programa a todos los instructores; subdirección y admin también."""
        return self.rol in ROLES_COORDINACION

    @property
    def vinculacion_etiqueta(self):
        return TIPOS_VINCULACION.get(self.tipo_vinculacion, 'Sin definir')

    @property
    def es_planta(self):
        return self.tipo_vinculacion == VINCULACION_PLANTA

    @property
    def es_contratista(self):
        return self.tipo_vinculacion == VINCULACION_CONTRATISTA

    @property
    def horas_objetivo_efectivas(self):
        if self.horas_objetivo is not None and self.horas_objetivo > 0:
            return float(self.horas_objetivo)
        if self.tipo_vinculacion == VINCULACION_PLANTA:
            return HORAS_PLANTA_DIRECTAS_SEMANA
        if self.tipo_vinculacion == VINCULACION_CONTRATISTA:
            return HORAS_CONTRATISTA_DEFECTO_MES
        return None

    @property
    def equipos_liderados(self):
        from app.models.equipo import EquipoEjecutor
        return EquipoEjecutor.query.filter_by(lider_id=self.id, activo=True).order_by(EquipoEjecutor.nombre).all()

    @property
    def es_lider(self):
        return bool(self.equipos_liderados)

    @property
    def carrera_nombre(self):
        return self.carrera.nombre if self.carrera else (self.carrera_otra or '')

    def __repr__(self):
        return f'<Instructor {self.nombre}>'


@login_manager.user_loader
def load_user(user_id):
    if user_id is None:
        return None
    user_id = str(user_id).strip()
    if not user_id:
        return None

    # Las sesiones emitidas antes de auth_version conservan su formato numérico.
    # Se aceptan mientras la cuenta no haya restablecido su contraseña; al hacerlo,
    # la versión aumenta y también quedan invalidadas esas sesiones antiguas.
    if ':' not in user_id:
        try:
            instructor = db.session.get(Instructor, int(user_id))
        except (TypeError, ValueError):
            return None
        return instructor if instructor and instructor.activo and instructor.auth_version == 1 else None

    instructor_id, version = user_id.rsplit(':', 1)
    try:
        instructor = db.session.get(Instructor, int(instructor_id.strip()))
        version = int(version.strip())
    except (TypeError, ValueError):
        return None
    if instructor and instructor.activo and instructor.auth_version == version:
        return instructor
    return None
