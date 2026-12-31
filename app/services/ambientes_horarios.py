"""Motor único de ocupación de ambientes, detección de cruces, liberaciones y parrillas gráficas."""

from __future__ import annotations
from app.helpers import fecha_hoy_colombia

from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.orm import joinedload

from app import db
from app.models.ambiente import Ambiente, NovedadAmbiente, ReservaAmbiente
from app.models.asistencia import SesionAsistencia
from app.models.ficha import Ficha
from app.models.programacion import JORNADAS, AsignacionProgramacion
from app.services.ambientes_catalogo import (
    aprendices_activos_por_ficha,
    evaluar_aforo,
    listar_ambientes,
)
from app.services.festivos import es_festivo_colombia, nombre_festivo_colombia
from app.services.programacion_base import _Rango, fechas_de_asignacion, lunes_de

ZONA_BOGOTA = ZoneInfo('America/Bogota')
ORDEN_JORNADAS = tuple(JORNADAS.keys())
DIAS_CORTOS = ('Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom')


def jornada_actual_colombia(ahora_utc: datetime | None = None) -> str:
    """Determina la jornada vigente según la hora local de Colombia."""
    base = ahora_utc or datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    hora = base.astimezone(ZONA_BOGOTA).hour
    if hora < 12:
        return 'manana'
    if hora < 18:
        return 'tarde'
    return 'noche'


def asignaciones_efectivas_en_rango(desde: date, hasta: date) -> list[AsignacionProgramacion]:
    """Obtiene todas las asignaciones con sus fichas, instructores y ambientes precargados."""
    return (
        AsignacionProgramacion.query.options(
            joinedload(AsignacionProgramacion.ambiente),
            joinedload(AsignacionProgramacion.instructor),
            joinedload(AsignacionProgramacion.ficha).joinedload(Ficha.ambiente),
            joinedload(AsignacionProgramacion.ficha).joinedload(Ficha.equipo),
        )
        .filter(
            AsignacionProgramacion.fecha_inicio <= hasta,
            AsignacionProgramacion.fecha_fin >= desde,
        )
        .order_by(AsignacionProgramacion.fecha_inicio, AsignacionProgramacion.jornada, AsignacionProgramacion.id)
        .all()
    )


def reservas_activas_en_rango(desde: date, hasta: date) -> list[ReservaAmbiente]:
    """Obtiene reservas activas en un rango de fechas con sus relaciones precargadas."""
    return (
        ReservaAmbiente.query.options(
            joinedload(ReservaAmbiente.ambiente),
            joinedload(ReservaAmbiente.ficha),
            joinedload(ReservaAmbiente.solicitante),
        )
        .filter(
            ReservaAmbiente.estado == 'activa',
            ReservaAmbiente.fecha >= desde,
            ReservaAmbiente.fecha <= hasta,
        )
        .order_by(ReservaAmbiente.fecha, ReservaAmbiente.jornada, ReservaAmbiente.id)
        .all()
    )


def sesiones_con_ambiente_en_rango(desde: date, hasta: date) -> list[SesionAsistencia]:
    """Obtiene sesiones de asistencia en un rango de fechas con relaciones de ambiente y autor."""
    return (
        SesionAsistencia.query.options(
            joinedload(SesionAsistencia.ficha).joinedload(Ficha.ambiente),
            joinedload(SesionAsistencia.ambiente),
            joinedload(SesionAsistencia.ambiente_programado),
            joinedload(SesionAsistencia.registrado_por),
            joinedload(SesionAsistencia.actualizado_por),
        )
        .filter(
            SesionAsistencia.fecha >= desde,
            SesionAsistencia.fecha <= hasta,
        )
        .order_by(SesionAsistencia.fecha, SesionAsistencia.id)
        .all()
    )


def _clave_entidad_evento(evento: dict[str, Any]) -> str:
    if evento['tipo'] == 'reserva':
        return f"reserva:{evento['reserva_id']}"
    return f"ficha:{evento['ficha_id']}"


def _celda_tiene_cruce(eventos: list[dict[str, Any]]) -> bool:
    """Hay cruce si coexisten dos fichas distintas, ficha y reserva, o dos reservas."""
    entidades = {_clave_entidad_evento(ev) for ev in eventos}
    return len(entidades) > 1


