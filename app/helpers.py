import re
from datetime import datetime, timedelta, timezone


COLOMBIA_TZ = timezone(timedelta(hours=-5))


def utc_now():
    """Return the current UTC time as a naive datetime (compatible with existing columns).

    Replaces the deprecated ``datetime.utcnow()`` while keeping the return type
    identical (naive ``datetime``) so existing ``db.Column(db.DateTime, ...)``
    defaults keep working without a schema migration.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)


def fecha_hoy_colombia(ahora=None):
    """Devuelve la fecha calendario actual en hora de Colombia (UTC-5)."""
    if ahora is None:
        return datetime.now(COLOMBIA_TZ).date()
    if isinstance(ahora, datetime):
        ref = ahora if ahora.tzinfo is not None else ahora.replace(tzinfo=timezone.utc)
        return ref.astimezone(COLOMBIA_TZ).date()
    return ahora

from app.services.archivos import ArchivoService


_INSTRUCTOR_DOCUMENT_PATTERN = re.compile(
    r'^\s*(?:C\.?\s*C\.?|CC)\s*[:#-]?\s*'
    r'(?:\d[\d.\s-]*\d|\d+)\s*(?:[–—-]\s*|:\s*)?',
    re.IGNORECASE,
)
_LEADING_DOCUMENT_PATTERN = re.compile(
    r'^\s*\d[\d.\s-]{4,}\d\s*[–—-]\s*',
)


def strip_document_id(value):
    """Remove a leading instructor document number for public display."""
    if value is None:
        return value

    text = str(value).strip()
    cleaned = _INSTRUCTOR_DOCUMENT_PATTERN.sub('', text, count=1)
    if cleaned == text:
        cleaned = _LEADING_DOCUMENT_PATTERN.sub('', text, count=1)

    return cleaned.strip(' :\t-–—') or 'Instructor'


def obtener_tamanos_materiales(materiales, upload_folder):
    """Deprecated: usar ArchivoService.obtener_tamano() directo."""
    return {m.id: ArchivoService.obtener_tamano(m.url_archivo) for m in materiales}
