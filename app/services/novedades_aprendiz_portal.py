"""Autogestión de novedades académicas desde el portal del aprendiz."""

from __future__ import annotations

from datetime import date
from typing import Any

from app import db
from app.helpers import fecha_hoy_colombia
from app.models.novedades import CAUSAS_APLAZAMIENTO, NovedadAprendiz, TIPOS_NOVEDAD
from app.services.alertas_notificaciones import registrar_notificacion
from app.services.novedades import ErrorNovedad, registrar_novedad


def listar_novedades_aprendiz(ficha_id: int, aprendiz_id: int) -> list[NovedadAprendiz]:
    """Lista las novedades del aprendiz en orden cronológico inverso."""
    return (
        NovedadAprendiz.query.filter_by(ficha_id=ficha_id, aprendiz_id=aprendiz_id)
        .order_by(NovedadAprendiz.fecha_solicitud.desc(), NovedadAprendiz.id.desc())
        .all()
    )


def _parsear_fecha_iso(raw: Any) -> date | None:
    texto = str(raw or '').strip()
    if not texto:
        return None
    try:
        return date.fromisoformat(texto)
    except ValueError as exc:
        raise ErrorNovedad('La fecha ingresada no tiene un formato válido (AAAA-MM-DD).') from exc


def radicar_novedad_por_aprendiz(aprendiz, ficha, datos: dict[str, Any]) -> NovedadAprendiz:
    """Permite al aprendiz radicar una solicitud de novedad en estado 'solicitada'."""
    tipo = (datos.get('tipo') or '').strip()
    if tipo not in TIPOS_NOVEDAD:
        raise ErrorNovedad('Selecciona el tipo de novedad que deseas solicitar.')
    motivo = (datos.get('motivo') or '').strip()
    if len(motivo) < 10:
        raise ErrorNovedad('Explica brevemente el motivo de tu solicitud (al menos 10 caracteres).')
    causa = (datos.get('causa') or '').strip() or None
    if tipo == 'aplazamiento' and causa not in CAUSAS_APLAZAMIENTO:
        raise ErrorNovedad('Selecciona la causa del aplazamiento (Acuerdo 009/2024, Art. 18).')
    soporte_url = ' '.join(str(datos.get('soporte_url') or '').split())[:300] or None
    if soporte_url and not (soporte_url.startswith('https://') or soporte_url.startswith('http://')):
        raise ErrorNovedad('El enlace de soporte debe iniciar con https:// o http://.')

    hoy = fecha_hoy_colombia()
    f_ini = _parsear_fecha_iso(datos.get('fecha_inicio'))
    f_fin = _parsear_fecha_iso(datos.get('fecha_fin'))

    novedad = registrar_novedad(
        aprendiz=aprendiz,
        ficha=ficha,
        tipo=tipo,
        fecha_solicitud=hoy,
        estado='solicitada',
        fecha_inicio=f_ini,
        fecha_fin=f_fin,
        causa=causa,
        observacion=motivo,
    )
    novedad.solicitada_por_aprendiz = True
    novedad.motivo_aprendiz = motivo
    novedad.soporte_url = soporte_url
    db.session.commit()

    if ficha.instructor_id:
        registrar_notificacion(
            'instructor',
            ficha.instructor_id,
            f'{aprendiz.nombre_completo} radicó una solicitud de {novedad.etiqueta_tipo.lower()} en la ficha {ficha.codigo}.',
            'general',
            f'novedad-aprendiz:{novedad.id}',
            ficha_id=ficha.id,
            url=f'/instructor/fichas/{ficha.id}/novedades-productiva#aprendiz-{aprendiz.id}',
            enviar_correo=False,
        )
        db.session.commit()
    return novedad