def _mensaje_choque_resumen(ambiente: Ambiente | None, fechas_choque: list[date], ocupantes: list[dict[str, Any]]) -> str:
    nombre_amb = ambiente.etiqueta_completa if ambiente else 'el ambiente elegido'
    primera = fechas_choque[0].strftime('%d/%m/%Y')
    primero = ocupantes[0]
    extra = f' y {len(fechas_choque) - 1} día(s) más' if len(fechas_choque) > 1 else ''
    return (
        f'El ambiente {nombre_amb} ya está ocupado el {primera} ({primero["descripcion"]}){extra}. '
        'Si compartirán el espacio, activa «Permitir compartir ambiente» e indica el motivo.'
    )


def detectar_choques_ambiente(
    ambiente_id: int | None,
    ficha_id: int | None,
    fecha_inicio: date,
    fecha_fin: date,
    dias_semana: int,
    jornada: str,
    *,
    excluir_asig_id: int | None = None,
    excluir_reserva_id: int | None = None,
) -> dict[str, Any]:
    """Detecta cruces de otra ficha o reserva puntual sobre `(ambiente, fecha, jornada)`."""
    if not ambiente_id:
        return {
            'hay_choque': False,
            'fechas_choque': [],
            'ocupantes': [],
            'fichas_conflicto': [],
            'mensaje': '',
            'alerta_mantenimiento': '',
        }
    ambiente = db.session.get(Ambiente, int(ambiente_id))
    alerta_mant = ''
    if ambiente and ambiente.estado != 'disponible':
        alerta_mant = f'El ambiente {ambiente.etiqueta_completa} está {ambiente.estado_etiqueta.lower()}.'

    fechas_objetivo = fechas_de_asignacion(
        _Rango({'fecha_inicio': fecha_inicio, 'fecha_fin': fecha_fin, 'dias_semana': dias_semana, 'jornada': jornada}),
    )
    fechas_set = set(fechas_objetivo)
    if not fechas_set:
        return {
            'hay_choque': False,
            'fechas_choque': [],
            'ocupantes': [],
            'fichas_conflicto': [],
            'mensaje': '',
            'alerta_mantenimiento': alerta_mant,
        }

    asigs = (
        AsignacionProgramacion.query.options(
            joinedload(AsignacionProgramacion.ficha).joinedload(Ficha.equipo),
            joinedload(AsignacionProgramacion.instructor),
        )
        .join(Ficha, AsignacionProgramacion.ficha_id == Ficha.id)
        .filter(
            AsignacionProgramacion.jornada == jornada,
            AsignacionProgramacion.fecha_inicio <= fecha_fin,
            AsignacionProgramacion.fecha_fin >= fecha_inicio,
            db.or_(
                AsignacionProgramacion.ambiente_id == ambiente_id,
                db.and_(
                    AsignacionProgramacion.ambiente_id.is_(None),
                    Ficha.ambiente_id == ambiente_id,
                ),
            ),
        )
        .all()
    )
    fechas_choque: set[date] = set()
    ocupantes: list[dict[str, Any]] = []
    fichas_conflicto: dict[int, Ficha] = {}
    vistos: set[tuple[str, int, str]] = set()

    for otra in asigs:
        if excluir_asig_id and otra.id == excluir_asig_id:
            continue
        if ficha_id and otra.ficha_id == ficha_id:
            continue  # Co-docencia en la misma ficha NO cuenta como cruce.
        comunes = sorted(set(fechas_de_asignacion(otra, fecha_inicio, fecha_fin)) & fechas_set)
        if not comunes:
            continue
        fechas_choque.update(comunes)
        if otra.ficha:
            fichas_conflicto[otra.ficha.id] = otra.ficha
        clave = ('asig', otra.id, comunes[0].isoformat())
        if clave not in vistos:
            vistos.add(clave)
            ficha_cod = otra.ficha.codigo if otra.ficha else 'Ficha'
            inst_nom = otra.instructor.nombre if otra.instructor else 'Instructor'
            ocupantes.append({
                'tipo': 'ficha',
                'asignacion_id': otra.id,
                'ficha_id': otra.ficha_id,
                'ficha_codigo': ficha_cod,
                'instructor_nombre': inst_nom,
                'fecha': comunes[0].isoformat(),
                'descripcion': f'ficha {ficha_cod} · {inst_nom}',
            })

    reservas = (
        ReservaAmbiente.query.options(joinedload(ReservaAmbiente.solicitante))
        .filter(
            ReservaAmbiente.ambiente_id == ambiente_id,
            ReservaAmbiente.estado == 'activa',
            ReservaAmbiente.jornada == jornada,
            ReservaAmbiente.fecha >= fecha_inicio,
            ReservaAmbiente.fecha <= fecha_fin,
        )
        .all()
    )
    for res in reservas:
        if excluir_reserva_id and res.id == excluir_reserva_id:
            continue
        if res.fecha not in fechas_set:
            continue
        fechas_choque.add(res.fecha)
        sol_nom = res.solicitante.nombre if res.solicitante else 'Usuario'
        ocupantes.append({
            'tipo': 'reserva',
            'reserva_id': res.id,
            'titulo': res.titulo,
            'fecha': res.fecha.isoformat(),
            'descripcion': f'reserva «{res.titulo}» · {sol_nom}',
        })

    fechas_ord = sorted(fechas_choque)
    hay_choque = bool(fechas_ord)
    return {
        'hay_choque': hay_choque,
        'fechas_choque': [f.isoformat() for f in fechas_ord],
        'ocupantes': ocupantes,
        'fichas_conflicto': list(fichas_conflicto.values()),
        'mensaje': _mensaje_choque_resumen(ambiente, fechas_ord, ocupantes) if hay_choque else '',
        'alerta_mantenimiento': alerta_mant,
    }


