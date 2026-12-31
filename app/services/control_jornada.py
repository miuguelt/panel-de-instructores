"""Tablero Control de jornada: hora exacta del llamado a lista, ambiente real e historial."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy.orm import joinedload

from app import db
from app.models.asistencia import RegistroAsistencia, SesionAsistencia
from app.models.ficha import Ficha
from app.models.instructor import Instructor
from app.models.programacion import JORNADAS, AsignacionProgramacion
from app.services.ambientes_horarios import ORDEN_JORNADAS, construir_ocupacion_dia
from app.services.ambientes_notificaciones import notificar_recordatorio_llamado_lista
from app.services.festivos import nombre_festivo_colombia
from app.services.permisos import ids_equipos_liderados
from app.services.programacion_base import fechas_de_asignacion


def fichas_alcance_control_jornada(usuario, equipo_id: int | None = None) -> list[Ficha]:
    """Coordinación y admin ven todas las fichas; un líder ve únicamente las de su equipo."""
    consulta = Ficha.query.options(
        joinedload(Ficha.equipo),
        joinedload(Ficha.ambiente),
        joinedload(Ficha.instructor),
    )
    if getattr(usuario, 'es_coordinacion', False):
        if equipo_id:
            consulta = consulta.filter(Ficha.equipo_id == equipo_id)
    else:
        equipos = ids_equipos_liderados(usuario)
        if not equipos:
            return []
        consulta = consulta.filter(Ficha.equipo_id.in_(equipos))
        if equipo_id and equipo_id in equipos:
            consulta = consulta.filter(Ficha.equipo_id == equipo_id)
    return consulta.order_by(Ficha.codigo).all()


def _conteos_por_sesion(sesion_ids: list[int]) -> dict[int, dict[str, int]]:
    if not sesion_ids:
        return {}
    filas = (
        db.session.query(RegistroAsistencia.sesion_id, RegistroAsistencia.estado, db.func.count(RegistroAsistencia.id))
        .filter(RegistroAsistencia.sesion_id.in_(sesion_ids))
        .group_by(RegistroAsistencia.sesion_id, RegistroAsistencia.estado)
        .all()
    )
    resultado: dict[int, dict[str, int]] = {}
    for sid, estado, total in filas:
        bucket = resultado.setdefault(
            int(sid),
            {'total': 0, 'asiste': 0, 'falta': 0, 'justificada': 0, 'tardanza': 0},
        )
        n = int(total)
        bucket['total'] += n
        if estado == 'ASISTE':
            bucket['asiste'] += n
        elif estado == 'FALTA':
            bucket['falta'] += n
        elif estado in ('FALTA_JUSTIFICADA', 'EXCUSA_MEDICA'):
            bucket['justificada'] += n
        elif estado == 'TARDANZA':
            bucket['tardanza'] += n
    return resultado


def _clave_orden_fila(fila: dict[str, Any]) -> tuple[int, int, str]:
    estado_ord = 0 if fila['estado'] == 'pendiente' else 1
    j_ord = ORDEN_JORNADAS.index(fila['jornada']) if fila['jornada'] in ORDEN_JORNADAS else 9
    return (estado_ord, j_ord, fila['ficha'].codigo)


def construir_control_jornada(
    usuario,
    fecha: date,
    *,
    equipo_id: int | None = None,
    jornada: str | None = None,
    estado: str | None = None,
) -> dict[str, Any]:
    """Consolida fichas programadas y sesiones de asistencia del día con hora exacta de llamado."""
    fichas = fichas_alcance_control_jornada(usuario, equipo_id=equipo_id)
    ficha_ids = [f.id for f in fichas]
    fichas_map = {f.id: f for f in fichas}
    if not ficha_ids:
        return {
            'fecha': fecha,
            'es_domingo': fecha.weekday() == 6,
            'festivo_nombre': nombre_festivo_colombia(fecha),
            'filas': [],
            'resumen': {
                'total': 0,
                'llamadas': 0,
                'pendientes': 0,
                'porcentaje_llamadas': None,
                'cambios_ambiente': 0,
                'cruces': 0,
            },
        }

    asigs = (
        AsignacionProgramacion.query.options(
            joinedload(AsignacionProgramacion.instructor),
            joinedload(AsignacionProgramacion.ambiente),
            joinedload(AsignacionProgramacion.ficha).joinedload(Ficha.ambiente),
        )
        .filter(
            AsignacionProgramacion.ficha_id.in_(ficha_ids),
            AsignacionProgramacion.fecha_inicio <= fecha,
            AsignacionProgramacion.fecha_fin >= fecha,
        )
        .all()
    )
    asigs_dia = [a for a in asigs if fecha in fechas_de_asignacion(a, fecha, fecha)]
    if jornada in JORNADAS:
        asigs_dia = [a for a in asigs_dia if a.jornada == jornada]

    sesiones = (
        SesionAsistencia.query.options(
            joinedload(SesionAsistencia.ambiente),
            joinedload(SesionAsistencia.ambiente_programado),
            joinedload(SesionAsistencia.registrado_por),
            joinedload(SesionAsistencia.actualizado_por),
        )
        .filter(
            SesionAsistencia.ficha_id.in_(ficha_ids),
            SesionAsistencia.fecha == fecha,
        )
        .order_by(SesionAsistencia.creada_en.asc(), SesionAsistencia.id.asc())
        .all()
    )
    conteos_ses = _conteos_por_sesion([s.id for s in sesiones])
    ocupacion = construir_ocupacion_dia(fecha)
    celdas_cruce = {(c['ambiente_id'], c['jornada']) for c in ocupacion['cruces']}

    grupos_prog: dict[tuple[int, str], list[AsignacionProgramacion]] = {}
    for asig in asigs_dia:
        grupos_prog.setdefault((asig.ficha_id, asig.jornada), []).append(asig)

    sesiones_usadas: set[int] = set()
    filas_todas: list[dict[str, Any]] = []

    for (fid, j), lista_asig in grupos_prog.items():
        ficha = fichas_map[fid]
        ses = next((s for s in sesiones if s.ficha_id == fid and (s.jornada == j or not s.jornada)), None)
        if ses:
            sesiones_usadas.add(ses.id)
        amb_prog = lista_asig[0].ambiente_efectivo
        amb_real_id = ses.ambiente_id if (ses and ses.ambiente_id) else (amb_prog.id if amb_prog else None)
        en_cruce = bool(amb_real_id and (amb_real_id, j) in celdas_cruce)
        instructores = []
        vistos_i: set[int] = set()
        for a in lista_asig:
            if a.instructor and a.instructor.id not in vistos_i:
                vistos_i.add(a.instructor.id)
                instructores.append(a.instructor)
        conteo = conteos_ses.get(ses.id, {'total': 0, 'asiste': 0, 'falta': 0, 'justificada': 0, 'tardanza': 0}) if ses else None
        llamada = bool(ses and conteo and conteo['total'] > 0)
        filas_todas.append({
            'ficha': ficha,
            'jornada': j,
            'jornada_etiqueta': JORNADAS[j],
            'instructores': instructores,
            'competencia': lista_asig[0].etiqueta_competencia,
            'ambiente_programado': amb_prog.etiqueta_completa if amb_prog else 'Sin asignar',
            'ambiente_real': ses.etiqueta_ambiente if (ses and ses.etiqueta_ambiente) else (amb_prog.etiqueta_completa if amb_prog else 'Sin asignar'),
            'cambio_ambiente': bool(ses and ses.cambio_ambiente),
            'motivo_cambio': ses.motivo_cambio_ambiente if ses else '',
            'cruce_ambiente': en_cruce,
            'estado': 'llamada' if llamada else 'pendiente',
            'estado_etiqueta': 'Llamada' if llamada else 'Pendiente',
            'hora_primer_llamado': ses.creada_en if llamada else None,
            'registrado_por': ses.registrado_por.nombre if (llamada and ses.registrado_por) else '',
            'hora_ultima_edicion': ses.actualizada_en if (llamada and ses.actualizada_en) else None,
            'actualizado_por': ses.actualizado_por.nombre if (llamada and ses.actualizado_por) else '',
            'conteo': conteo,
            'programada': True,
            'sesion_id': ses.id if ses else None,
        })

    for ses in sesiones:
        if ses.id in sesiones_usadas:
            continue
        j_ses = ses.jornada or ''
        if jornada in JORNADAS and j_ses and j_ses != jornada:
            continue
        conteo = conteos_ses.get(ses.id, {'total': 0, 'asiste': 0, 'falta': 0, 'justificada': 0, 'tardanza': 0})
        if conteo['total'] == 0:
            continue
        ficha = fichas_map[ses.ficha_id]
        amb_prog = ses.ambiente_programado or ficha.ambiente
        en_cruce = bool(ses.ambiente_id and j_ses and (ses.ambiente_id, j_ses) in celdas_cruce)
        filas_todas.append({
            'ficha': ficha,
            'jornada': j_ses,
            'jornada_etiqueta': JORNADAS.get(j_ses, 'No especificada'),
            'instructores': [ses.registrado_por] if ses.registrado_por else [],
            'competencia': 'Sesión sin bloque programado',
            'ambiente_programado': amb_prog.etiqueta_completa if amb_prog else 'Sin asignar',
            'ambiente_real': ses.etiqueta_ambiente or (amb_prog.etiqueta_completa if amb_prog else 'Sin asignar'),
            'cambio_ambiente': bool(ses.cambio_ambiente),
            'motivo_cambio': ses.motivo_cambio_ambiente or '',
            'cruce_ambiente': en_cruce,
            'estado': 'llamada',
            'estado_etiqueta': 'Llamada',
            'hora_primer_llamado': ses.creada_en,
            'registrado_por': ses.registrado_por.nombre if ses.registrado_por else '',
            'hora_ultima_edicion': ses.actualizada_en,
            'actualizado_por': ses.actualizado_por.nombre if ses.actualizado_por else '',
            'conteo': conteo,
            'programada': False,
            'sesion_id': ses.id,
        })

    filas_todas.sort(key=_clave_orden_fila)
    total = len(filas_todas)
    llamadas = sum(1 for f in filas_todas if f['estado'] == 'llamada')
    pendientes = total - llamadas
    pct = round((llamadas / total) * 100, 1) if total > 0 else None
    cambios = sum(1 for f in filas_todas if f['cambio_ambiente'])
    cruces = sum(1 for f in filas_todas if f['cruce_ambiente'])

    filas_filtradas = filas_todas
    if estado in ('llamada', 'pendiente'):
        filas_filtradas = [f for f in filas_todas if f['estado'] == estado]

    return {
        'fecha': fecha,
        'es_domingo': fecha.weekday() == 6,
        'festivo_nombre': nombre_festivo_colombia(fecha),
        'filas': filas_filtradas,
        'resumen': {
            'total': total,
            'llamadas': llamadas,
            'pendientes': pendientes,
            'porcentaje_llamadas': pct,
            'cambios_ambiente': cambios,
            'cruces': cruces,
        },
    }


def construir_historial_jornada(
    usuario,
    fecha_desde: date,
    fecha_hasta: date,
    *,
    ficha_id: int | None = None,
    instructor_id: int | None = None,
    equipo_id: int | None = None,
    limite: int = 200,
) -> list[dict[str, Any]]:
    """Lista sesiones históricas de llamado a lista con hora exacta, autor y cambio de ambiente."""
    fichas = fichas_alcance_control_jornada(usuario, equipo_id=equipo_id)
    ficha_ids = [f.id for f in fichas]
    if ficha_id:
        ficha_ids = [fid for fid in ficha_ids if fid == ficha_id]
    if not ficha_ids:
        return []

    consulta = (
        SesionAsistencia.query.options(
            joinedload(SesionAsistencia.ficha).joinedload(Ficha.ambiente),
            joinedload(SesionAsistencia.ambiente),
            joinedload(SesionAsistencia.ambiente_programado),
            joinedload(SesionAsistencia.registrado_por),
            joinedload(SesionAsistencia.actualizado_por),
        )
        .filter(
            SesionAsistencia.ficha_id.in_(ficha_ids),
            SesionAsistencia.fecha >= fecha_desde,
            SesionAsistencia.fecha <= fecha_hasta,
        )
    )
    if instructor_id:
        consulta = consulta.filter(SesionAsistencia.registrado_por_id == instructor_id)
    sesiones = consulta.order_by(SesionAsistencia.fecha.desc(), SesionAsistencia.creada_en.desc()).limit(limite).all()
    conteos = _conteos_por_sesion([s.id for s in sesiones])
    resultado = []
    for ses in sesiones:
        conteo = conteos.get(ses.id)
        if not conteo or conteo['total'] == 0:
            continue
        amb_prog = ses.ambiente_programado or (ses.ficha.ambiente if ses.ficha else None)
        resultado.append({
            'sesion_id': ses.id,
            'fecha': ses.fecha,
            'ficha': ses.ficha,
            'jornada': ses.jornada or '',
            'jornada_etiqueta': JORNADAS.get(ses.jornada or '', 'No especificada'),
            'ambiente_programado': amb_prog.etiqueta_completa if amb_prog else 'Sin asignar',
            'ambiente_real': ses.etiqueta_ambiente or (amb_prog.etiqueta_completa if amb_prog else 'Sin asignar'),
            'cambio_ambiente': bool(ses.cambio_ambiente),
            'motivo_cambio': ses.motivo_cambio_ambiente or '',
            'hora_primer_llamado': ses.creada_en,
            'registrado_por': ses.registrado_por.nombre if ses.registrado_por else '',
            'hora_ultima_edicion': ses.actualizada_en,
            'actualizado_por': ses.actualizado_por.nombre if ses.actualizado_por else '',
            'conteo': conteo,
        })
    return resultado


def enviar_recordatorio_llamado_lista(
    actor: Instructor,
    ficha_id: int,
    fecha: date,
    jornada: str,
) -> int:
    """Envía recordatorio manual al instructor programado (o responsable) de una ficha pendiente."""
    fichas = {f.id: f for f in fichas_alcance_control_jornada(actor)}
    ficha = fichas.get(ficha_id)
    if not ficha:
        raise PermissionError('No tienes permiso para enviar recordatorios sobre esta ficha.')

    asigs = (
        AsignacionProgramacion.query.options(joinedload(AsignacionProgramacion.instructor))
        .filter(
            AsignacionProgramacion.ficha_id == ficha_id,
            AsignacionProgramacion.fecha_inicio <= fecha,
            AsignacionProgramacion.fecha_fin >= fecha,
            AsignacionProgramacion.jornada == jornada,
        )
        .all()
    )
    destinos = [a.instructor for a in asigs if a.instructor and fecha in fechas_de_asignacion(a, fecha, fecha)]
    if not destinos and ficha.instructor:
        destinos = [ficha.instructor]
    return notificar_recordatorio_llamado_lista(
        actor,
        ficha,
        fecha,
        JORNADAS.get(jornada, jornada),
        destinos,
    )
