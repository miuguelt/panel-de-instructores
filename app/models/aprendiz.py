from app import db
import re
from urllib.parse import urlsplit
import unicodedata


# Estados que cuentan como "en formacion": unicos habilitados para llamado a
# lista, turnos de aseo y ranking.
ESTADOS_EN_FORMACION = ('EN', 'EN_FORMACION')

# Estados que deben conservarse en la lectura académica de la planeación.
# Esta lista es deliberadamente explícita: si el reporte oficial incorpora un
# estado nuevo, una prueba debe obligar a decidir si entra o no en el avance.
ESTADOS_PLANEACION = (
    'EN',
    'EN_FORMACION',
    'INDUCCION',
    'CONDICIONADO',
    'POR_CERTIFICAR',
    'CERTIFICADO',
    'APLAZADO',
)

# Estados que todavía pueden recibir o cerrar resultados en el seguimiento.
# Certificado y Aplazado se conservan en el análisis histórico, pero no se
# presentan como aprendices actualmente activos.
ESTADOS_PLANEACION_ACTIVOS = (
    'EN',
    'EN_FORMACION',
    'INDUCCION',
    'CONDICIONADO',
    'POR_CERTIFICAR',
)

# Los condicionados y aprendices en inducción siguen asistiendo a clase: entran
# al llamado a lista y seguimiento, mientras ESTADOS_EN_FORMACION permanece
# intacto para los invariantes dorados de turnos de aseo.
ESTADOS_ASISTENCIA_Y_SEGUIMIENTO = ESTADOS_EN_FORMACION + ('CONDICIONADO', 'INDUCCION')
ESTADOS_LLAMADO_LISTA = ESTADOS_ASISTENCIA_Y_SEGUIMIENTO

# Etiquetas legibles para los estados que trae el reporte oficial de SENA.
ETIQUETAS_ESTADO = {
    'EN': 'En formación',
    'EN_FORMACION': 'En formación',
    'INDUCCION': 'Inducción',
    'CONDICIONADO': 'Condicionado',
    'POR_CERTIFICAR': 'Por certificar',
    'CERTIFICADO': 'Certificado',
    'RETIRO_VOLUNTARIO': 'Retiro voluntario',
    'RETIRADO': 'Retirado',
    'CANCELADO': 'Cancelado',
    'TRASLADADO': 'Trasladado',
    'DESERCION': 'Deserción',
    'NO_APTO': 'No apto',
    'APLAZADO': 'Aplazado',
    'EN_APLAZAMIENTO': 'En aplazamiento',
}

# Tono de badge por estado para las vistas de gestion.
TONOS_ESTADO = {
    'EN': 'success',
    'EN_FORMACION': 'success',
    'INDUCCION': 'info',
    'CONDICIONADO': 'warning',
    'POR_CERTIFICAR': 'info',
    'CERTIFICADO': 'success',
    'RETIRO_VOLUNTARIO': 'danger',
    'RETIRADO': 'danger',
    'CANCELADO': 'danger',
    'TRASLADADO': 'secondary',
    'DESERCION': 'danger',
    'NO_APTO': 'danger',
    'APLAZADO': 'secondary',
    'EN_APLAZAMIENTO': 'secondary',
}


def normalizar_estado(estado):
    """Normaliza estados del Excel y de registros antiguos para compararlos."""
    texto = unicodedata.normalize('NFKD', str(estado or '').strip())
    texto = ''.join(caracter for caracter in texto if not unicodedata.combining(caracter))
    return re.sub(r'[^A-Z0-9]+', '_', texto.upper()).strip('_')


def etiqueta_estado(estado):
    """Convierte el estado tecnico en un texto legible para la UI."""
    if not estado:
        return 'Sin estado'
    normalizado = normalizar_estado(estado)
    return ETIQUETAS_ESTADO.get(normalizado, normalizado.replace('_', ' ').title())


def tono_estado(estado):
    """Devuelve la clase de badge adecuada para el estado del aprendiz."""
    return TONOS_ESTADO.get(normalizar_estado(estado), 'secondary')


def normalizar_url_portafolio(url, tipo=None):
    """Normaliza y valida enlaces web para portafolio (GitHub, Notion, etc.)."""
    if not url:
        return None
    url_texto = str(url).strip()
    if not url_texto:
        return None
    if not re.match(r'^https?://', url_texto, re.IGNORECASE):
        url_texto = f'https://{url_texto}'
    if len(url_texto) > 500:
        raise ValueError('El enlace no puede superar los 500 caracteres.')

    patron_url = re.compile(
        r'^https?://'
        r'(?:(?:[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?\.)+[A-Z]{2,6}\.?|'
        r'localhost|'
        r'\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})'
        r'(?::\d+)?'
        r'(?:/?|[/?]\S+)$',
        re.IGNORECASE,
    )
    if not patron_url.match(url_texto):
        raise ValueError('La dirección web ingresada no tiene una estructura válida.')

    dominio = (urlsplit(url_texto).hostname or '').lower().rstrip('.')
    if tipo == 'github' and not (dominio == 'github.com' or dominio.endswith('.github.com')):
        raise ValueError('El enlace de GitHub debe pertenecer al dominio github.com.')
    if tipo == 'notion' and not any(
        dominio == permitido or dominio.endswith('.' + permitido)
        for permitido in ('notion.so', 'notion.site')
    ):
        raise ValueError('El enlace de Notion debe pertenecer al dominio notion.so o notion.site.')

    return url_texto