def detectar_choque_asistencia_en_fecha(
    ambiente_id: int | None,
    ficha_id: int,
    fecha: date,
    jornada: str,
) -> dict[str, Any]:
    """Evalúa en vivo si el ambiente destino tiene cruce en el llamado a lista (nunca bloqueante)."""
    if not ambiente_id:
        return {'hay_choque': False, 'ocupantes': [], 'fichas_conflicto': [], 'mensaje': '', 'alerta_mantenimiento': ''}
    ambiente = db.session.get(Ambiente, int(ambiente_id))
    alerta_mant = ''
    if ambiente and ambiente.estado != 'disponible':
        alerta_mant = f'El ambiente {ambiente.etiqueta_completa} está {ambiente.estado_etiqueta.lower()}.'

    ocupacion = construir_ocupacion_dia(fecha)
    eventos = ocupacion['celdas'].get((int(ambiente_id), jornada), [])
    ajenos = [ev for ev in eventos if ev['tipo'] == 'reserva' or ev['ficha_id'] != ficha_id]
    if not ajenos:
        return {
            'hay_choque': False,
            'ocupantes': [],
            'fichas_conflicto': [],
            'mensaje': '',
            'alerta_mantenimiento': alerta_mant,
        }
    fichas_ids = {ev['ficha_id'] for ev in ajenos if ev['tipo'] == 'ficha' and ev.get('ficha_id')}
    fichas_conf = Ficha.query.filter(Ficha.id.in_(fichas_ids)).all() if fichas_ids else []
    desc = '; '.join(ev['etiqueta_corta'] for ev in ajenos[:3])
    nombre_amb = ambiente.etiqueta_completa if ambiente else 'el ambiente seleccionado'
    return {
        'hay_choque': True,
        'ocupantes': ajenos,
        'fichas_conflicto': fichas_conf,
        'mensaje': (
            f'Alerta de cruce: {nombre_amb} ya aparece ocupado el {fecha:%d/%m/%Y} '
            f'({JORNADAS.get(jornada, jornada).lower()}) por {desc}. '
            'Puedes guardar la asistencia; coordinación recibirá la alerta.'
        ),
        'alerta_mantenimiento': alerta_mant,
    }


def _resolver_sesion_cambio(sesiones: list[SesionAsistencia]) -> dict[tuple[int, str], SesionAsistencia]:
    mapa: dict[tuple[int, str], SesionAsistencia] = {}
    for ses in sesiones:
        jornada = ses.jornada or ''
        mapa[(ses.ficha_id, jornada)] = ses
        if not jornada:
            for clave_j in ORDEN_JORNADAS:
                mapa.setdefault((ses.ficha_id, clave_j), ses)
    return mapa


