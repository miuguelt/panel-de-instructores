"""Utilidades de normalización de texto, fechas, estados y clasificación."""

from datetime import datetime, date, timedelta, timezone
from difflib import SequenceMatcher
import re
import unicodedata
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_TECHNICAL_KEYWORDS = (
    'software', 'programac', 'desarrollo de software', 'desarrollar la solucion',
    'requisitos tecnic', 'propuesta tecnic', 'estandares tecnic',
    'calidad del servicio de software', 'base de datos', 'base datos',
    'proyectos de construcc', 'medir construcc', 'planos', 'dibujo', 'induccion',
)

_INGLES_KEYWORDS = (
    'ingl', 'english', 'lengua inglesa',
)

_TRANSVERSAL_KEYWORDS = (
    'comunicac', 'expres', 'redacci', 'ortograf',
    'trabajo en equipo', 'colaborativ',
    'herramientas informatic', 'utilizar herramientas',
    'razonar cuantitativ', 'matem', 'logica',
    'aprendizaje autonom', 'autogesti',
    'etic', 'valores', 'ciudadan', 'convivencia', 'derechos fundamental',
    'cultura de paz', 'enrique low',
    'lectura critica', 'interpretaci',
    'emprend', 'innovaci',
    'seguridad y salud', 'salud ocupacional', 'bienestar', 'actividad fisica', 'habitos salud',
    'ciencias natural',
    'investigaci',
    'recursos financier',
    'atender client',
    'medio ambient', 'ambiental',
    'etapa practica',
)

_JUICIOS_PENDIENTES = {
    '', 'POR EVALUAR', 'PENDIENTE', 'SIN EVALUAR', 'EN FORMACIÓN', 'EN FORMACION',
}


class ErrorImportacion(ValueError):
    """Error legible para el usuario al validar un archivo de importación."""


def _texto(valor):
    if valor is None:
        return ''
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return re.sub(r'\s+', ' ', str(valor).strip())


def _clave(valor):
    texto = unicodedata.normalize('NFKD', _texto(valor))
    return ''.join(c for c in texto if not unicodedata.combining(c)).lower()


def _codigo_programa(valor):
    """Normaliza códigos con versión, por ejemplo ``228118 v 1.0``."""
    texto = _texto(valor)
    coincidencia = re.match(r'(\d+)', texto)
    return coincidencia.group(1) if coincidencia else _clave(texto)


def _nombres_programa_compatibles(nombre_a, nombre_b):
    primero = _clave(nombre_a)
    segundo = _clave(nombre_b)
    if not primero or not segundo:
        return True
    if primero in segundo or segundo in primero:
        return True
    return SequenceMatcher(None, primero, segundo).ratio() >= 0.55


def clasificar_competencia(nombre_competencia):
    """Clasifica una competencia en técnica, inglés o transversal."""
    if not nombre_competencia:
        return 'tecnica'
    texto = _clave(nombre_competencia)
    for kw in _TECHNICAL_KEYWORDS:
        if kw in texto:
            return 'tecnica'
    for kw in _INGLES_KEYWORDS:
        if kw in texto:
            return 'ingles'
    for kw in _TRANSVERSAL_KEYWORDS:
        if kw in texto:
            return 'transversal'
    return 'tecnica'


def _fecha(valor):
    if isinstance(valor, datetime):
        return valor
    if isinstance(valor, date):
        return datetime.combine(valor, datetime.min.time())
    texto = _texto(valor)
    if not texto:
        return None
    if isinstance(valor, (int, float)) and float(valor) > 20000:
        try:
            return datetime(1899, 12, 30) + timedelta(days=float(valor))
        except (OverflowError, ValueError):
            return None
    for formato in (
        '%d/%m/%Y %H:%M:%S', '%d/%m/%Y %H:%M', '%d/%m/%Y',
        '%Y-%m-%d %H:%M:%S', '%Y-%m-%d',
    ):
        try:
            return datetime.strptime(texto, formato)
        except ValueError:
            continue
    return None


def _estado_aprendiz(valor):
    estado = _clave(valor).upper().replace(' ', '_').replace('-', '_')
    return estado or 'EN_FORMACION'


def _juicio_evaluado(juicio):
    """Indica si un juicio contiene un resultado que se debe anunciar."""
    return _texto(juicio).upper() not in _JUICIOS_PENDIENTES


def _formatear_fecha_colombia(dt):
    """Formatea un datetime UTC naive en hora local de Colombia."""
    if not dt:
        return None
    utc_dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
    try:
        local_dt = utc_dt.astimezone(ZoneInfo('America/Bogota'))
    except ZoneInfoNotFoundError:
        local_dt = utc_dt.astimezone(timezone(timedelta(hours=-5)))
    return local_dt.strftime('%d/%m/%Y %H:%M')
