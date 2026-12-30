"""Perspectivas mensuales de programación: general, equipos, programas y jornadas."""

from __future__ import annotations

from collections import OrderedDict
from datetime import date, timedelta
from typing import Any, Iterable

from sqlalchemy.orm import joinedload

from app.models.ficha import Ficha
from app.models.instructor import Instructor
from app.models.programacion import JORNADAS, AsignacionProgramacion
from app.services.programacion_instructores import (
    NIVEL_PARCIAL, NIVEL_SIN_PROGRAMACION, agrupar_por_equipo, alertas,
    dias_del_rango, fechas_de_asignacion, nivel_ocupacion, porcentaje, resumen,
)

PERSPECTIVAS = ('general', 'equipos', 'programas', 'jornadas')
ORDEN_JORNADAS = tuple(JORNADAS.keys())
MESES_CORTOS = ('ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic')


def _etiqueta_competencia(asignacion: Any) -> str:
    """Devuelve la etiqueta legible de la competencia sin fallar cuando es vacía."""
    return (
        getattr(asignacion, 'etiqueta_competencia', None)
        or asignacion.competencia
        or ('Apoyo transversal' if getattr(asignacion, 'es_apoyo_transversal', False) else 'Formación en ficha')
    )


def _texto_rango_semana(inicio: date, fin: date) -> str:
    if inicio == fin:
        return f'{inicio.day} {MESES_CORTOS[inicio.month - 1]}'
    if inicio.month == fin.month:
        return f'{inicio.day} al {fin.day} {MESES_CORTOS[fin.month - 1]}'
    return f'{inicio.day} {MESES_CORTOS[inicio.month - 1]} al {fin.day} {MESES_CORTOS[fin.month - 1]}'


def _ordenar_jornadas(jornadas: Iterable[str]) -> list[str]:
    presentes = set(jornadas)
    return [j for j in ORDEN_JORNADAS if j in presentes]


def _meta_semana(semana: dict[str, Any]) -> dict[str, Any]:
    return {'semana': semana, 'clave': semana['clave'], 'numero': semana['numero'], 'etiqueta': semana['etiqueta']}