def construir_ocupacion_dia(
    fecha: date,
    *,
    asigs_rango: list[AsignacionProgramacion] | None = None,
    reservas_rango: list[ReservaAmbiente] | None = None,
    sesiones_rango: list[SesionAsistencia] | None = None,
    conteos_aprendices: dict[int, int] | None = None,
) -> dict[str, Any]:
    """Consolida ocupación real de un día, cruces, cambios de salón y ambientes liberados hoy."""
    asigs = asigs_rango if asigs_rango is not None else asignaciones_efectivas_en_rango(fecha, fecha)
    reservas = reservas_rango if reservas_rango is not None else reservas_activas_en_rango(fecha, fecha)
    sesiones = sesiones_rango if sesiones_rango is not None else sesiones_con_ambiente_en_rango(fecha, fecha)

    asigs_dia = [a for a in asigs if fecha in fechas_de_asignacion(a, fecha, fecha)]
    reservas_dia = [r for r in reservas if r.fecha == fecha]
    sesiones_dia = [s for s in sesiones if s.fecha == fecha]

    ficha_ids = sorted({a.ficha_id for a in asigs_dia} | {s.ficha_id for s in sesiones_dia})
    aprendices_map = conteos_aprendices if conteos_aprendices is not None else aprendices_activos_por_ficha(ficha_ids)
    sesiones_por_ficha = _resolver_sesion_cambio(sesiones_dia)

    celdas: dict[tuple[int, str], list[dict[str, Any]]] = {}
    liberados_set: dict[tuple[int, str], dict[str, Any]] = {}
    cambios_hoy: list[dict[str, Any]] = []
    fichas_con_sesion_reubicada: set[tuple[int, str]] = set()
    fichas_colocadas: set[tuple[int, str]] = set()

    for asig in asigs_dia:
        amb_prog = asig.ambiente_efectivo
        amb_prog_id = amb_prog.id if amb_prog else None
        ses = sesiones_por_ficha.get((asig.ficha_id, asig.jornada))
        se_cambio = bool(ses and ses.cambio_ambiente)
        if se_cambio and amb_prog_id:
            destino_txt = ses.etiqueta_ambiente or 'otro lugar'
            liberados_set[(amb_prog_id, asig.jornada)] = {
                'ambiente_id': amb_prog_id,
                'jornada': asig.jornada,
                'jornada_etiqueta': JORNADAS[asig.jornada],
                'ficha_codigo': asig.ficha.codigo if asig.ficha else '',
                'destino': destino_txt,
                'motivo': ses.motivo_cambio_ambiente or '',
            }
            fichas_con_sesion_reubicada.add((asig.ficha_id, asig.jornada))
            continue
        if not amb_prog_id:
            continue
        fichas_colocadas.add((asig.ficha_id, asig.jornada))
        aforo = evaluar_aforo(aprendices_map.get(asig.ficha_id, 0), amb_prog)
        celdas.setdefault((amb_prog_id, asig.jornada), []).append({
            'tipo': 'ficha',
            'asignacion_id': asig.id,
            'ficha_id': asig.ficha_id,
            'ficha_codigo': asig.ficha.codigo if asig.ficha else '',
            'ficha_programa': asig.ficha.nombre_programa if asig.ficha else '',
            'instructor_id': asig.instructor_id,
            'instructor_nombre': asig.instructor.nombre if asig.instructor else 'Instructor',
            'competencia': asig.etiqueta_competencia,
            'permitir_compartir_ambiente': bool(asig.permitir_compartir_ambiente),
            'motivo_compartido': asig.motivo_ambiente_compartido or '',
            'cambio_ambiente': False,
            'aforo': aforo,
            'etiqueta_corta': f'Ficha {asig.ficha.codigo if asig.ficha else ""} ({asig.instructor.nombre if asig.instructor else ""})',
        })

    for ses in sesiones_dia:
        jornada_ses = ses.jornada or jornada_actual_colombia(ses.creada_en)
        amb_real = ses.ambiente
        if ses.cambio_ambiente:
            cambios_hoy.append({
                'sesion_id': ses.id,
                'ficha_id': ses.ficha_id,
                'ficha_codigo': ses.ficha.codigo if ses.ficha else '',
                'jornada': jornada_ses,
                'jornada_etiqueta': JORNADAS.get(jornada_ses, jornada_ses),
                'programado': ses.ambiente_programado.etiqueta_completa if ses.ambiente_programado else 'Sin ambiente',
                'real': ses.etiqueta_ambiente or 'Sin especificar',
                'motivo': ses.motivo_cambio_ambiente or '',
                'registrado_por': ses.registrado_por.nombre if ses.registrado_por else '',
                'hora': ses.creada_en,
            })
        if amb_real is not None and (ses.cambio_ambiente or (ses.ficha_id, jornada_ses) not in fichas_colocadas):
            aforo = evaluar_aforo(aprendices_map.get(ses.ficha_id, 0), amb_real)
            celdas.setdefault((amb_real.id, jornada_ses), []).append({
                'tipo': 'ficha',
                'asignacion_id': None,
                'ficha_id': ses.ficha_id,
                'ficha_codigo': ses.ficha.codigo if ses.ficha else '',
                'ficha_programa': ses.ficha.nombre_programa if ses.ficha else '',
                'instructor_id': ses.registrado_por_id,
                'instructor_nombre': ses.registrado_por.nombre if ses.registrado_por else 'Instructor',
                'competencia': 'Cambio registrado en llamado a lista' if ses.cambio_ambiente else 'Llamado a lista registrado',
                'permitir_compartir_ambiente': False,
                'motivo_compartido': ses.motivo_cambio_ambiente or '',
                'cambio_ambiente': bool(ses.cambio_ambiente),
                'aforo': aforo,
                'etiqueta_corta': (
                    f"Ficha {ses.ficha.codigo if ses.ficha else ''} "
                    f"({'reubicada' if ses.cambio_ambiente else 'en sesión'})"
                ),
            })

    for res in reservas_dia:
        celdas.setdefault((res.ambiente_id, res.jornada), []).append({
            'tipo': 'reserva',
            'reserva_id': res.id,
            'ficha_id': res.ficha_id,
            'titulo': res.titulo,
            'tipo_actividad': res.tipo_etiqueta,
            'solicitante_nombre': res.solicitante.nombre if res.solicitante else 'Usuario',
            'motivo': res.motivo or '',
            'cambio_ambiente': False,
            'aforo': {'excede': False, 'mensaje': ''},
            'etiqueta_corta': f'Reserva: {res.titulo}',
        })

    liberados_finales = [
        info for clave, info in liberados_set.items()
        if not celdas.get(clave)
    ]
    cruces: list[dict[str, Any]] = []
    for (amb_id, jornada), eventos in celdas.items():
        if _celda_tiene_cruce(eventos):
            cruces.append({
                'ambiente_id': amb_id,
                'fecha': fecha.isoformat(),
                'jornada': jornada,
                'jornada_etiqueta': JORNADAS.get(jornada, jornada),
                'eventos': eventos,
            })

    return {
        'fecha': fecha,
        'celdas': celdas,
        'cruces': cruces,
        'liberados_hoy': liberados_finales,
        'cambios_hoy': cambios_hoy,
        'fichas_sin_ambiente': [a for a in asigs_dia if not a.ambiente_efectivo_id and (a.ficha_id, a.jornada) not in fichas_con_sesion_reubicada],
    }


