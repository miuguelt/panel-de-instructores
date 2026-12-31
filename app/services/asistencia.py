"""Persistence and reporting helpers for attendance data."""

import calendar
import time
from datetime import date

from sqlalchemy.exc import IntegrityError, OperationalError

from app import db
from app.helpers import fecha_hoy_colombia
from app.models.asistencia import RegistroAsistencia, SesionAsistencia


# La prioridad evita que una celda quede con un estado menos severo cuando
# existen registros históricos duplicados para la misma fecha. En condiciones
# normales la restricción única de sesión/fecha impide duplicados, pero la capa
# de presentación debe seguir siendo coherente con el detalle si hay datos
# antiguos que todavía no fueron saneados.
PRIORIDAD_ESTADO_ASISTENCIA = {
    'ASISTE': 1,
    'TARDANZA': 2,
    'FALTA_JUSTIFICADA': 3,
    'EXCUSA_MEDICA': 3,
    'FALTA': 4,
}

CLASE_ESTADO_ASISTENCIA = {
    'ASISTE': 'asiste',
    'TARDANZA': 'tardanza',
    'FALTA_JUSTIFICADA': 'falta-j',
    'EXCUSA_MEDICA': 'falta-j',
    'FALTA': 'falta-nj',
}

ETIQUETA_ESTADO_ASISTENCIA = {
    'ASISTE': 'Asistió',
    'TARDANZA': 'Tardanza',
    'FALTA_JUSTIFICADA': 'Falta justificada',
    'EXCUSA_MEDICA': 'Excusa médica',
    'FALTA': 'Falta injustificada',
}


def mapa_asistencia_por_fecha(registros):
    """Devuelve un único estado visual por fecha para un aprendiz.

    El resultado es directamente serializable a JSON y lo consumen tanto el
    calendario del instructor como el del aprendiz. Cuando hay más de un
    registro para una fecha, conserva el estado de mayor prioridad y, en empate,
    el registro más reciente.
    """
    resultado = {}
    for registro in registros:
        if not registro.sesion or not registro.sesion.fecha:
            continue
        estado = (registro.estado or '').upper()
        prioridad = PRIORIDAD_ESTADO_ASISTENCIA.get(estado, 0)
        fecha_iso = registro.sesion.fecha.isoformat()
        actual = resultado.get(fecha_iso)
        clave_nueva = (prioridad, registro.id or 0)
        clave_actual = (
            actual.get('_prioridad', 0),
            actual.get('_registro_id', 0),
        ) if actual else (-1, -1)
        if actual and clave_nueva <= clave_actual:
            continue
        resultado[fecha_iso] = {
            'estado': estado,
            'clase': CLASE_ESTADO_ASISTENCIA.get(estado, 'sin-registro'),
            'etiqueta': ETIQUETA_ESTADO_ASISTENCIA.get(estado, estado or 'Sin registro'),
            'causal_justificacion': registro.causal_justificacion or '',
            'nota': registro.nota or '',
            '_prioridad': prioridad,
            '_registro_id': registro.id or 0,
        }

    for evento in resultado.values():
        evento.pop('_prioridad', None)
        evento.pop('_registro_id', None)
    return resultado


CLASES_CALENDARIO_VALIDAS = frozenset(CLASE_ESTADO_ASISTENCIA.values())

MESES_CALENDARIO = [
    '', 'Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio',
    'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre',
]


def mes_inicial_calendario(asistencia_map, hoy=None):
    """Pick the month the calendar should open on for one learner.

    Prefers the current month when it already has records; otherwise falls back
    to the most recent month with data so the modal never opens on a blank grid.
    """
    hoy = hoy or fecha_hoy_colombia()
    prefijo = f'{hoy.year:04d}-{hoy.month:02d}'
    if any(fecha.startswith(prefijo) for fecha in asistencia_map):
        return hoy.year, hoy.month

    fechas = sorted(asistencia_map)
    if fechas:
        try:
            ultima = date.fromisoformat(fechas[-1])
            return ultima.year, ultima.month
        except ValueError:
            pass
    return hoy.year, hoy.month


def construir_calendario_mes(asistencia_map, anio, mes):
    """Build one month grid already resolved to visual classes.

    Rendering server side keeps every cell bound to the learner that produced
    the map, so a stale client-side state can no longer paint another learner's
    colours, and the modal shows the right colours on first paint.
    """
    dias_mes = calendar.monthrange(anio, mes)[1]
    offset = date(anio, mes, 1).weekday()  # 0 = lunes

    celdas = [{'vacio': True} for _ in range(offset)]
    for dia in range(1, dias_mes + 1):
        iso = date(anio, mes, dia).isoformat()
        evento = asistencia_map.get(iso) or {}
        clase = (evento.get('clase') or '').strip().lower()
        if clase not in CLASES_CALENDARIO_VALIDAS:
            clase = ''

        if evento:
            etiqueta = evento.get('etiqueta') or evento.get('estado') or 'Sin registro'
            causal = evento.get('causal_justificacion') or evento.get('causal') or ''
            fecha_fmt = f'{dia:02d}/{iso[5:7]}/{iso[:4]}'
            titulo = f"{etiqueta}{': ' + causal if causal else ''} ({fecha_fmt})"
        else:
            titulo = f'Sin marcación registrada ({iso})'

        celdas.append({
            'vacio': False,
            'dia': dia,
            'iso': iso,
            'clase': clase,
            'titulo': titulo,
        })

    return {
        'anio': anio,
        'mes': mes,
        'titulo': f'{MESES_CALENDARIO[mes]} {anio}',
        'celdas': celdas,
    }


