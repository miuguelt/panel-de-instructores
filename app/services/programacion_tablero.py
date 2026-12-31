"""Serialización del estado completo del tablero unificado de programación."""

from __future__ import annotations
from app.helpers import fecha_hoy_colombia

from collections import OrderedDict
from datetime import date
from typing import Any

from sqlalchemy.orm import joinedload

from app.models.instructor import Instructor
from app.models.programacion import DIAS_SEMANA, JORNADAS, MASCARA_LUNES_A_VIERNES, AsignacionProgramacion
from app.routes.programacion_soporte import equipos_del_usuario, fichas_visibles, rango_de_vista, titulo_de_rango
from app.services import programacion_instructores as pi
from app.services.permisos import ids_equipos_liderados, puede_programar
from app.services.programacion_base import (
    TIPOS_ENTRE_EQUIPOS,
    dias_desde_mascara,
    fechas_de_asignacion,
    tipo_de_competencia,
)
from app.services.programacion_historial import ids_asignaciones_con_cambios_pendientes
from app.services.programacion_perspectivas import (
    construir_perspectiva_equipos,
    construir_perspectiva_general,
    construir_perspectiva_programas,
    semanas_del_mes,
)


def _serializar_ambientes_selector() -> list[dict[str, Any]]:
    from app.services.ambientes_catalogo import listar_ambientes

    return [
        {
            'id': amb.id,
            'codigo': amb.codigo or '',
            'nombre': amb.nombre,
            'etiqueta': amb.etiqueta_completa,
            'sede': amb.sede or '',
            'tipo': amb.tipo_etiqueta,
            'capacidad': amb.capacidad,
            'estado': amb.estado,
        }
        for amb in listar_ambientes(incluir_inactivos=False)
    ]