def _novedades_abiertas_por_ambiente() -> dict[int, int]:
    filas = (
        db.session.query(NovedadAmbiente.ambiente_id, db.func.count(NovedadAmbiente.id))
        .filter(NovedadAmbiente.estado != 'resuelta')
        .group_by(NovedadAmbiente.ambiente_id)
        .all()
    )
    return {int(aid): int(total) for aid, total in filas}


def construir_vista_hoy(
    fecha: date,
    *,
    sede: str | None = None,
    tipo: str | None = None,
    jornada: str | None = None,
    capacidad_min: int | None = None,
    solo_libres: bool = False,
) -> dict[str, Any]:
    """Construye el tablero «Hoy en vivo» por ambiente y jornada con ambientes libres y liberados."""
    ambientes = listar_ambientes(sede=sede, tipo=tipo, capacidad_min=capacidad_min, incluir_inactivos=False)
    ocupacion = construir_ocupacion_dia(fecha)
    novedades_map = _novedades_abiertas_por_ambiente()
    jornadas_visibles = (jornada,) if jornada in JORNADAS else ORDEN_JORNADAS
    liberados_clave = {(item['ambiente_id'], item['jornada']): item for item in ocupacion['liberados_hoy']}

    tarjetas: list[dict[str, Any]] = []
    libres_hoy: list[dict[str, Any]] = []
    mantenimiento_afectados = 0
    alertas_aforo = 0

    for amb in ambientes:
        franjas = []
        tiene_libre = False
        tiene_cruce_amb = False
        for j in jornadas_visibles:
            eventos = ocupacion['celdas'].get((amb.id, j), [])
            en_cruce = _celda_tiene_cruce(eventos)
            if en_cruce:
                tiene_cruce_amb = True
            excede_aforo = any(ev['aforo']['excede'] for ev in eventos)
            if excede_aforo:
                alertas_aforo += 1
            liberado = liberados_clave.get((amb.id, j))
            libre = amb.esta_disponible and not eventos
            if libre:
                tiene_libre = True
                libres_hoy.append({
                    'ambiente': amb,
                    'jornada': j,
                    'jornada_etiqueta': JORNADAS[j],
                    'liberado': liberado,
                })
            franjas.append({
                'jornada': j,
                'jornada_etiqueta': JORNADAS[j],
                'eventos': eventos,
                'libre': libre,
                'liberado': liberado,
                'en_cruce': en_cruce,
                'excede_aforo': excede_aforo,
            })
        en_mant_con_uso = amb.estado != 'disponible' and any(f['eventos'] for f in franjas)
        if en_mant_con_uso:
            mantenimiento_afectados += 1
        if solo_libres and not tiene_libre:
            continue
        tarjetas.append({
            'ambiente': amb,
            'franjas': franjas,
            'tiene_cruce': tiene_cruce_amb,
            'en_mant_con_uso': en_mant_con_uso,
            'novedades_abiertas': novedades_map.get(amb.id, 0),
        })

    libres_ordenados = sorted(libres_hoy, key=lambda item: (0 if item['liberado'] else 1, item['ambiente'].nombre, ORDEN_JORNADAS.index(item['jornada'])))
    ambientes_por_id = {a.id: a for a in ambientes}
    cruces_visibles = []
    for cruce in ocupacion['cruces']:
        amb = ambientes_por_id.get(cruce['ambiente_id'])
        if amb and (not jornada or cruce['jornada'] == jornada):
            cruces_visibles.append({**cruce, 'ambiente': amb})

    return {
        'fecha': fecha,
        'es_domingo': fecha.weekday() == 6,
        'festivo_nombre': nombre_festivo_colombia(fecha),
        'jornada_actual': jornada_actual_colombia(),
        'jornadas_visibles': [(j, JORNADAS[j]) for j in jornadas_visibles],
        'tarjetas': tarjetas,
        'libres_hoy': libres_ordenados,
        'liberados_hoy': [l for l in libres_ordenados if l['liberado']],
        'cruces': cruces_visibles,
        'cambios_hoy': ocupacion['cambios_hoy'],
        'resumen': {
            'total_ambientes': len(ambientes),
            'franjas_libres': len(libres_ordenados),
            'liberados_hoy': sum(1 for l in libres_ordenados if l['liberado']),
            'cruces': len(cruces_visibles),
            'en_mantenimiento': sum(1 for a in ambientes if a.estado == 'mantenimiento'),
            'mantenimiento_afectados': mantenimiento_afectados,
            'cambios_hoy': len(ocupacion['cambios_hoy']),
            'alertas_aforo': alertas_aforo,
        },
    }