def sesiones_registradas_query(ficha_id, corte_id=None):
    """Return attendance sessions that contain at least one saved record."""
    consulta = (
        SesionAsistencia.query
        .join(
            RegistroAsistencia,
            RegistroAsistencia.sesion_id == SesionAsistencia.id,
        )
        .filter(SesionAsistencia.ficha_id == ficha_id)
    )
    if corte_id is not None:
        consulta = consulta.filter(SesionAsistencia.corte_id == corte_id)
    return consulta.distinct()




ESTADOS_FALTA = ('FALTA', 'FALTA_JUSTIFICADA', 'EXCUSA_MEDICA')


def conteo_asistencia_aprendiz(ficha_id, aprendiz_id):
    """Sesiones de la ficha y faltas del aprendiz, separadas por justificación."""
    total_sesiones = sesiones_registradas_query(ficha_id).count()
    faltas = (
        db.session.query(RegistroAsistencia.estado, db.func.count(RegistroAsistencia.id))
        .join(SesionAsistencia, RegistroAsistencia.sesion_id == SesionAsistencia.id)
        .filter(SesionAsistencia.ficha_id == ficha_id, RegistroAsistencia.aprendiz_id == aprendiz_id,
                RegistroAsistencia.estado.in_(ESTADOS_FALTA))
        .group_by(RegistroAsistencia.estado).all()
    )
    por_estado = dict(faltas)
    total_faltas = sum(por_estado.values())
    sin_justificar = por_estado.get('FALTA', 0)
    return {'total_sesiones': total_sesiones, 'total_faltas': total_faltas,
            'faltas_no_justificadas': sin_justificar, 'faltas_justificadas': total_faltas - sin_justificar}


def nivel_por_faltas(faltas_no_justificadas, config):
    """verde, amarillo o rojo según los umbrales de alertas de la ficha."""
    if config and faltas_no_justificadas >= config.umbral_rojo:
        return 'rojo'
    if config and faltas_no_justificadas >= config.umbral_amarillo:
        return 'amarillo'
    return 'verde'


def resumen_asistencia_aprendiz(total_sesiones, faltas_no_justificadas):
    """Asistencia de un aprendiz: solo las faltas sin justificar restan.

    El porcentaje y las sesiones cumplidas usan la misma fórmula para que la
    cifra y el texto «X de Y sesiones» nunca se contradigan. Sin sesiones no
    hay porcentaje (None), en lugar de un 100 % que no se ha medido.
    """
    cumplidas = max(total_sesiones - faltas_no_justificadas, 0)
    pct = round(cumplidas / total_sesiones * 100, 1) if total_sesiones else None
    return {'pct': pct, 'sesiones_cumplidas': cumplidas, 'total_sesiones': total_sesiones}


def serie_asistencia(ficha_id, limite=10, corte_id=None):
    """Porcentaje de asistencia de las últimas sesiones, de la más antigua a la más reciente.

    Mismo criterio que el resto de la app: solo la falta sin justificar resta;
    tardanzas, faltas justificadas y excusas médicas no bajan el porcentaje.
    Las sesiones sin registros se omiten porque no tienen dato.
    """
    presentes = db.func.sum(db.case((RegistroAsistencia.estado == 'FALTA', 0), else_=1))
    consulta = (
        db.session.query(SesionAsistencia.fecha, db.func.count(RegistroAsistencia.id), presentes)
        .join(RegistroAsistencia, RegistroAsistencia.sesion_id == SesionAsistencia.id)
        .filter(SesionAsistencia.ficha_id == ficha_id)
    )
    if corte_id is not None:
        consulta = consulta.filter(SesionAsistencia.corte_id == corte_id)
    filas = (
        consulta.group_by(SesionAsistencia.id, SesionAsistencia.fecha)
        .order_by(SesionAsistencia.fecha.desc(), SesionAsistencia.id.desc())
        .limit(limite)
        .all()
    )
    return [
        {'fecha': fecha, 'registros': total, 'presentes': int(ok or 0),
         'pct': round(int(ok or 0) / total * 100, 1)}
        for fecha, total, ok in reversed(filas)
    ]


