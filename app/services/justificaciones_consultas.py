"""Consultas de justificaciones de inasistencia y semáforo preventivo (Art. 28-30)."""

from __future__ import annotations

from datetime import date

from sqlalchemy.orm import joinedload

from app.helpers import utc_now
from app.models.asistencia import JustificacionInasistencia, RegistroAsistencia, SesionAsistencia
from app.services.alertas_contexto import fecha_colombia, obtener_config_comite, plazo_justificacion_efectivo
from app.services.justificaciones import cerrar_justificaciones_vencidas, dias_plazo_ficha
from app.services.justificaciones_reglas import (
    MAX_INTENTOS_JUSTIFICACION,
    calcular_ventana_justificacion,
    puede_consolidar_falta_reglamento,
    resumir_semaforo_desercion_aprendiz,
)


def contar_justificaciones_pendientes(ficha_id: int) -> int:
    """Cantidad de justificaciones en revisión para la ficha."""
    return JustificacionInasistencia.query.filter_by(
        ficha_id=ficha_id, estado='en_revision',
    ).count()


def obtener_bandeja_justificaciones(ficha_id: int, filtro_estado: str = 'en_revision', hoy: date | None = None) -> dict:
    """Datos para la bandeja de revisión de justificaciones del instructor."""
    hoy = hoy or fecha_colombia(utc_now())
    cerrar_justificaciones_vencidas(ficha_id, hoy=hoy)
    dias_plazo = dias_plazo_ficha(ficha_id)

    solicitudes = (
        JustificacionInasistencia.query.options(
            joinedload(JustificacionInasistencia.aprendiz),
            joinedload(JustificacionInasistencia.registro),
            joinedload(JustificacionInasistencia.revisor),
        )
        .filter_by(ficha_id=ficha_id)
        .order_by(JustificacionInasistencia.creada_en.desc(), JustificacionInasistencia.id.desc())
        .all()
    )

    contadores = {
        'en_revision': 0,
        'aprobada': 0,
        'rechazada': 0,
        'cerrada_vencida': 0,
        'todas': len(solicitudes),
    }
    items = []
    for sol in solicitudes:
        clave_conteo = 'rechazada' if sol.estado in ('rechazada', 'cerrada_rechazada') else sol.estado
        if clave_conteo in contadores:
            contadores[clave_conteo] += 1
        if filtro_estado == 'rechazadas':
            if sol.estado not in ('rechazada', 'cerrada_rechazada'):
                continue
        elif filtro_estado != 'todas' and sol.estado != filtro_estado:
            continue
        ventana = calcular_ventana_justificacion(sol.fecha_falta, hoy, dias_plazo)
        items.append({
            'solicitud': sol,
            'ventana': ventana,
            'aprendiz': sol.aprendiz,
            'puede_decidir': sol.estado == 'en_revision',
        })

    # Faltas en el registro cuyo plazo venció sin radicación del aprendiz.
    faltas_sin_solicitud = (
        RegistroAsistencia.query.join(SesionAsistencia)
        .options(joinedload(RegistroAsistencia.aprendiz), joinedload(RegistroAsistencia.sesion))
        .outerjoin(JustificacionInasistencia, JustificacionInasistencia.registro_id == RegistroAsistencia.id)
        .filter(
            SesionAsistencia.ficha_id == ficha_id,
            RegistroAsistencia.estado == 'FALTA',
            JustificacionInasistencia.id.is_(None),
        )
        .order_by(SesionAsistencia.fecha.desc())
        .all()
    )
    vencidas_sin_radicar = []
    for reg in faltas_sin_solicitud:
        ventana = calcular_ventana_justificacion(reg.sesion.fecha, hoy, dias_plazo)
        if not ventana['en_plazo']:
            vencidas_sin_radicar.append({'registro': reg, 'ventana': ventana, 'aprendiz': reg.aprendiz})

    contadores['sin_radicar_vencidas'] = len(vencidas_sin_radicar)

    return {
        'items': items,
        'contadores': contadores,
        'vencidas_sin_radicar': vencidas_sin_radicar,
        'dias_plazo': dias_plazo,
        'filtro_actual': filtro_estado,
    }