def _rango_parrilla(vista: str, fecha_ref: date) -> tuple[date, date, list[dict[str, Any]]]:
    if vista == 'mes':
        primero = fecha_ref.replace(day=1)
        sig_mes = (primero.replace(day=28) + timedelta(days=4)).replace(day=1)
        ultimo = sig_mes - timedelta(days=1)
        semanas = []
        cursor = lunes_de(primero)
        idx = 1
        while cursor <= ultimo:
            dias_sem = [
                cursor + timedelta(days=d)
                for d in range(6)
                if primero <= cursor + timedelta(days=d) <= ultimo
            ]
            if dias_sem:
                semanas.append({
                    'clave': f'S{idx}',
                    'etiqueta': f'S{idx}',
                    'rango_texto': f'{dias_sem[0]:%d/%m}–{dias_sem[-1]:%d/%m}',
                    'fechas': dias_sem,
                })
                idx += 1
            cursor += timedelta(days=7)
        return primero, ultimo, semanas

    lunes = lunes_de(fecha_ref)
    sabado = lunes + timedelta(days=5)
    columnas = [
        {
            'clave': (lunes + timedelta(days=i)).isoformat(),
            'etiqueta': f'{DIAS_CORTOS[i]} {(lunes + timedelta(days=i)).day}',
            'rango_texto': (lunes + timedelta(days=i)).strftime('%d/%m'),
            'fechas': [lunes + timedelta(days=i)],
            'festivo': es_festivo_colombia(lunes + timedelta(days=i)),
        }
        for i in range(6)
    ]
    return lunes, sabado, columnas