def semanas_del_mes(desde: date, hasta: date, dias: Iterable[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Agrupa los días (L-S) dentro del rango en semanas consecutivas S1, S2, ..., S5/S6."""
    lista_dias = dias_del_rango(desde, hasta) if dias is None else list(dias)
    filtrados = sorted(
        (d for d in lista_dias if desde <= d['fecha'] <= hasta and d['fecha'].weekday() <= 5),
        key=lambda d: d['fecha'],
    )
    agrupadas: OrderedDict[date, list[dict[str, Any]]] = OrderedDict()
    for dia in filtrados:
        agrupadas.setdefault(dia['fecha'] - timedelta(days=dia['fecha'].weekday()), []).append(dia)

    semanas = []
    for numero, dias_sem in enumerate(agrupadas.values(), start=1):
        inicio, fin = dias_sem[0]['fecha'], dias_sem[-1]['fecha']
        semanas.append({
            'numero': numero, 'clave': f's{numero}', 'etiqueta': f'S{numero}',
            'rango_texto': _texto_rango_semana(inicio, fin),
            'inicio': inicio, 'fin': fin, 'inicio_iso': inicio.isoformat(), 'fin_iso': fin.isoformat(),
            'dias': dias_sem, 'laborables': sum(1 for d in dias_sem if d['laborable']),
        })
    return semanas


def _semana_de_instructor(fila: dict[str, Any], semana: dict[str, Any]) -> dict[str, Any]:
    fechas_sem = [d['fecha'] for d in semana['dias']]
    fechas_lab = [d['fecha'] for d in semana['dias'] if d['laborable']]
    celdas = fila['celdas']
    asignaciones_unicas: OrderedDict[Any, AsignacionProgramacion] = OrderedDict()
    dias_ocupados, jornadas_vistas = [], set()
    for fecha in fechas_sem:
        del_dia = celdas.get(fecha, [])
        if del_dia:
            dias_ocupados.append(fecha)
            for asig in del_dia:
                asignaciones_unicas.setdefault(asig.id if asig.id is not None else id(asig), asig)
                jornadas_vistas.add(asig.jornada)

    asignaciones = list(asignaciones_unicas.values())
    dias_programados = sum(1 for fecha in fechas_lab if fecha in celdas)
    habiles = len(fechas_lab)
    return {
        **_meta_semana(semana),
        'asignaciones': asignaciones, 'etiquetas_competencia': [_etiqueta_competencia(a) for a in asignaciones],
        'dias_habiles': habiles, 'dias_laborables': habiles, 'dias_programados': dias_programados,
        'dias_ocupados': dias_ocupados, 'dias_libres': [f for f in fechas_lab if f not in celdas],
        'jornadas_ocupadas': _ordenar_jornadas(jornadas_vistas),
        'porcentaje': porcentaje(dias_programados, habiles), 'nivel': nivel_ocupacion(habiles, dias_programados),
    }


def _semanas_de_grupo(filas_grupo: list[dict[str, Any]], semanas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    resumen_semanas = []
    for idx, semana in enumerate(semanas):
        habiles = programados = libres = inst_programados = inst_huecos = 0
        jornadas_vistas = set()
        for fila in filas_grupo:
            f_sem = fila['semanas'][idx]
            habiles += f_sem['dias_habiles']
            programados += f_sem['dias_programados']
            libres += len(f_sem['dias_libres'])
            if f_sem['dias_ocupados']:
                inst_programados += 1
            if f_sem['nivel'] in (NIVEL_SIN_PROGRAMACION, NIVEL_PARCIAL):
                inst_huecos += 1
            jornadas_vistas.update(f_sem['jornadas_ocupadas'])
        resumen_semanas.append({
            **_meta_semana(semana),
            'dias_habiles': habiles, 'laborables': habiles, 'dias_programados': programados,
            'programados': programados, 'dias_libres': libres,
            'instructores_programados': inst_programados, 'instructores_con_huecos': inst_huecos,
            'jornadas_ocupadas': _ordenar_jornadas(jornadas_vistas),
            'porcentaje': porcentaje(programados, habiles), 'nivel': nivel_ocupacion(habiles, programados),
        })
    return resumen_semanas


def construir_perspectiva_equipos(
    filas: list[dict[str, Any]], semanas: list[dict[str, Any]], equipos_visibles: set[int] | None = None,
) -> list[dict[str, Any]]:
    """Enriquece cada grupo de equipo y cada instructor con su detalle por semana."""
    for fila in filas:
        fila['semanas'] = [_semana_de_instructor(fila, sem) for sem in semanas]
    grupos = agrupar_por_equipo(filas, equipos_visibles)
    for grupo in grupos:
        grupo['semanas'] = _semanas_de_grupo(grupo['filas'], semanas)
    return grupos


def _resumen_semana_ficha(
    asignaciones_con_fechas: list[tuple[AsignacionProgramacion, set[date]]], semana: dict[str, Any],
) -> dict[str, Any]:
    fechas_sem = {d['fecha'] for d in semana['dias']}
    fechas_lab = {d['fecha'] for d in semana['dias'] if d['laborable']}
    asigs_sem, jornadas_vistas, cubiertos_lab = [], set(), set()
    instructores: OrderedDict[int, Instructor] = OrderedDict()
    for asig, fechas_asig in asignaciones_con_fechas:
        en_semana = fechas_asig & fechas_sem
        if not en_semana:
            continue
        asigs_sem.append(asig)
        instructores.setdefault(asig.instructor_id, asig.instructor)
        jornadas_vistas.add(asig.jornada)
        cubiertos_lab.update(en_semana & fechas_lab)

    habiles = len(fechas_lab)
    return {
        **_meta_semana(semana), 'asignaciones': asigs_sem,
        'etiquetas_competencia': [_etiqueta_competencia(a) for a in asigs_sem],
        'instructores': list(instructores.values()), 'jornadas': _ordenar_jornadas(jornadas_vistas),
        'dias_habiles': habiles, 'dias_cubiertos': len(cubiertos_lab), 'descubierta': habiles > 0 and not asigs_sem,
    }


def construir_perspectiva_programas(
    fichas: Iterable[Ficha], desde: date, hasta: date, semanas: list[dict[str, Any]], programa_filtro: str | None = None,
) -> dict[str, Any]:
    """Agrupa fichas por programa y calcula cobertura semanal y alertas por ficha."""
    todas_fichas = list(fichas)
    programas_disponibles = sorted(
        {(f.nombre_programa or '').strip() for f in todas_fichas if (f.nombre_programa or '').strip()},
        key=str.casefold,
    )
    filtro = (programa_filtro or '').strip().casefold()
    fichas_filtradas = [
        f for f in todas_fichas
        if (f.nombre_programa or '').strip().casefold() == filtro
        or (f.codigo_programa or '').strip().casefold() == filtro
    ] if filtro else todas_fichas

    por_ficha: dict[int, list[tuple[AsignacionProgramacion, set[date]]]] = {f.id: [] for f in fichas_filtradas}
    if por_ficha:
        asignaciones = (
            AsignacionProgramacion.query.options(joinedload(AsignacionProgramacion.instructor))
            .filter(AsignacionProgramacion.ficha_id.in_(por_ficha),
                    AsignacionProgramacion.fecha_inicio <= hasta, AsignacionProgramacion.fecha_fin >= desde)
            .order_by(AsignacionProgramacion.fecha_inicio, AsignacionProgramacion.jornada, AsignacionProgramacion.id)
            .all()
        )
        for asig in asignaciones:
            por_ficha[asig.ficha_id].append((asig, set(fechas_de_asignacion(asig, desde, hasta))))

    grupos: OrderedDict[tuple[str, str | None], dict[str, Any]] = OrderedDict()
    alertas_fichas, total_habiles, total_cubiertos = [], 0, 0
    for ficha in sorted(fichas_filtradas, key=lambda f: ((f.nombre_programa or '').casefold(), f.codigo_programa or '', f.codigo)):
        semanas_ficha = [_resumen_semana_ficha(por_ficha[ficha.id], sem) for sem in semanas]
        habiles_ficha = sum(s['dias_habiles'] for s in semanas_ficha)
        cubiertos_ficha = sum(s['dias_cubiertos'] for s in semanas_ficha)
        total_habiles += habiles_ficha
        total_cubiertos += cubiertos_ficha
        semanas_descubiertas = [s['semana'] for s in semanas_ficha if s['descubierta']]
        cobertura_pct = porcentaje(cubiertos_ficha, habiles_ficha)
        alertas_ficha = [
            {'semana': s, 'clave': s['clave'], 'etiqueta': s['etiqueta'], 'rango_texto': s['rango_texto'],
             'inicio_iso': s['inicio_iso'], 'fin_iso': s['fin_iso'],
             'mensaje': f"Sin instructor programado en {s['etiqueta']} ({s['rango_texto']})."}
            for s in semanas_descubiertas
        ]
        grupo = grupos.setdefault((ficha.nombre_programa, ficha.codigo_programa), {
            'programa': ficha.nombre_programa, 'codigo_programa': ficha.codigo_programa, 'fichas': [],
        })
        grupo['fichas'].append({
            'ficha': ficha, 'equipo': ficha.equipo, 'semanas': semanas_ficha,
            'semanas_descubiertas': semanas_descubiertas, 'cobertura_pct': cobertura_pct,
            'dias_habiles': habiles_ficha, 'dias_cubiertos': cubiertos_ficha, 'alertas': alertas_ficha,
        })
        if semanas_descubiertas:
            etiquetas = ', '.join(s['etiqueta'] for s in semanas_descubiertas)
            alertas_fichas.append({
                'ficha': ficha, 'programa': ficha.nombre_programa, 'codigo_programa': ficha.codigo_programa,
                'equipo': ficha.equipo, 'semanas_descubiertas': semanas_descubiertas,
                'cantidad_descubiertas': len(semanas_descubiertas), 'cobertura_pct': cobertura_pct,
                'mensaje': f'{len(semanas_descubiertas)} semana(s) sin cobertura: {etiquetas}.',
            })

    alertas_fichas.sort(key=lambda a: (-a['cantidad_descubiertas'], a['ficha'].codigo))
    return {
        'programas': list(grupos.values()), 'programas_disponibles': programas_disponibles,
        'programa_filtro': programa_filtro.strip() if filtro else None, 'alertas_fichas': alertas_fichas,
        'fichas_total': len(fichas_filtradas), 'fichas_sin_cobertura': len(alertas_fichas),
        'porcentaje_cobertura': porcentaje(total_cubiertos, total_habiles),
    }


def _slot_dia_jornada(dia: dict[str, Any], asignaciones_dia: list[AsignacionProgramacion], jornada: str) -> dict[str, Any]:
    base = {'jornada': jornada, 'etiqueta_jornada': JORNADAS[jornada], 'fecha': dia['fecha'],
            'festivo': dia['festivo'], 'asignacion_id': None, 'ficha_id': None,
            'ficha': None, 'ficha_codigo': None, 'competencia': None}
    if dia['festivo']:
        return {**base, 'estado': 'festivo'}
    bloqueo = next((a for a in asignaciones_dia if a.jornada == jornada), None)
    if bloqueo is not None:
        return {**base, 'estado': 'bloqueado', 'asignacion_id': bloqueo.id, 'ficha_id': bloqueo.ficha_id,
                'ficha': bloqueo.ficha, 'ficha_codigo': bloqueo.ficha.codigo if bloqueo.ficha else None,
                'competencia': _etiqueta_competencia(bloqueo), 'asignacion': bloqueo}
    return {**base, 'estado': 'disponible'}


def _celda_semana_jornada(fila: dict[str, Any], semana: dict[str, Any], jornada: str) -> dict[str, Any]:
    slots = [_slot_dia_jornada(dia, fila['celdas'].get(dia['fecha'], []), jornada) for dia in semana['dias']]
    disponibles = [s['fecha'] for s in slots if s['estado'] == 'disponible']
    bloqueados = [s for s in slots if s['estado'] == 'bloqueado']
    festivos = [s['fecha'] for s in slots if s['estado'] == 'festivo']
    estado = 'festivo' if len(festivos) == len(slots) else ('bloqueado' if bloqueados else 'disponible')
    primero = bloqueados[0] if bloqueados else None
    return {
        'jornada': jornada, 'etiqueta': JORNADAS[jornada], 'estado': estado, 'parcial': bool(bloqueados and disponibles),
        'dias': slots, 'dias_disponibles': disponibles, 'dias_bloqueados': bloqueados, 'dias_festivos': festivos,
        'disponibles_count': len(disponibles), 'bloqueados_count': len(bloqueados),
        'asignacion_id': primero['asignacion_id'] if primero else None, 'ficha_id': primero['ficha_id'] if primero else None,
        'ficha': primero['ficha'] if primero else None, 'ficha_codigo': primero['ficha_codigo'] if primero else None,
        'competencia': primero['competencia'] if primero else None,
        'asignacion': primero.get('asignacion') if primero else None,
        'fichas': list(OrderedDict.fromkeys(b['ficha_codigo'] for b in bloqueados if b['ficha_codigo'])),
    }


def construir_matriz_jornadas(
    filas: list[dict[str, Any]], semanas: list[dict[str, Any]], jornada_filtro: str | None = None,
) -> dict[str, Any]:
    """Construye la matriz semanal/diaria de disponibilidad por jornada e instructor."""
    filtro = jornada_filtro if jornada_filtro in JORNADAS else None
    jornadas_visibles = [filtro] if filtro else list(ORDEN_JORNADAS)
    filas_matriz = []

    for fila in filas:
        semanas_fila = []
        resumen_jornadas = {
            j: {'jornada': j, 'etiqueta': JORNADAS[j], 'semanas_disponibles': [],
                'total_semanas_disponibles': 0, 'total_dias_disponibles': 0}
            for j in jornadas_visibles
        }
        for sem in semanas:
            celdas_j = {j: _celda_semana_jornada(fila, sem, j) for j in ORDEN_JORNADAS}
            dias_sem = [
                {'fecha': dia['fecha'], 'nombre': dia['nombre'], 'festivo': dia['festivo'],
                 'laborable': dia['laborable'], 'jornadas': {j: celdas_j[j]['dias'][idx] for j in ORDEN_JORNADAS}}
                for idx, dia in enumerate(sem['dias'])
            ]
            semanas_fila.append({**_meta_semana(sem), 'jornadas': celdas_j, 'dias': dias_sem})
            for j in jornadas_visibles:
                if celdas_j[j]['dias_disponibles']:
                    resumen_jornadas[j]['semanas_disponibles'].append(sem['etiqueta'])
                    resumen_jornadas[j]['total_semanas_disponibles'] += 1
                    resumen_jornadas[j]['total_dias_disponibles'] += celdas_j[j]['disponibles_count']

        filas_matriz.append({
            'instructor': fila['instructor'], 'equipo': fila['instructor'].equipo,
            'externo': bool(fila.get('externo', False)), 'semanas': semanas_fila, 'resumen_jornadas': resumen_jornadas,
        })

    resumen_semanas = [
        {**_meta_semana(sem),
         'jornadas': {
             j: {'jornada': j, 'etiqueta': JORNADAS[j], 'total': len(filas_matriz),
                 'disponibles': sum(1 for fm in filas_matriz if fm['semanas'][idx]['jornadas'][j]['estado'] == 'disponible'),
                 'bloqueados': sum(1 for fm in filas_matriz if fm['semanas'][idx]['jornadas'][j]['estado'] == 'bloqueado'),
                 'con_dias_disponibles': sum(1 for fm in filas_matriz if fm['semanas'][idx]['jornadas'][j]['dias_disponibles']),
                 'festivos': sum(1 for fm in filas_matriz if fm['semanas'][idx]['jornadas'][j]['estado'] == 'festivo')}
             for j in jornadas_visibles
         }}
        for idx, sem in enumerate(semanas)
    ]
    return {'jornada_filtro': filtro, 'jornadas_visibles': jornadas_visibles, 'filas': filas_matriz, 'resumen_semanas': resumen_semanas}


def _construir_alertas_unificadas(alertas_instructores: list[dict[str, Any]], alertas_fichas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    unificadas = []
    for f in alertas_instructores:
        balance = f.get('balance_horas') or {}
        exceso = f['nivel'] == 'exceso_horas'
        sin_prog = f['nivel'] == NIVEL_SIN_PROGRAMACION
        if balance.get('tiene_alerta'):
            detalle = f"{balance['mensaje']} ({balance['norma_corta']})"
            inicio_iso = balance.get('fecha_accion') or (f['dias_libres'][0].isoformat() if f['dias_libres'] else None)
            fin_iso = balance.get('fin_iso') or (f['dias_libres'][-1].isoformat() if f['dias_libres'] else inicio_iso)
        else:
            detalle = (f"No tiene asignaciones en {f['dias_laborables']} días hábiles."
                       if sin_prog else f"{len(f['dias_libres'])} de {f['dias_laborables']} días hábiles libres.")
            inicio_iso = f['dias_libres'][0].isoformat() if f['dias_libres'] else None
            fin_iso = f['dias_libres'][-1].isoformat() if f['dias_libres'] else inicio_iso
        prioridad = 0 if (exceso or sin_prog) else 1
        unificadas.append({
            'tipo': 'instructor', 'prioridad': prioridad, 'titulo': f['instructor'].nombre,
            'subtitulo': f['instructor'].equipo.nombre if f['instructor'].equipo else 'Sin equipo asignado',
            'nivel': f['nivel'], 'etiqueta_nivel': f['etiqueta_nivel'], 'detalle': detalle,
            'instructor_id': f['instructor'].id, 'ficha_id': None,
            'inicio_iso': inicio_iso, 'fin_iso': fin_iso, 'datos': f,
        })
    for af in alertas_fichas:
        sin_cob = af['cobertura_pct'] == 0
        etiquetas = ', '.join(s['etiqueta'] for s in af['semanas_descubiertas'])
        unificadas.append({
            'tipo': 'ficha', 'prioridad': 0 if sin_cob else 1, 'titulo': f"Ficha {af['ficha'].codigo}",
            'subtitulo': af['programa'], 'nivel': NIVEL_SIN_PROGRAMACION if sin_cob else NIVEL_PARCIAL,
            'etiqueta_nivel': 'Sin cobertura' if sin_cob else 'Cobertura parcial',
            'detalle': f"{af['cantidad_descubiertas']} semana(s) sin cobertura: {etiquetas}.",
            'instructor_id': None, 'ficha_id': af['ficha'].id,
            'inicio_iso': af['semanas_descubiertas'][0]['inicio_iso'],
            'fin_iso': af['semanas_descubiertas'][0]['fin_iso'], 'datos': af,
        })
    unificadas.sort(key=lambda item: (item['prioridad'], 0 if item['tipo'] == 'instructor' else 1, item['titulo']))
    return unificadas


def _semanas_grupo_desde_entrada(grupo: dict[str, Any], semanas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if 'semanas' in grupo:
        return grupo['semanas']
    filas_con_semanas = [{**f, 'semanas': [_semana_de_instructor(f, sem) for sem in semanas]} for f in grupo['filas']]
    return _semanas_de_grupo(filas_con_semanas, semanas)


def construir_perspectiva_general(
    filas: list[dict[str, Any]], grupos_equipos: list[dict[str, Any]],
    perspectiva_programas: dict[str, Any], semanas: list[dict[str, Any]],
) -> dict[str, Any]:
    """Consolida KPIs del mes, resúmenes semanales por equipo/programa y alertas accionables."""
    from app.services.programacion_instructores import (
        alertas_horas, instructores_sin_vinculacion, resumen_horas,
    )

    resumen_inst = {**resumen(filas), **resumen_horas(filas)}
    fichas_items = [f for prog in perspectiva_programas.get('programas', []) for f in prog.get('fichas', [])]
    habiles_fichas = sum(f['dias_habiles'] for f in fichas_items)
    cubiertos_fichas = sum(f['dias_cubiertos'] for f in fichas_items)
    alertas_instructores = alertas(filas)
    alertas_de_horas = alertas_horas(filas)
    sin_vinculacion = instructores_sin_vinculacion(filas)
    alertas_fichas = list(perspectiva_programas.get('alertas_fichas', []))

    resumen_equipos_semanas = [
        {'equipo': g['equipo'], 'nombre': g['nombre'], 'instructores': len(g['filas']),
         'porcentaje': g['porcentaje'], 'alertas': g['alertas'], 'semanas': _semanas_grupo_desde_entrada(g, semanas)}
        for g in grupos_equipos
    ]
    resumen_programas_semanas = [
        {'programa': prog['programa'], 'codigo_programa': prog['codigo_programa'], 'fichas': len(prog['fichas']),
         'fichas_sin_cobertura': sum(1 for f in prog['fichas'] if f['semanas_descubiertas']),
         'porcentaje': porcentaje(sum(f['dias_cubiertos'] for f in prog['fichas']), sum(f['dias_habiles'] for f in prog['fichas'])),
         'semanas': [
             {**_meta_semana(sem),
              'dias_habiles': (hab_s := sum(f['semanas'][idx]['dias_habiles'] for f in prog['fichas'])),
              'dias_cubiertos': (cub_s := sum(f['semanas'][idx]['dias_cubiertos'] for f in prog['fichas'])),
              'fichas_descubiertas': sum(1 for f in prog['fichas'] if f['semanas'][idx]['descubierta']),
              'fichas_cubiertas': sum(1 for f in prog['fichas']
                                      if f['semanas'][idx]['dias_habiles'] > 0 and not f['semanas'][idx]['descubierta']),
              'porcentaje': porcentaje(cub_s, hab_s), 'nivel': nivel_ocupacion(hab_s, cub_s)}
             for idx, sem in enumerate(semanas)
         ]}
        for prog in perspectiva_programas.get('programas', [])
    ]
    return {
        'resumen': {
            **resumen_inst, 'porcentaje_ocupacion': resumen_inst['porcentaje'],
            'fichas_total': len(fichas_items),
            'fichas_sin_cobertura': perspectiva_programas.get('fichas_sin_cobertura', len(alertas_fichas)),
            'porcentaje_cobertura': porcentaje(cubiertos_fichas, habiles_fichas),
        },
        'alertas_instructores': alertas_instructores, 'alertas_horas': alertas_de_horas,
        'instructores_sin_vinculacion': sin_vinculacion, 'alertas_fichas': alertas_fichas,
        'alertas': _construir_alertas_unificadas(alertas_instructores, alertas_fichas),
        'resumen_equipos_semanas': resumen_equipos_semanas, 'resumen_programas_semanas': resumen_programas_semanas,
    }