def _construir_columnas(vista: str, semanas: list[dict[str, Any]], dias: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if vista == 'semana':
        return [
            {
                'clave': d['fecha'].isoformat(),
                'etiqueta': f"{d['nombre'][:3]} {d['fecha'].day}",
                'rango_texto': d['nombre'],
                'inicio_iso': d['fecha'].isoformat(),
                'fin_iso': d['fecha'].isoformat(),
                'fecha_iso': d['fecha'].isoformat(),
                'laborable': bool(d['laborable']),
                'festivo': d['festivo'],
                'dia_bit': d['fecha'].weekday(),
            }
            for d in dias
        ]
    return [
        {
            'clave': s['clave'],
            'etiqueta': s['etiqueta'],
            'rango_texto': s['rango_texto'],
            'inicio_iso': s['inicio_iso'],
            'fin_iso': s['fin_iso'],
            'laborable': s['laborables'] > 0,
            'laborables': s['laborables'],
            'festivo': None,
            'dias': [
                {
                    'fecha_iso': d['fecha'].isoformat(),
                    'nombre': d['nombre'],
                    'laborable': bool(d['laborable']),
                    'festivo': d['festivo'],
                }
                for d in s['dias']
            ],
        }
        for s in semanas
    ]


def _serializar_asignacion(
    asig: AsignacionProgramacion,
    vista: str,
    desde: date,
    hasta: date,
    columnas: list[dict[str, Any]],
    cambios_pendientes_ids: set[int],
    tipos_cache: dict[tuple[int, str], str],
    usuario,
) -> dict[str, Any] | None:
    inicio_vis = max(asig.fecha_inicio, desde)
    fin_vis = min(asig.fecha_fin, hasta)
    col_indices = [
        idx for idx, col in enumerate(columnas)
        if col['inicio_iso'] <= fin_vis.isoformat() and col['fin_iso'] >= inicio_vis.isoformat()
    ]
    if not col_indices:
        return None
    fechas_act = [f.isoformat() for f in fechas_de_asignacion(asig, desde, hasta)]
    col_ini, col_fin = col_indices[0], col_indices[-1]
    comp_nombre = (asig.competencia or '').strip()
    if comp_nombre:
        clave_tipo = (asig.ficha_id, comp_nombre)
        if clave_tipo not in tipos_cache:
            tipos_cache[clave_tipo] = tipo_de_competencia(asig.ficha_id, comp_nombre)
        tipo_comp = tipos_cache[clave_tipo]
    else:
        tipo_comp = 'transversal' if asig.es_apoyo_transversal else 'general'

    ficha = asig.ficha
    inst = asig.instructor
    semanas_cubiertas = [
        {
            'clave': columnas[i]['clave'],
            'etiqueta': columnas[i]['etiqueta'],
            'rango_texto': columnas[i]['rango_texto'],
            'inicio_iso': max(asig.fecha_inicio.isoformat(), columnas[i]['inicio_iso']),
            'fin_iso': min(asig.fecha_fin.isoformat(), columnas[i]['fin_iso']),
        }
        for i in col_indices
    ] if vista == 'mes' else []
    dias_lista = dias_desde_mascara(asig.dias_semana)
    return {
        'id': asig.id,
        'instructor_id': asig.instructor_id,
        'instructor_nombre': inst.nombre if inst else 'Instructor',
        'instructor_equipo_id': inst.equipo_id if inst else None,
        'instructor_equipo_nombre': inst.equipo.nombre if (inst and inst.equipo) else None,
        'ficha_id': asig.ficha_id,
        'ficha_codigo': ficha.codigo if ficha else '',
        'ficha_programa': ficha.nombre_programa if ficha else '',
        'ficha_equipo_id': ficha.equipo_id if ficha else None,
        'ficha_equipo_nombre': ficha.equipo.nombre if (ficha and ficha.equipo) else None,
        'competencia': asig.competencia or '',
        'etiqueta_competencia': asig.etiqueta_competencia,
        'tipo_competencia': tipo_comp,
        'es_transversal': bool(tipo_comp in TIPOS_ENTRE_EQUIPOS or asig.es_apoyo_transversal),
        'es_apoyo_transversal': bool(asig.es_apoyo_transversal),
        'permitir_traslape_ficha': bool(getattr(asig, 'permitir_traslape_ficha', False)),
        'ambiente_id': asig.ambiente_id,
        'ambiente_nombre': asig.ambiente.etiqueta_completa if asig.ambiente else None,
        'ambiente_efectivo_id': asig.ambiente_efectivo_id,
        'ambiente_efectivo_nombre': asig.ambiente_efectivo.etiqueta_completa if asig.ambiente_efectivo else None,
        'permitir_compartir_ambiente': bool(getattr(asig, 'permitir_compartir_ambiente', False)),
        'motivo_ambiente_compartido': getattr(asig, 'motivo_ambiente_compartido', '') or '',
        'fecha_inicio': asig.fecha_inicio.isoformat(),
        'fecha_fin': asig.fecha_fin.isoformat(),
        'dias_semana': asig.dias_semana,
        'dias_lista': dias_lista,
        'dias_etiqueta': asig.dias_etiqueta,
        'es_lv_completo': asig.dias_semana == MASCARA_LUNES_A_VIERNES,
        'jornada': asig.jornada,
        'jornada_etiqueta': asig.jornada_etiqueta,
        'horas_sesion': asig.horas_sesion,
        'horas_sesion_efectivas': asig.horas_sesion_efectivas,
        'observacion': asig.observacion or '',
        'puede_editar': bool(puede_programar(inst, ficha, usuario)),
        'cambio_pendiente': asig.id in cambios_pendientes_ids,
        'col_inicio': col_ini,
        'col_fin': col_fin,
        'col_span': col_fin - col_ini + 1,
        'recortada_izq': asig.fecha_inicio < desde,
        'recortada_der': asig.fecha_fin > hasta,
        'fechas_activas': fechas_act,
        'semanas_cubiertas': semanas_cubiertas,
        'url_editar': f'/programacion/asignaciones/{asig.id}',
        'url_eliminar': f'/programacion/asignaciones/{asig.id}/eliminar',
        'url_liberar': f'/programacion/asignaciones/{asig.id}/liberar-tramo',
        'url_reemplazar': f'/programacion/asignaciones/{asig.id}/reemplazar',
    }


def _serializar_alertas(general: dict[str, Any]) -> list[dict[str, Any]]:
    salida = []
    for item in general.get('alertas', ()):
        entrada = {
            'tipo': item['tipo'],
            'prioridad': item['prioridad'],
            'titulo': item['titulo'],
            'subtitulo': item['subtitulo'],
            'nivel': item['nivel'],
            'etiqueta_nivel': item['etiqueta_nivel'],
            'detalle': item['detalle'],
            'instructor_id': item['instructor_id'],
            'ficha_id': item['ficha_id'],
            'inicio_iso': item['inicio_iso'],
            'fin_iso': item['fin_iso'],
        }
        if item['tipo'] == 'instructor':
            bal = ((item.get('datos') or {}).get('balance_horas')) or {}
            if bal.get('tiene_alerta'):
                entrada['detalle'] = bal.get('mensaje') or item['detalle']
                entrada.update({
                    'vinculacion_etiqueta': bal.get('vinculacion_etiqueta'),
                    'norma_corta': bal.get('norma_corta'),
                    'explicacion_riesgo': bal.get('explicacion_riesgo'),
                    'nota_vigencia': bal.get('nota_vigencia'),
                    'sustento_normativo': list(bal.get('sustento_normativo') or ()),
                    'es_exceso': bool(bal.get('es_exceso')),
                })
        salida.append(entrada)
    return salida


def _serializar_grupos_equipos(grupos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    salida = []
    for g in grupos:
        eq = g['equipo']
        instructores_out = []
        for f in g['filas']:
            bal = f.get('balance_horas') or {}
            instructores_out.append({
                'id': f['instructor'].id,
                'nombre': f['instructor'].nombre,
                'equipo_id': f['instructor'].equipo_id,
                'equipo_nombre': f['instructor'].equipo.nombre if f['instructor'].equipo else None,
                'externo': bool(f.get('externo', False)),
                'porcentaje': f['porcentaje'],
                'nivel': f['nivel'],
                'etiqueta_nivel': f['etiqueta_nivel'],
                'dias_laborables': f['dias_laborables'],
                'dias_programados': f['dias_programados'],
                'dias_libres': [d.isoformat() for d in f['dias_libres']],
                'tipo_vinculacion': bal.get('tipo_vinculacion'),
                'vinculacion_etiqueta': bal.get('vinculacion_etiqueta'),
                'horas_programadas_texto': bal.get('horas_programadas_texto'),
                'horas_referencia_texto': bal.get('horas_referencia_texto'),
                'horas_etiqueta': bal.get('etiqueta'),
                'horas_tono': bal.get('tono'),
                'horas_tiene_alerta': bool(bal.get('tiene_alerta')),
                'horas_norma_corta': bal.get('norma_corta'),
            })
        salida.append({
            'equipo_id': eq.id if eq else None,
            'nombre': g['nombre'],
            'lider_nombre': eq.lider.nombre if (eq and eq.lider) else None,
            'porcentaje': g['porcentaje'],
            'alertas': g['alertas'],
            'instructores': instructores_out,
            'semanas': [
                {'clave': s['clave'], 'etiqueta': s['etiqueta'], 'porcentaje': s['porcentaje'], 'nivel': s['nivel']}
                for s in g.get('semanas', ())
            ],
        })
    return salida


def _serializar_programas(perspectiva_programas: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    programas_out = []
    fichas_bandeja = []
    for prog in perspectiva_programas.get('programas', ()):
        fichas_prog = []
        for f_item in prog['fichas']:
            fic = f_item['ficha']
            descubiertas = [
                {'clave': s['clave'], 'etiqueta': s['etiqueta'], 'inicio_iso': s['inicio_iso'], 'fin_iso': s['fin_iso']}
                for s in f_item['semanas_descubiertas']
            ]
            ficha_dict = {
                'id': fic.id,
                'codigo': fic.codigo,
                'nombre_programa': fic.nombre_programa,
                'codigo_programa': fic.codigo_programa or '',
                'equipo_id': fic.equipo_id,
                'equipo_nombre': f_item['equipo'].nombre if f_item['equipo'] else None,
                'cobertura_pct': f_item['cobertura_pct'],
                'dias_habiles': f_item['dias_habiles'],
                'dias_cubiertos': f_item['dias_cubiertos'],
                'semanas_descubiertas': descubiertas,
                'cantidad_descubiertas': len(descubiertas),
                'url_competencias': f'/programacion/fichas/{fic.id}/competencias?detalle=1',
            }
            fichas_prog.append(ficha_dict)
            fichas_bandeja.append(ficha_dict)
        programas_out.append({
            'programa': prog['programa'],
            'codigo_programa': prog['codigo_programa'] or '',
            'fichas': fichas_prog,
        })
    fichas_bandeja.sort(key=lambda f: (-f['cantidad_descubiertas'], f['codigo']))
    return programas_out, fichas_bandeja


def construir_estado_tablero(
    usuario,
    params: dict[str, Any],
    *,
    contexto_precargado: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Construye el estado completo JSON del tablero unificado para un periodo y filtros."""
    ctx = contexto_precargado or {}
    if ctx:
        desde, hasta, anterior, siguiente = ctx['desde'], ctx['hasta'], ctx['anterior'], ctx['siguiente']
        filas = ctx['filas']
        dias = ctx['dias']
        semanas = ctx['semanas']
        grupos = ctx['grupos']
        perspectiva_programas = ctx['perspectiva_programas']
        general = ctx['perspectiva_general']
    else:
        desde, hasta, anterior, siguiente = rango_de_vista(params['vista'], params['fecha'])
        instructores, propios = pi.instructores_visibles(usuario, desde, hasta, params['equipo'])
        filas = pi.ocupacion(instructores, desde, hasta)
        dias = pi.dias_del_rango(desde, hasta)
        semanas = semanas_del_mes(desde, hasta, dias)
        grupos = construir_perspectiva_equipos(filas, semanas, propios)
        perspectiva_programas = construir_perspectiva_programas(
            fichas_visibles(params['equipo'], usuario=usuario), desde, hasta, semanas, programa_filtro=params['programa'],
        )
        general = construir_perspectiva_general(filas, grupos, perspectiva_programas, semanas)
    columnas = _construir_columnas(params['vista'], semanas, dias)

    asigs_map: OrderedDict[int, AsignacionProgramacion] = OrderedDict()
    for f in filas:
        for a in f['asignaciones']:
            asigs_map.setdefault(a.id, a)
    for prog in perspectiva_programas.get('programas', ()):
        for fi in prog.get('fichas', ()):
            for sw in fi.get('semanas', ()):
                for a in sw.get('asignaciones', ()):
                    asigs_map.setdefault(a.id, a)

    cambios_pend_ids = (
        ctx['cambios_pendientes_ids']
        if 'cambios_pendientes_ids' in ctx
        else (
            ids_asignaciones_con_cambios_pendientes(asigs_map.keys())
            if usuario.es_coordinacion else set()
        )
    )
    tipos_cache: dict[tuple[int, str], str] = {}
    asignaciones = [
        item for a in asigs_map.values()
        if (item := _serializar_asignacion(a, params['vista'], desde, hasta, columnas, cambios_pend_ids, tipos_cache, usuario))
    ]
    jornadas_visibles = [params['jornada']] if params.get('jornada') in JORNADAS else list(JORNADAS.keys())
    programas_out, fichas_bandeja = _serializar_programas(perspectiva_programas)
    propios_lider = ids_equipos_liderados(usuario) if not usuario.es_coordinacion else set()
    inst_selector = [
        {
            'id': inst.id,
            'nombre': inst.nombre,
            'equipo_id': inst.equipo_id,
            'equipo_nombre': inst.equipo.nombre if inst.equipo else None,
            'es_propio': bool(usuario.es_coordinacion or inst.equipo_id in propios_lider),
        }
        for inst in (
            Instructor.query.options(joinedload(Instructor.equipo))
            .filter(Instructor.activo.is_(True), Instructor.rol != 'coordinacion')
            .order_by(Instructor.nombre).all()
        )
    ]
    resumen = general['resumen']
    return {
        'periodo': {
            'vista': params['vista'],
            'perspectiva': params['perspectiva'],
            'eje': 'fichas' if params['perspectiva'] == 'programas' else 'instructores',
            'fecha': params['fecha'].isoformat(),
            'desde': desde.isoformat(),
            'hasta': hasta.isoformat(),
            'anterior': anterior.isoformat(),
            'siguiente': siguiente.isoformat(),
            'titulo': titulo_de_rango(params['vista'], desde, hasta),
            'hoy': fecha_hoy_colombia().isoformat(),
        },
        'filtros': {
            'equipo': params.get('equipo'),
            'programa': params.get('programa') or '',
            'jornada': params.get('jornada') or '',
        },
        'filtros_opciones': {
            'equipos': [{'id': e.id, 'nombre': e.nombre} for e in equipos_del_usuario(usuario)],
            'programas': list(perspectiva_programas.get('programas_disponibles', ())),
            'jornadas': [{'clave': k, 'etiqueta': v} for k, v in JORNADAS.items()],
        },
        'jornadas': [{'clave': k, 'etiqueta': v, 'letra': v[:1]} for k, v in JORNADAS.items()],
        'jornadas_visibles': jornadas_visibles,
        'dias_semana': [{'bit': b, 'letra': l, 'nombre': n} for b, l, n in DIAS_SEMANA],
        'columnas': columnas,
        'semanas': [
            {
                'clave': s['clave'], 'etiqueta': s['etiqueta'], 'rango_texto': s['rango_texto'],
                'inicio_iso': s['inicio_iso'], 'fin_iso': s['fin_iso'], 'laborables': s['laborables'],
            }
            for s in semanas
        ],
        'resumen': {
            'instructores': resumen['instructores'],
            'sin_programacion': resumen['sin_programacion'],
            'con_dias_libres': resumen['con_dias_libres'],
            'completos': resumen['completos'],
            'porcentaje_ocupacion': resumen['porcentaje_ocupacion'],
            'fichas_total': resumen['fichas_total'],
            'fichas_sin_cobertura': resumen['fichas_sin_cobertura'],
            'porcentaje_cobertura': resumen['porcentaje_cobertura'],
            'pasados_de_horas': resumen.get('pasados_de_horas', 0),
            'bajos_de_horas': resumen.get('bajos_de_horas', 0),
            'cumplen_horas': resumen.get('cumplen_horas', 0),
            'sin_vinculacion': resumen.get('sin_vinculacion', 0),
            'alertas_horas_total': resumen.get('alertas_horas_total', 0),
        },
        'alertas': _serializar_alertas(general),
        'resumen_programas_semanas': [
            {
                'programa': pr['programa'],
                'fichas': pr['fichas'],
                'porcentaje': pr['porcentaje'],
                'semanas': [{'clave': s['clave'], 'etiqueta': s['etiqueta'], 'porcentaje': s['porcentaje']} for s in pr['semanas']],
            }
            for pr in general.get('resumen_programas_semanas', ())
        ],
        'equipos': _serializar_grupos_equipos(grupos),
        'programas': programas_out,
        'fichas_bandeja': fichas_bandeja,
        'instructores_selector': inst_selector,
        'ambientes_selector': _serializar_ambientes_selector(),
        'asignaciones': asignaciones,
        'permisos': {'es_coordinacion': bool(usuario.es_coordinacion), 'equipos_propios_ids': sorted(propios_lider)},
        'urls': {
            'tablero': '/programacion/tablero',
            'crear': '/programacion/asignaciones',
            'solo_libres': '/programacion/asignaciones/solo-libres',
            'intercambiar': '/programacion/asignaciones/intercambiar',
            'deshacer': '/programacion/deshacer',
            'disponibilidad': '/programacion/disponibilidad',
            'exportar': '/programacion/exportar.xlsx',
        },
    }