def construir_parrilla_ambientes(
    vista: str,
    fecha_ref: date,
    *,
    sede: str | None = None,
    tipo: str | None = None,
    jornada: str | None = None,
    capacidad_min: int | None = None,
    solo_libres: bool = False,
    solo_cruces: bool = False,
) -> dict[str, Any]:
    """Construye la matriz gráfica Ambientes × Días/Semanas y jornadas."""
    vista_norm = 'mes' if vista == 'mes' else 'semana'
    desde, hasta, columnas = _rango_parrilla(vista_norm, fecha_ref)
    ambientes = listar_ambientes(sede=sede, tipo=tipo, capacidad_min=capacidad_min, incluir_inactivos=False)
    jornadas_visibles = (jornada,) if jornada in JORNADAS else ORDEN_JORNADAS

    asigs = asignaciones_efectivas_en_rango(desde, hasta)
    reservas = reservas_activas_en_rango(desde, hasta)
    sesiones = sesiones_con_ambiente_en_rango(desde, hasta)
    ficha_ids = sorted({a.ficha_id for a in asigs} | {s.ficha_id for s in sesiones})
    conteos = aprendices_activos_por_ficha(ficha_ids)

    ocupacion_por_fecha: dict[date, dict[str, Any]] = {}
    cursor = desde
    while cursor <= hasta:
        if cursor.weekday() <= 5 and not es_festivo_colombia(cursor):
            ocupacion_por_fecha[cursor] = construir_ocupacion_dia(
                cursor,
                asigs_rango=asigs,
                reservas_rango=reservas,
                sesiones_rango=sesiones,
                conteos_aprendices=conteos,
            )
        cursor += timedelta(days=1)

    filas: list[dict[str, Any]] = []
    libres_periodo: list[dict[str, Any]] = []
    total_cruces = 0

    for amb in ambientes:
        celdas_fila = []
        amb_tiene_cruce = False
        amb_slots_libres = 0
        for col in columnas:
            sub_jornadas = []
            for j in jornadas_visibles:
                eventos_col: dict[str, dict[str, Any]] = {}
                en_cruce_col = False
                liberado_col = False
                excede_aforo_col = False
                for f_dia in col['fechas']:
                    oc = ocupacion_por_fecha.get(f_dia)
                    if not oc:
                        continue
                    evs = oc['celdas'].get((amb.id, j), [])
                    if _celda_tiene_cruce(evs):
                        en_cruce_col = True
                        amb_tiene_cruce = True
                        total_cruces += 1
                    if any(l['ambiente_id'] == amb.id and l['jornada'] == j for l in oc['liberados_hoy']):
                        liberado_col = True
                    for ev in evs:
                        if ev['aforo']['excede']:
                            excede_aforo_col = True
                        clave_ev = _clave_entidad_evento(ev)
                        if clave_ev not in eventos_col:
                            eventos_col[clave_ev] = {**ev, 'dias': 1}
                        else:
                            eventos_col[clave_ev]['dias'] += 1
                libre = amb.esta_disponible and not eventos_col and any(f in ocupacion_por_fecha for f in col['fechas'])
                if libre:
                    amb_slots_libres += 1
                sub_jornadas.append({
                    'jornada': j,
                    'jornada_etiqueta': JORNADAS[j],
                    'jornada_sigla': JORNADAS[j][0],
                    'eventos': list(eventos_col.values()),
                    'libre': libre,
                    'liberado': liberado_col,
                    'en_cruce': en_cruce_col,
                    'excede_aforo': excede_aforo_col,
                })
            celdas_fila.append({'col_clave': col['clave'], 'jornadas': sub_jornadas})

        if amb.esta_disponible and amb_slots_libres > 0:
            libres_periodo.append({'ambiente': amb, 'espacios_libres': amb_slots_libres})
        if solo_cruces and not amb_tiene_cruce:
            continue
        if solo_libres and amb_slots_libres == 0:
            continue
        filas.append({
            'ambiente': amb,
            'celdas': celdas_fila,
            'tiene_cruce': amb_tiene_cruce,
            'espacios_libres': amb_slots_libres,
        })

    return {
        'vista': vista_norm,
        'fecha_ref': fecha_ref,
        'desde': desde,
        'hasta': hasta,
        'columnas': columnas,
        'jornadas_visibles': [(j, JORNADAS[j]) for j in jornadas_visibles],
        'filas': filas,
        'libres_periodo': sorted(libres_periodo, key=lambda x: (-x['espacios_libres'], x['ambiente'].nombre)),
        'total_cruces': total_cruces,
    }


