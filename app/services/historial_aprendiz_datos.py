"""Analítica, comparativas y navegación cruzada para el historial del aprendiz."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from sqlalchemy.orm import joinedload

from app.models.aprendiz import Aprendiz
from app.models.grupo import Grupo, GrupoAprendiz
from app.services.evidencias_aprendiz import tareas_del_aprendiz
from app.services.permisos import puede_gestionar_tarea
from app.services.reporte_aprendiz import resumir_evidencias
from app.services.trabajos_grupales import obtener_trabajos_grupales


def _promedio(valores: list[float]) -> Optional[float]:
    if not valores:
        return None
    return round(sum(valores) / len(valores), 1)


def calcular_promedios_ficha(filas_ranking: list[dict[str, Any]]) -> dict[str, Optional[float]]:
    """Calcula promedios reales de la ficha a partir de las filas del ranking."""
    if not filas_ranking:
        return {
            'puntaje_total': None,
            'porcentaje_aprobados': None,
            'porcentaje_asistencia': None,
            'porcentaje_evidencias': None,
        }
    return {
        'puntaje_total': _promedio([float(f.get('puntaje_total') or 0.0) for f in filas_ranking]),
        'porcentaje_aprobados': _promedio([float(f.get('porcentaje_aprobados') or 0.0) for f in filas_ranking]),
        'porcentaje_asistencia': _promedio([float(f.get('porcentaje_asistencia') or 0.0) for f in filas_ranking]),
        'porcentaje_evidencias': _promedio([float(f.get('porcentaje_evidencias') or 0.0) for f in filas_ranking]),
    }


def construir_datos_graficos_historial(
    filas_ranking: list[dict[str, Any]],
    ranking_propio: Optional[dict[str, Any]],
    stats_juicios: dict[str, Any],
    pct_asistencia: Optional[float],
    tareas_resumen: dict[str, Any],
    resumen_tipos: dict[str, Any],
    asistencia_mensual: list[tuple[str, dict[str, Any]]],
    curva_rendimiento: dict[str, Any],
) -> dict[str, Any]:
    """Estructura los conjuntos de datos reales para los gráficos Chart.js del historial."""
    promedios = calcular_promedios_ficha(filas_ranking)

    puntos_curva = curva_rendimiento.get('puntos') or []
    curva_data = {
        'disponible': bool(puntos_curva),
        'etiquetas': [p['fecha_str'] for p in puntos_curva],
        'puntajes': [p['puntaje'] for p in puntos_curva],
        'asistencia': [p['asistencia'] for p in puntos_curva],
        'evidencias': [p['evidencias'] for p in puntos_curva],
        'juicios': [p['juicios'] for p in puntos_curva],
        'meta': 70,
        'promedio_ficha': promedios['puntaje_total'],
    }

    puntaje_aprendiz = (
        round(float(ranking_propio['puntaje_total']), 1)
        if ranking_propio
        else (curva_rendimiento.get('puntaje_actual') if curva_rendimiento.get('tiene_datos') else None)
    )
    pilares_data = {
        'etiquetas': ['Avance RAPs', 'Asistencia', 'Entregas a tiempo', 'Puntaje integral'],
        'aprendiz': [
            round(float(stats_juicios.get('pct_total') or 0), 1),
            round(float(pct_asistencia), 1) if pct_asistencia is not None else 0.0,
            round(float(tareas_resumen.get('pct_a_tiempo') or 0), 1),
            round(float(puntaje_aprendiz), 1) if puntaje_aprendiz is not None else 0.0,
        ],
        'promedio_ficha': [
            promedios['porcentaje_aprobados'] or 0.0,
            promedios['porcentaje_asistencia'] or 0.0,
            promedios['porcentaje_evidencias'] or 0.0,
            promedios['puntaje_total'] or 0.0,
        ],
        'tiene_promedio': bool(filas_ranking),
    }

    meses_crono = sorted(asistencia_mensual, key=lambda item: item[0])
    asistencia_data = {
        'disponible': bool(meses_crono),
        'etiquetas': [mes for mes, _ in meses_crono],
        'asistio': [data['asistio'] for _, data in meses_crono],
        'tardanzas': [data['tardanzas'] for _, data in meses_crono],
        'justificadas': [data['justificadas'] for _, data in meses_crono],
        'faltas': [data['faltas'] for _, data in meses_crono],
    }

    tareas_data = {
        'disponible': bool(tareas_resumen.get('total')),
        'etiquetas': ['A tiempo', 'Con retraso', 'En corrección', 'Pendientes', 'Vencidas'],
        'valores': [
            tareas_resumen.get('a_tiempo', 0),
            tareas_resumen.get('retrasos', 0),
            tareas_resumen.get('correcciones', 0),
            tareas_resumen.get('pendientes', 0),
            tareas_resumen.get('vencidas', 0),
        ],
    }

    competencias_data = {
        'disponible': any(resumen_tipos[t]['total_raps'] > 0 for t in ('tecnica', 'transversal', 'ingles')),
        'etiquetas': ['Técnicas', 'Transversales', 'Inglés'],
        'porcentajes': [resumen_tipos[t]['pct_raps'] for t in ('tecnica', 'transversal', 'ingles')],
        'aprobados': [resumen_tipos[t]['aprobados_raps'] for t in ('tecnica', 'transversal', 'ingles')],
        'totales': [resumen_tipos[t]['total_raps'] for t in ('tecnica', 'transversal', 'ingles')],
    }

    return {
        'promedios_ficha': promedios,
        'curva': curva_data,
        'pilares': pilares_data,
        'asistencia': asistencia_data,
        'tareas': tareas_data,
        'competencias': competencias_data,
    }


def diagnostico_integral_aprendiz(
    stats_juicios: dict[str, Any],
    pct_asistencia: Optional[float],
    tareas_resumen: dict[str, Any],
    seguimiento_resumen: dict[str, Any],
    curva_rendimiento: dict[str, Any],
    faltas_injustificadas: int,
) -> dict[str, Any]:
    """Construye una lectura ejecutiva del riesgo y las prioridades del aprendiz."""
    hallazgos = []
    if seguimiento_resumen.get('alertas_rojas') or seguimiento_resumen.get('planes_vencidos'):
        hallazgos.append('Presenta alertas de prioridad alta o planes de mejoramiento vencidos.')
    if faltas_injustificadas >= 3 or (pct_asistencia is not None and pct_asistencia < 75):
        hallazgos.append(f'Asistencia en seguimiento ({faltas_injustificadas} faltas sin justificar).')
    if tareas_resumen.get('vencidas', 0) > 0 or tareas_resumen.get('correcciones', 0) > 0:
        hallazgos.append(
            f"Tiene {tareas_resumen.get('vencidas', 0)} tareas vencidas y "
            f"{tareas_resumen.get('correcciones', 0)} en corrección."
        )
    if stats_juicios.get('total', 0) > 0 and stats_juicios.get('pct_total', 0) < 60:
        hallazgos.append(f"Avance en RAPs por debajo del 60 % ({stats_juicios['pct_total']}%).")

    if seguimiento_resumen.get('alertas_rojas') or seguimiento_resumen.get('planes_vencidos') or (
        pct_asistencia is not None and pct_asistencia < 60
    ):
        nivel, estado_titulo = 'danger', 'Requiere intervención prioritaria'
    elif hallazgos or (curva_rendimiento.get('tiene_datos') and not curva_rendimiento.get('supera_meta')):
        nivel, estado_titulo = 'warning', 'Seguimiento preventivo activo'
    else:
        nivel, estado_titulo = 'success', 'Trayectoria formativa estable'

    if not hallazgos:
        hallazgos.append('Sin alertas críticas ni retrasos relevantes en los registros actuales.')

    return {
        'nivel': nivel,
        'titulo': estado_titulo,
        'hallazgos': hallazgos,
        'tendencia': curva_rendimiento.get('tendencia', 'estable'),
        'tendencia_icono': curva_rendimiento.get('tendencia_icono', '➡️'),
    }


def navegacion_aprendices_ficha(ficha_id: int, aprendiz_id: int) -> dict[str, Any]:
    """Lista ordenada de la ficha con acceso rápido al aprendiz anterior y siguiente."""
    lista = (
        Aprendiz.query
        .filter_by(ficha_id=ficha_id)
        .order_by(Aprendiz.apellidos.asc(), Aprendiz.nombre.asc(), Aprendiz.id.asc())
        .all()
    )
    indice = next((idx for idx, ap in enumerate(lista) if ap.id == aprendiz_id), None)
    anterior = lista[indice - 1] if indice is not None and indice > 0 else None
    siguiente = lista[indice + 1] if indice is not None and indice + 1 < len(lista) else None
    return {
        'lista': lista,
        'anterior': anterior,
        'siguiente': siguiente,
        'posicion': (indice + 1) if indice is not None else None,
        'total': len(lista),
    }


def grupos_del_aprendiz(ficha_id: int, aprendiz_id: int) -> list[dict[str, Any]]:
    """Obtiene los grupos de trabajo activos a los que pertenece el aprendiz."""
    grupos = (
        Grupo.query
        .join(GrupoAprendiz, GrupoAprendiz.grupo_id == Grupo.id)
        .options(joinedload(Grupo.aprendices))
        .filter(
            Grupo.ficha_id == ficha_id,
            Grupo.activo.is_(True),
            GrupoAprendiz.aprendiz_id == aprendiz_id,
        )
        .order_by(Grupo.nombre.asc())
        .all()
    )
    resultado = []
    for grupo in grupos:
        compas = [ap for ap in grupo.aprendices if ap.id != aprendiz_id]
        resultado.append({
            'grupo': grupo,
            'companeros': compas,
            'total_integrantes': len(grupo.aprendices),
        })
    return resultado


def tareas_completas_aprendiz(
    ficha_id: int,
    aprendiz: Aprendiz,
    tareas_visibles_lista: list[Any],
    ahora: Optional[datetime] = None,
) -> dict[str, Any]:
    """Reúne tareas individuales y grupales visibles con permisos de revisión del instructor."""
    ahora = ahora or datetime.utcnow()
    individuales = tareas_del_aprendiz(ficha_id, aprendiz.id, ahora=ahora, tareas=tareas_visibles_lista)
    for item in individuales:
        item['es_grupal'] = False
        item['grupo'] = None
        item['puede_gestionar'] = puede_gestionar_tarea(item['tarea'])

    ids_visibles = {t.id for t in tareas_visibles_lista}
    grupales_raw = obtener_trabajos_grupales(aprendiz, ahora=ahora)
    grupales = []
    for item in grupales_raw:
        if item['tarea'].id not in ids_visibles:
            continue
        grupales.append({
            **item,
            'es_grupal': True,
            'prorroga': None,
            'plan': None,
            'puede_gestionar': puede_gestionar_tarea(item['tarea']),
        })

    todas = individuales + grupales
    return {
        'individuales': individuales,
        'grupales': grupales,
        'todas': todas,
        'resumen': resumir_evidencias(individuales),
        'resumen_grupales': resumir_evidencias(grupales),
    }