class Aprendiz(db.Model):
    __tablename__ = 'aprendices'

    id = db.Column(db.Integer, primary_key=True)
    documento = db.Column(db.String(20), nullable=False, index=True)
    nombre = db.Column(db.String(100), nullable=False)
    apellidos = db.Column(db.String(150), nullable=False)
    tipo_documento = db.Column(db.String(5), default='CC')
    correo = db.Column(db.String(150), nullable=True)
    estado = db.Column(db.String(20), default='EN_FORMACION')
    activo = db.Column(
        db.Boolean, nullable=False, default=True, server_default=db.true()
    )
    # Este rol es deliberadamente independiente del usuario instructor. Solo
    # habilita operaciones operativas acotadas dentro de la ficha.
    rol_administrativo = db.Column(
        db.Boolean, nullable=False, default=False, server_default=db.false()
    )
    ficha_id = db.Column(db.Integer, db.ForeignKey('fichas.id'), nullable=False, index=True)
    enlace_github = db.Column(db.String(500), nullable=True)
    enlace_notion = db.Column(db.String(500), nullable=True)
    pin_hash = db.Column(db.String(256), nullable=True)
    pin_actualizado_en = db.Column(db.DateTime, nullable=True)
    acepto_habeas_data_en = db.Column(db.DateTime, nullable=True)
    acudiente_nombre = db.Column(db.String(150), nullable=True)
    acudiente_documento = db.Column(db.String(30), nullable=True)
    acudiente_autorizacion_en = db.Column(db.DateTime, nullable=True)

    registros_asistencia = db.relationship('RegistroAsistencia', backref='aprendiz',
                                           lazy='dynamic', cascade='all, delete-orphan')
    entregas = db.relationship('Entrega', backref='aprendiz', lazy='dynamic',
                               cascade='all, delete-orphan')

    __table_args__ = (
        db.UniqueConstraint('documento', 'ficha_id', name='uq_aprendiz_documento_ficha'),
        db.Index('ix_aprendices_ficha_estado', 'ficha_id', 'estado'),
    )

    @classmethod
    def query_en_formacion(cls, ficha_id, solo_activos=True):
        """Query de aprendices de la ficha que siguen en formacion."""
        consulta = cls.query.filter(
            cls.ficha_id == ficha_id,
            cls.estado.in_(ESTADOS_EN_FORMACION),
        )
        if solo_activos:
            consulta = consulta.filter(cls.activo.is_(True))
        return consulta

    @classmethod
    def query_llamado_lista(cls, ficha_id, solo_activos=True):
        """Query de aprendices que participan en el llamado a lista:
        en formacion, condicionados e induccion, excluyendo deshabilitados."""
        consulta = cls.query.filter(
            cls.ficha_id == ficha_id,
            cls.estado.in_(ESTADOS_LLAMADO_LISTA),
        )
        if solo_activos:
            consulta = consulta.filter(cls.activo.is_(True))
        return consulta

    @classmethod
    def query_para_seguimiento(cls, ficha_id, solo_activos=True):
        """Query de aprendices sujetos a alertas y seguimiento (incluye condicionados e inducción)."""
        consulta = cls.query.filter(
            cls.ficha_id == ficha_id,
            cls.estado.in_(ESTADOS_ASISTENCIA_Y_SEGUIMIENTO),
        )
        if solo_activos:
            consulta = consulta.filter(cls.activo.is_(True))
        return consulta

    def set_pin(self, pin: str) -> None:
        from werkzeug.security import generate_password_hash
        from app.helpers import utc_now
        from app.models.instructor import metodo_hash_password

        metodo = metodo_hash_password()
        self.pin_hash = (
            generate_password_hash(pin, method=metodo)
            if metodo else generate_password_hash(pin)
        )
        self.pin_actualizado_en = utc_now()

    def check_pin(self, pin: str) -> bool:
        from werkzeug.security import check_password_hash
        return bool(self.pin_hash and pin and check_password_hash(self.pin_hash, pin))

    @property
    def tiene_pin(self) -> bool:
        return bool(self.pin_hash)

    @property
    def es_menor_edad(self) -> bool:
        return (self.tipo_documento or '').strip().upper() == 'TI'

    @property
    def en_formacion(self):
        return self.estado in ESTADOS_EN_FORMACION and self.activo

    @property
    def deshabilitado(self):
        """Indica si el aprendiz ha sido excluido de ranking, aseo, llamado a lista y grupos."""
        return not self.activo

    def deshabilitar(self):
        """Deshabilita al aprendiz para que no participe en ranking, aseo, llamado a lista ni grupos."""
        self.activo = False

    def habilitar(self):
        """Habilita al aprendiz para que participe en ranking, aseo, llamado a lista y grupos."""
        self.activo = True

    @property
    def es_aprendiz_administrador(self):
        """Indica si el aprendiz tiene herramientas operativas delegadas."""
        return bool(self.rol_administrativo)

    @property
    def estado_normalizado(self):
        return normalizar_estado(self.estado)

    @property
    def incluido_en_planeacion(self):
        return self.estado_normalizado in ESTADOS_PLANEACION

    @property
    def activo_en_planeacion(self):
        return self.estado_normalizado in ESTADOS_PLANEACION_ACTIVOS

    @property
    def tiene_enlaces_portafolio(self):
        """Indica si el aprendiz tiene registrado al menos uno de sus enlaces de portafolio."""
        return bool(self.enlace_github or self.enlace_notion)

    @property
    def nombre_completo(self):
        return f'{self.nombre} {self.apellidos}'

    def __repr__(self):
        return f'<Aprendiz {self.documento} - {self.nombre} {self.apellidos}>'
