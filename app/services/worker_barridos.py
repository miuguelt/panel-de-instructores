"""Barridos normativos diarios ejecutados por el worker en segundo plano."""

from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Any

from app import db
from app.helpers import fecha_hoy_colombia
from app.models.archivo_ficha import ArchivoFichaVersion, TIPO_REPORTE_JUICIOS
from app.models.comite import ESTADO_CUMPLIMIENTO, RemisionComite
from app.models.ficha import Ficha
from app.models.instructor import Instructor, ROLES_COORDINACION, VINCULACION_CONTRATISTA
from app.services.alertas_evaluacion import ejecutar_revision_automatica
from app.services.alertas_notificaciones import registrar_notificacion
from app.services.alertas_planes import vencer_planes_pendientes
from app.services.comite_coordinacion_acciones import avisar_cumplimientos_vencidos

log = logging.getLogger(__name__)


def _destinatarios_coordinacion() -> list[Instructor]:
    return Instructor.query.filter(
        Instructor.activo.is_(True),
        Instructor.rol.in_(ROLES_COORDINACION),
    ).all()


def notificar_contratos_ops_por_vencer(hoy: date | None = None, dias_anticipacion: int = 15) -> int:
    """Avisa a coordinación cuando un contrato OPS vence dentro de `dias_anticipacion` días."""
    fecha_ref = hoy or fecha_hoy_colombia()
    limite = fecha_ref + timedelta(days=dias_anticipacion)
    contratistas = Instructor.query.filter(
        Instructor.activo.is_(True),
        Instructor.tipo_vinculacion == VINCULACION_CONTRATISTA,
        Instructor.contrato_fin.isnot(None),
        Instructor.contrato_fin >= fecha_ref,
        Instructor.contrato_fin <= limite,
    ).all()
    if not contratistas:
        return 0
    coordinadores = _destinatarios_coordinacion()
    enviados = 0
    for inst in contratistas:
        dias_rest = (inst.contrato_fin - fecha_ref).days
        mensaje = (
            f'Contrato OPS por vencer: {inst.nombre} finaliza el '
            f'{inst.contrato_fin:%d/%m/%Y} ({dias_rest} día(s)).'
        )
        clave = f'ops-vence:{inst.id}:{inst.contrato_fin.isoformat()}'
        for coord in coordinadores:
            if registrar_notificacion(
                'instructor', coord.id, mensaje, 'programacion', clave,
                url='/programacion/reporte-ops', enviar_correo=False,
            ) is not None:
                enviados += 1
    if enviados:
        db.session.commit()
    return len(contratistas)


def notificar_reportes_sofia_desactualizados(hoy: date | None = None, dias_maximos: int = 15) -> int:
    """Avisa al instructor titular si una ficha activa lleva más de `dias_maximos` sin reporte de juicios."""
    fecha_ref = hoy or fecha_hoy_colombia()
    fichas = Ficha.query.filter(
        (Ficha.fecha_fin >= fecha_ref) | (Ficha.fecha_fin.is_(None)),
    ).all()
    alertadas = 0
    for ficha in fichas:
        ultima = (
            ArchivoFichaVersion.query.filter_by(
                ficha_id=ficha.id,
                tipo=TIPO_REPORTE_JUICIOS,
                estado='procesado',
            )
            .order_by(ArchivoFichaVersion.creado_en.desc())
            .first()
        )
        if ultima is None or ultima.creado_en is None:
            continue
        dias_sin = (fecha_ref - fecha_hoy_colombia(ultima.creado_en)).days
        if dias_sin <= dias_maximos:
            continue
        mensaje = (
            f'El reporte de juicios de SOFIA Plus de la ficha {ficha.codigo} lleva '
            f'{dias_sin} días sin actualizarse. Sube una versión reciente para mantener alertas al día.'
        )
        clave = f'sofia-desactualizado:{ficha.id}:{fecha_ref:%Y-%m}'
        if ficha.instructor_id:
            registrar_notificacion(
                'instructor', ficha.instructor_id, mensaje, 'general', clave,
                ficha_id=ficha.id, url=f'/instructor/fichas/{ficha.id}/aprendices', enviar_correo=False,
            )
        alertadas += 1
    if alertadas:
        db.session.commit()
    return alertadas


def ejecutar_barrido_normativo_diario(flask_app: Any, hoy: date | None = None) -> dict[str, Any]:
    """Ejecuta en bloques aislados las revisiones normativas diarias sin interrumpir las demás."""
    fecha_ref = hoy or fecha_hoy_colombia()
    resumen: dict[str, Any] = {'fecha': fecha_ref.isoformat(), 'errores': []}

    def _correr(nombre: str, fn) -> None:
        try:
            resumen[nombre] = fn()
        except Exception as exc:
            db.session.rollback()
            resumen['errores'].append(f'{nombre}: {type(exc).__name__}')
            log.exception('Falló el bloque %s del barrido normativo diario.', nombre)

    def _avisar_vencidos() -> int:
        avisados = avisar_cumplimientos_vencidos(
            RemisionComite.query.filter_by(estado=ESTADO_CUMPLIMIENTO).all(),
            hoy=fecha_ref,
        )
        if avisados > 0:
            db.session.commit()
        return avisados

    def _capturar_instantanea() -> dict[str, Any]:
        from app.services.centro_historicos import capturar_instantanea_centro

        resultados: dict[str, Any] = {}
        if fecha_ref.weekday() == 0:
            resultados['semanal'] = capturar_instantanea_centro(fecha_ref, periodicidad='semanal')
        if fecha_ref.day == 1:
            resultados['mensual'] = capturar_instantanea_centro(fecha_ref, periodicidad='mensual')
        return resultados

    def _resumen_semanal() -> int:
        from app.services.reporte_ejecutivo_centro import enviar_resumen_ejecutivo_semanal

        return enviar_resumen_ejecutivo_semanal(fecha_ref) if fecha_ref.weekday() == 0 else 0

    with flask_app.app_context():
        _correr('alertas_fichas', ejecutar_revision_automatica)
        _correr('planes_vencidos', lambda: vencer_planes_pendientes())
        _correr('cumplimientos_vencidos', _avisar_vencidos)
        _correr('ops_por_vencer', lambda: notificar_contratos_ops_por_vencer(fecha_ref, dias_anticipacion=15))
        _correr('sofia_desactualizados', lambda: notificar_reportes_sofia_desactualizados(fecha_ref, dias_maximos=15))
        _correr('instantaneas_centro', _capturar_instantanea)
        _correr('resumen_semanal', _resumen_semanal)
    return resumen


def ejecutar_barrido_si_nuevo_dia(flask_app: Any, hoy: date | None = None) -> bool:
    """Dispara el barrido normativo una vez por día calendario en Colombia."""
    fecha_ref = hoy or fecha_hoy_colombia()
    if flask_app.extensions.get('_ultima_fecha_barrido_normativo') == fecha_ref:
        return False
    ejecutar_barrido_normativo_diario(flask_app, hoy=fecha_ref)
    flask_app.extensions['_ultima_fecha_barrido_normativo'] = fecha_ref
    return True