def contar_sesiones_registradas(ficha_id, corte_id=None):
    """Count real attendance sessions, excluding calendar placeholders."""
    return sesiones_registradas_query(ficha_id, corte_id=corte_id).count()


def guardar_asistencia(
    ficha_id, fecha, registros, corte_id=None, max_intentos=2, metadatos_sesion=None,
    ajustar_aseo=True,
):
    """Upsert one complete attendance call and commit it independently.

    ``registros`` maps learner ids to ``(estado, causal_justificacion)``.
    The short retry protects double submissions and transient PostgreSQL
    disconnects without allowing auxiliary modules to roll back attendance.
    """
    from app.helpers import utc_now

    meta = metadatos_sesion or {}
    jornada_meta = meta.get('jornada') if 'jornada' in meta else None
    for intento in range(max_intentos):
        try:
            consulta = SesionAsistencia.query.filter_by(ficha_id=ficha_id, fecha=fecha)
            if corte_id is None:
                consulta = consulta.filter(SesionAsistencia.corte_id.is_(None))
            else:
                consulta = consulta.filter(SesionAsistencia.corte_id == corte_id)
            if jornada_meta:
                sesion = consulta.filter(SesionAsistencia.jornada == jornada_meta).with_for_update().first()
                if sesion is None:
                    placeholder = (
                        consulta.filter(SesionAsistencia.jornada.is_(None))
                        .with_for_update()
                        .first()
                    )
                    if placeholder is not None:
                        hay_con_jornada = (
                            consulta.filter(SesionAsistencia.jornada.isnot(None)).first() is not None
                        )
                        if not hay_con_jornada or not placeholder.registros.first():
                            sesion = placeholder
            else:
                sesion = consulta.with_for_update().first()
            es_nueva = sesion is None
            if es_nueva:
                sesion = SesionAsistencia(
                    ficha_id=ficha_id,
                    fecha=fecha,
                    corte_id=corte_id,
                    jornada=jornada_meta,
                    creada_en=utc_now(),
                    registrado_por_id=meta.get('usuario_id'),
                )
                db.session.add(sesion)
                db.session.flush()
            else:
                if sesion.registrado_por_id is None and meta.get('usuario_id') is not None:
                    sesion.registrado_por_id = meta.get('usuario_id')
                sesion.actualizada_en = utc_now()
                if meta.get('usuario_id') is not None:
                    sesion.actualizado_por_id = meta.get('usuario_id')

            if meta:
                if 'jornada' in meta:
                    sesion.jornada = meta.get('jornada')
                if 'ambiente_id' in meta:
                    sesion.ambiente_id = meta.get('ambiente_id')
                if 'ambiente_texto' in meta:
                    sesion.ambiente_texto = meta.get('ambiente_texto')
                if 'ambiente_programado_id' in meta:
                    sesion.ambiente_programado_id = meta.get('ambiente_programado_id')
                if 'cambio_ambiente' in meta:
                    sesion.cambio_ambiente = bool(meta.get('cambio_ambiente'))
                if 'motivo_cambio_ambiente' in meta:
                    sesion.motivo_cambio_ambiente = meta.get('motivo_cambio_ambiente')

            existentes = {
                registro.aprendiz_id: registro
                for registro in RegistroAsistencia.query.filter_by(
                    sesion_id=sesion.id
                ).all()
            }

            for aprendiz_id, (estado, causal) in registros.items():
                registro = existentes.get(aprendiz_id)
                if registro is None:
                    db.session.add(
                        RegistroAsistencia(
                            sesion_id=sesion.id,
                            aprendiz_id=aprendiz_id,
                            estado=estado,
                            causal_justificacion=causal,
                        )
                    )
                else:
                    registro.estado = estado
                    registro.causal_justificacion = causal

            db.session.commit()
            try:
                from app.services.justificaciones import vincular_avisos_anticipados_en_sesion
                vincular_avisos_anticipados_en_sesion(ficha_id, sesion)
            except Exception as exc:
                db.session.rollback()
                import logging
                logging.getLogger(__name__).warning(
                    'No fue posible vincular avisos anticipados tras guardar asistencia: %s', exc
                )
            if ajustar_aseo:
                try:
                    from app.services.aseo import ajustar_turno_por_asistencia
                    ajustar_turno_por_asistencia(ficha_id, fecha)
                    db.session.commit()
                except Exception as exc:
                    db.session.rollback()
                    import logging
                    logging.getLogger(__name__).warning(
                        'No fue posible ajustar turno de aseo tras guardar asistencia: %s', exc
                    )
            return sesion
        except (IntegrityError, OperationalError):
            db.session.rollback()
            if intento + 1 >= max_intentos:
                raise
            db.session.remove()
            time.sleep(0.15 * (2 ** intento))
        except Exception:
            db.session.rollback()
            raise

    raise RuntimeError('No fue posible guardar la asistencia.')