def obtener_contexto_justificaciones_aprendiz(ficha_id: int, aprendiz_id: int, hoy: date | None = None) -> dict:
    """Arma las inasistencias activas, el historial y el semáforo Art. 30 para el aprendiz."""
    hoy = hoy or fecha_colombia(utc_now())
    cerrar_justificaciones_vencidas(ficha_id, hoy=hoy)
    config_comite = obtener_config_comite(ficha_id, crear=False)
    dias_plazo = plazo_justificacion_efectivo(config_comite) if config_comite else 5

    registros = (
        RegistroAsistencia.query.join(SesionAsistencia)
        .options(joinedload(RegistroAsistencia.sesion), joinedload(RegistroAsistencia.justificacion))
        .filter(
            SesionAsistencia.ficha_id == ficha_id,
            RegistroAsistencia.aprendiz_id == aprendiz_id,
        )
        .order_by(SesionAsistencia.fecha.asc(), RegistroAsistencia.id.asc())
        .all()
    )

    por_justificar = []
    historial_faltas = []
    en_ventana = 0
    en_revision_oportuna = 0
    consecutivas = max_consecutivas = acumuladas = 0

    for reg in registros:
        fecha_sesion = reg.sesion.fecha
        just = reg.justificacion
        ventana = calcular_ventana_justificacion(fecha_sesion, hoy, dias_plazo)

        if reg.estado == 'FALTA':
            consolida = puede_consolidar_falta_reglamento(
                fecha_sesion,
                hoy,
                dias_plazo,
                estado_justificacion=just.estado if just else None,
                es_extemporanea=just.es_extemporanea if just else False,
            )
            if consolida:
                acumuladas += 1
                consecutivas += 1
                max_consecutivas = max(max_consecutivas, consecutivas)
            else:
                consecutivas = 0

            if just and just.estado == 'en_revision' and not just.es_extemporanea:
                en_revision_oportuna += 1
            elif (not just or just.estado == 'rechazada') and ventana['en_plazo']:
                en_ventana += 1

            puede_subsanar = bool(
                just and just.estado == 'rechazada' and ventana['en_plazo'] and just.intento < MAX_INTENTOS_JUSTIFICACION
            )
            puede_radicar = (just is None) or puede_subsanar
            item = {
                'registro': reg,
                'fecha': fecha_sesion,
                'ventana': ventana,
                'justificacion': just,
                'puede_radicar': puede_radicar,
                'es_subsanacion': puede_subsanar,
                'requiere_extemporanea': just is None and not ventana['en_plazo'],
            }
            if puede_radicar:
                por_justificar.append(item)
            else:
                historial_faltas.append(item)
        else:
            consecutivas = 0
            if just or reg.estado in ('FALTA_JUSTIFICADA', 'EXCUSA_MEDICA'):
                historial_faltas.append({
                    'registro': reg,
                    'fecha': fecha_sesion,
                    'ventana': ventana,
                    'justificacion': just,
                    'puede_radicar': False,
                    'es_subsanacion': False,
                    'requiere_extemporanea': False,
                })

    avisos_anticipados = (
        JustificacionInasistencia.query
        .filter(
            JustificacionInasistencia.ficha_id == ficha_id,
            JustificacionInasistencia.aprendiz_id == aprendiz_id,
            JustificacionInasistencia.registro_id.is_(None),
        )
        .order_by(JustificacionInasistencia.fecha_falta.desc(), JustificacionInasistencia.id.desc())
        .all()
    )

    por_justificar.sort(key=lambda x: x['fecha'], reverse=True)
    historial_faltas.sort(key=lambda x: x['fecha'], reverse=True)

    umbral_consec = config_comite.umbral_fallas_consecutivas if config_comite else 3
    umbral_acum = config_comite.umbral_fallas_acumuladas if config_comite else 5
    semaforo_desercion = resumir_semaforo_desercion_aprendiz(
        max_consecutivas,
        acumuladas,
        en_ventana,
        en_revision_oportuna,
        umbral_consec=umbral_consec,
        umbral_acum=umbral_acum,
    )

    return {
        'justificaciones_por_radicar': por_justificar,
        'justificaciones_historial': historial_faltas,
        'avisos_anticipados': avisos_anticipados,
        'semaforo_desercion': semaforo_desercion,
        'dias_plazo_justificacion': dias_plazo,
    }
