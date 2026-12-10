"""Precargas diarias y recuperación de trabajos pendientes del worker."""

from __future__ import annotations

import logging
from datetime import timedelta

from app import db
from app.helpers import utc_now
from app.models import ArchivoFichaVersion, Ficha, ImportacionJob

log = logging.getLogger(__name__)


def encolar_precargas_diarias(flask_app, hoy=None):
    """Encola los panoramas de las fichas para que la primera visita no los calcule."""
    from app.models.archivo_ficha import TIPO_PLANEACION
    from app.services.importacion_jobs import encolar_recalculo_resumen
    from app.services.resultados_persistidos import fecha_corte_bogota

    fecha = hoy or fecha_corte_bogota()
    with flask_app.app_context():
        fichas = (
            db.session.query(Ficha.id, Ficha.instructor_id)
            .join(ArchivoFichaVersion, ArchivoFichaVersion.ficha_id == Ficha.id)
            .filter(
                ArchivoFichaVersion.tipo == TIPO_PLANEACION,
                ArchivoFichaVersion.estado == 'procesado',
            )
            .distinct()
            .all()
        )

        encoladas = 0
        for ficha_id, instructor_id in fichas:
            try:
                trabajo = encolar_recalculo_resumen(ficha_id, instructor_id)
                encoladas += trabajo.estado == 'encolado'
                if trabajo.estado != 'encolado':
                    log.warning(
                        'No quedó encolada la precarga diaria de la ficha %s (estado=%s).',
                        ficha_id, trabajo.estado,
                    )
            except Exception:
                db.session.rollback()
                log.exception('No se pudo programar la precarga diaria de la ficha %s.', ficha_id)

        log.info(
            'Precarga diaria de panoramas: fecha=%s fichas=%s trabajos_encolados=%s',
            fecha.isoformat(), len(fichas), encoladas,
        )
        return encoladas


def programar_precargas_si_nuevo_dia(flask_app, ultima_fecha, encolar_fn=None):
    """Encola la precarga una sola vez por día de Colombia mientras vive el worker."""
    from app.services.resultados_persistidos import fecha_corte_bogota

    fecha = fecha_corte_bogota()
    if fecha == ultima_fecha:
        return ultima_fecha
    if encolar_fn is not None:
        encolar_fn(fecha)
    else:
        encolar_precargas_diarias(flask_app, fecha)
    return fecha


def recuperar_importaciones_pendientes(
    flask_app,
    procesar_fn,
    antiguedad_encolado_seg=30,
    timeout_procesando_min=10,
):
    """Recupera trabajos de importación huérfanos o estancados desde la base de datos."""
    from sqlalchemy import and_, or_

    ahora = utc_now()
    corte_encolado = ahora - timedelta(seconds=antiguedad_encolado_seg)
    corte_procesando = ahora - timedelta(minutes=timeout_procesando_min)
    recuperados = []
    with flask_app.app_context():
        try:
            trabajos = (
                ImportacionJob.query.filter(
                    or_(
                        and_(
                            ImportacionJob.estado == 'encolado',
                            ImportacionJob.creado_en <= corte_encolado,
                        ),
                        and_(
                            ImportacionJob.estado == 'procesando',
                            ImportacionJob.iniciado_en.isnot(None),
                            ImportacionJob.iniciado_en <= corte_procesando,
                        ),
                    )
                )
                .order_by(ImportacionJob.creado_en)
                .limit(5)
                .all()
            )
            hubo_cambios = False
            for trabajo in trabajos:
                if trabajo.estado == 'procesando':
                    trabajo.estado = 'encolado'
                    trabajo.iniciado_en = None
                    hubo_cambios = True
                recuperados.append(trabajo.id)
            if hubo_cambios:
                db.session.commit()
        finally:
            db.session.remove()

    for trabajo_id in recuperados:
        log.warning('Recuperando importación pendiente o estancada #%s desde BD.', trabajo_id)
        procesar_fn(trabajo_id)
    return len(recuperados)