def ambiente_hoy_para_ficha(
    ficha: Ficha | None,
    fecha: date | None = None,
    jornada: str | None = None,
) -> dict[str, Any]:
    """Resuelve el ambiente efectivo de una ficha para asistencia y panel del aprendiz."""
    vacio = {
        'tiene_ambiente': False,
        'ambiente_id': None,
        'ambiente_nombre': '',
        'ubicacion': '',
        'ambiente_programado_id': None,
        'ambiente_programado_nombre': '',
        'cambio_ambiente': False,
        'motivo_cambio_ambiente': '',
        'jornada': jornada or jornada_actual_colombia(),
        'jornada_etiqueta': JORNADAS.get(jornada or jornada_actual_colombia(), ''),
        'origen': 'sin_asignar',
        'es_libre_texto': False,
        'en_mantenimiento': False,
    }
    if not ficha:
        return vacio

    fecha_ref = fecha or fecha_hoy_colombia()
    sesiones = (
        SesionAsistencia.query.options(
            joinedload(SesionAsistencia.ambiente),
            joinedload(SesionAsistencia.ambiente_programado),
        )
        .filter_by(ficha_id=ficha.id, fecha=fecha_ref)
        .order_by(SesionAsistencia.id.desc())
        .all()
    )
    asigs = (
        AsignacionProgramacion.query.options(
            joinedload(AsignacionProgramacion.ambiente),
            joinedload(AsignacionProgramacion.ficha).joinedload(Ficha.ambiente),
        )
        .filter(
            AsignacionProgramacion.ficha_id == ficha.id,
            AsignacionProgramacion.fecha_inicio <= fecha_ref,
            AsignacionProgramacion.fecha_fin >= fecha_ref,
        )
        .all()
    )
    asigs_dia = [a for a in asigs if fecha_ref in fechas_de_asignacion(a, fecha_ref, fecha_ref)]
    asig_elegida = None
    if jornada:
        asig_elegida = next((a for a in asigs_dia if a.jornada == jornada), None)
    if asig_elegida is None and asigs_dia:
        j_now = jornada_actual_colombia()
        asig_elegida = next((a for a in asigs_dia if a.jornada == j_now), asigs_dia[0])

    jornada_res = jornada or (asig_elegida.jornada if asig_elegida else jornada_actual_colombia())
    amb_prog = asig_elegida.ambiente_efectivo if asig_elegida else ficha.ambiente
    origen = 'programacion' if (asig_elegida and asig_elegida.ambiente_id) else ('habitual' if amb_prog else 'sin_asignar')

    sesion_hoy = None
    for s in sesiones:
        if s.jornada == jornada_res or not s.jornada:
            if s.ambiente_id or s.ambiente_texto:
                sesion_hoy = s
                break

    if sesion_hoy is not None:
        amb_real = sesion_hoy.ambiente
        amb_prog_ses = sesion_hoy.ambiente_programado or amb_prog
        return {
            'tiene_ambiente': True,
            'ambiente_id': amb_real.id if amb_real else None,
            'ambiente_nombre': sesion_hoy.etiqueta_ambiente,
            'ubicacion': amb_real.ubicacion_resumen if amb_real else '',
            'ambiente_programado_id': amb_prog_ses.id if amb_prog_ses else None,
            'ambiente_programado_nombre': amb_prog_ses.etiqueta_completa if amb_prog_ses else '',
            'cambio_ambiente': bool(sesion_hoy.cambio_ambiente),
            'motivo_cambio_ambiente': sesion_hoy.motivo_cambio_ambiente or '',
            'jornada': sesion_hoy.jornada or jornada_res,
            'jornada_etiqueta': JORNADAS.get(sesion_hoy.jornada or jornada_res, ''),
            'origen': 'sesion',
            'es_libre_texto': bool(not amb_real and sesion_hoy.ambiente_texto),
            'en_mantenimiento': bool(amb_real and amb_real.estado != 'disponible'),
        }

    if amb_prog is not None:
        return {
            'tiene_ambiente': True,
            'ambiente_id': amb_prog.id,
            'ambiente_nombre': amb_prog.etiqueta_completa,
            'ubicacion': amb_prog.ubicacion_resumen,
            'ambiente_programado_id': amb_prog.id,
            'ambiente_programado_nombre': amb_prog.etiqueta_completa,
            'cambio_ambiente': False,
            'motivo_cambio_ambiente': '',
            'jornada': jornada_res,
            'jornada_etiqueta': JORNADAS.get(jornada_res, ''),
            'origen': origen,
            'es_libre_texto': False,
            'en_mantenimiento': amb_prog.estado != 'disponible',
        }

    return {**vacio, 'jornada': jornada_res, 'jornada_etiqueta': JORNADAS.get(jornada_res, '')}


def contar_alertas_ambientes_hoy(fecha: date | None = None) -> int:
    """Cuenta alertas activas de hoy: cruces, mantenimiento con uso y novedades críticas."""
    if not db.session.query(Ambiente.id).first():
        return 0
    hoy = fecha or fecha_hoy_colombia()
    ocupacion = construir_ocupacion_dia(hoy, conteos_aprendices={})
    cruces = len(ocupacion['cruces'])
    ambs_mant = {
        a.id for a in Ambiente.query.filter(Ambiente.estado == 'mantenimiento').all()
    }
    mant_uso = sum(
        1 for (amb_id, _j), evs in ocupacion['celdas'].items()
        if amb_id in ambs_mant and evs
    )
    novedades_altas = NovedadAmbiente.query.filter(
        NovedadAmbiente.estado != 'resuelta',
        NovedadAmbiente.severidad == 'alta',
    ).count()
    return cruces + mant_uso + novedades_altas
