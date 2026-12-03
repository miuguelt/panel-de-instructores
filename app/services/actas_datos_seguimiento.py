"""Prellenado automático de actas de avance y cierre de ficha."""

from __future__ import annotations

from collections import Counter
from typing import Any

from app.models.alertas import Alerta, PlanMejoramiento
from app.models.aprendiz import ESTADOS_EN_FORMACION, etiqueta_estado
from app.models.archivo_ficha import (
    ArchivoFichaVersion,
    TIPO_PLANEACION,
    TIPO_REPORTE_JUICIOS,
)
from app.models.juicio import JuicioEvaluativo
from app.services.actas_consultas import asistentes_base, fecha_es
from app.services.analisis_juicios_ficha import analizar_juicios_ficha
from app.services.analisis_planeacion import construir_analisis
from app.services.cierre_lectivo import cargar_pendientes
from app.services.comite_productiva import analizar_ficha as analizar_productiva
from app.services.novedades import aplazamiento_vigente, cargar_datos_ficha


def prellenar_avance(ficha, periodo, aprendices, instructores, hoy, corte=None) -> dict[str, Any]:
    """Construye los campos prellenados para un acta de seguimiento y avance."""
    juicios = JuicioEvaluativo.query.filter_by(ficha_id=ficha.id).all()
    stats = analizar_juicios_ficha(juicios, aprendices)
    version_plan = ArchivoFichaVersion.obtener_version_activa(ficha.id, TIPO_PLANEACION)
    version_rep = ArchivoFichaVersion.obtener_version_activa(ficha.id, TIPO_REPORTE_JUICIOS)
    analisis_plan = (
        construir_analisis(
            ficha,
            version_plan.contenido_extraido_json,
            version_planeacion=version_plan,
            version_reporte=version_rep,
            hoy=hoy,
        )
        if version_plan and isinstance(version_plan.contenido_extraido_json, dict)
        else None
    )

    _, novedades = cargar_datos_ficha(ficha.id)
    alertas_activas = Alerta.query.filter_by(ficha_id=ficha.id, estado='activa').count()
    alertas_comite = Alerta.query.filter_by(ficha_id=ficha.id, estado='escalada_comite').count()
    planes_pendientes = PlanMejoramiento.query.filter_by(ficha_id=ficha.id, estado='pendiente').count()
    aplazamientos = sum(1 for lista in novedades.values() if aplazamiento_vigente(lista, hoy))

    estados = Counter(etiqueta_estado(a.estado) for a in aprendices)
    en_formacion = sum(1 for a in aprendices if a.estado in ESTADOS_EN_FORMACION)

    pct_tiempo = periodo.get('porcentaje', 0) if periodo.get('configurado') else 0
    pct_raps = stats.get('pct_global', 0)
    etiqueta_corte = corte.nombre if corte else f'Seguimiento al {fecha_es(hoy)}'

    lines = [
        f'1. Seguimiento académico y operativo de la ficha {ficha.codigo} ({ficha.nombre_programa}) — {etiqueta_corte}.',
        f'   - Fase actual del cronograma: {periodo.get("fase_label", "Por definir")} '
        f'(avance en tiempo lectivo: {pct_tiempo}% | días restantes etapa lectiva: {periodo.get("dias_restantes_lectiva", "N/A")}).',
        f'   - Avance global de juicios evaluativos aprobados: {pct_raps}% '
        f'({stats["resumen"].get("total_aprendices_con_juicios", 0)} aprendices con juicios cargados).',
    ]
    if analisis_plan:
        res_p = analisis_plan['resumen']
        lines.append(
            f'   - Comparativo con planeación pedagógica: avance real {res_p["avance_global"]}% vs '
            f'esperado por horas {res_p["avance_esperado"]}% (brecha: {res_p["brecha_vs_esperado"]:+d} pts; '
            f'{res_p["resultados_completos"]}/{res_p["resultados_planeados"]} resultados completados).'
        )
    lines.append('2. Estado actual de aprendices en la ficha:')
    lines.append(f'   - Total registrados: {len(aprendices)} | En formación activa: {en_formacion}.')
    if estados:
        resumen_estados = ', '.join(f'{k}: {v}' for k, v in sorted(estados.items()))
        lines.append(f'   - Distribución por estado: {resumen_estados}.')

    lines.append(
        f'3. Novedades, seguimiento y debido proceso: {alertas_activas} alertas activas, '
        f'{alertas_comite} casos escalados a comité, {planes_pendientes} planes de mejoramiento pendientes y '
        f'{aplazamientos} aplazamientos vigentes.'
    )

    peores = [c for c in stats.get('competencias_stats', []) if c.get('pendientes', 0) > 0][:8]
    if peores:
        lines.append('4. Competencias con resultados pendientes de aprobación:')
        for comp in peores:
            lines.append(
                f'   • {comp["nombre"]}: {comp["pct"]}% aprobado '
                f'({comp["aprobados"]}/{comp["total"]} juicios, {comp["pendientes"]} pendientes).'
            )

    compromisos = [
        {
            'actividad': 'Actualizar evaluación y registro de juicios pendientes en SOFIA Plus para resultados ejecutados.',
            'fecha': fecha_es(hoy),
            'responsable': 'Equipo Ejecutor',
            'firma_texto': '',
            'firma_imagen_ruta': '',
        },
        {
            'actividad': 'Realizar seguimiento a aprendices con alertas tempranas o planes de mejoramiento vigentes.',
            'fecha': fecha_es(hoy),
            'responsable': ficha.instructor.nombre if ficha.instructor else 'Instructor responsable',
            'firma_texto': '',
            'firma_imagen_ruta': '',
        },
    ]

    return {
        'titulo_reunion': (
            f'SEGUIMIENTO Y AVANCE DE FORMACIÓN ({etiqueta_corte}) — FICHA {ficha.codigo} '
            f'({ficha.nombre_programa})'
        ),
        'agenda': (
            '1. Revisión del avance frente al cronograma y planeación pedagógica.\n'
            '2. Análisis de juicios evaluativos y competencias pendientes.\n'
            '3. Revisión de asistencia, planes de mejoramiento, novedades y casos en riesgo.'
        ),
        'objetivos': (
            f'1. Evaluar el avance académico y operativo de la ficha {ficha.codigo} frente a la línea de tiempo.\n'
            '2. Establecer acciones de mejora y compromisos frente a resultados pendientes y novedades de aprendices.'
        ),
        'desarrollo': '\n'.join(lines),
        'conclusiones': (
            f'Al corte del {fecha_es(hoy)}, la ficha {ficha.codigo} presenta un {pct_raps}% de juicios evaluativos '
            f'aprobados frente a un {pct_tiempo}% de tiempo lectivo transcurrido, con {en_formacion} aprendices activos y '
            f'{planes_pendientes} planes de mejoramiento en seguimiento.'
        ),
        'anexos_texto': 'Reporte de juicios evaluativos vigente y consolidado de seguimiento de aprendices.',
        'datos_especificos': {
            'periodo_label': etiqueta_corte,
            'pct_tiempo': pct_tiempo,
            'pct_raps': pct_raps,
            'alertas_activas': alertas_activas,
            'alertas_comite': alertas_comite,
            'planes_pendientes': planes_pendientes,
            'compromisos': compromisos,
            'asistentes': asistentes_base(instructores),
            'anexos_imagenes': [],
        },
    }


def prellenar_cierre(ficha, periodo, aprendices, instructores, hoy) -> dict[str, Any]:
    """Construye los campos prellenados para un acta de cierre de etapa lectiva."""
    juicios = JuicioEvaluativo.query.filter_by(ficha_id=ficha.id).all()
    stats = analizar_juicios_ficha(juicios, aprendices)
    pendientes_por_ap = cargar_pendientes(ficha.id, [a.id for a in aprendices])
    etapas, novedades = cargar_datos_ficha(ficha.id)
    productiva_rem = analizar_productiva(ficha, aprendices, hoy, etapas, novedades)

    estados = Counter(etiqueta_estado(a.estado) for a in aprendices)
    activos = [a for a in aprendices if a.en_formacion]
    con_novedad = [a for a in aprendices if not a.en_formacion]
    con_pendientes = [a for a in activos if pendientes_por_ap.get(a.id, 0) > 0]

    lines = [
        '1. Se descarga y verifica el reporte oficial de juicios evaluativos desde SENA SOFIA Plus.',
        f'2. Consolidado de resultados de aprendizaje evaluados en la ficha {ficha.codigo} ({ficha.nombre_programa}):',
        f'   - Aprobación global de juicios en aprendices en formación: {stats.get("pct_global", 0)}%.',
        f'   - Periodo lectivo: {fecha_es(periodo.get("inicio_lectiva"))} al {fecha_es(periodo.get("fin_lectiva"))} | '
        f'Fin total ficha: {fecha_es(ficha.fecha_fin)}.',
    ]

    comps = stats.get('competencias_stats', [])
    if comps:
        lines.append(f'   - Competencias registradas ({len(comps)}):')
        for comp in comps:
            lines.append(
                f'     • {comp["nombre"]}: {comp["aprobados"]}/{comp["total"]} aprobados ({comp["pct"]}%).'
            )

    lines.append(
        f'3. Estado de aprendices según listado oficial ({len(aprendices)} totales — '
        + ', '.join(f'{k}: {v}' for k, v in sorted(estados.items()))
        + '):'
    )
    if activos:
        lines.append(f'   - Aprendices que culminan / continúan a etapa productiva o certificación ({len(activos)}):')
        for a in activos:
            pend = pendientes_por_ap.get(a.id, 0)
            nota_p = f' [Pendientes: {pend} RAP(s)]' if pend else ' [Sin RAPs pendientes]'
            lines.append(f'     • {a.nombre_completo} — CC/TI {a.documento} ({etiqueta_estado(a.estado)}){nota_p}')
    if con_novedad:
        lines.append(f'   - Aprendices con novedad académica o retiro/cancelación ({len(con_novedad)}):')
        for a in con_novedad:
            lines.append(f'     • {a.nombre_completo} — CC/TI {a.documento} ({etiqueta_estado(a.estado)})')
    if productiva_rem:
        lines.append(f'4. Observaciones de etapa productiva y remisiones detectadas ({len(productiva_rem)}):')
        for r in productiva_rem[:15]:
            lines.append(f'   • {r["nombre"]} ({r["documento"]}): {r["motivo"]}')

    compromisos = [
        {
            'actividad': 'Informar a la Coordinación Académica las novedades encontradas respecto a juicios evaluativos y aprendices.',
            'fecha': fecha_es(hoy),
            'responsable': ficha.instructor.nombre if ficha.instructor else 'Instructor responsable',
            'firma_texto': '',
            'firma_imagen_ruta': '',
        },
        {
            'actividad': 'Entregar el acta diligenciada, firmada y cargarla en el repositorio dispuesto por el centro de formación.',
            'fecha': fecha_es(hoy),
            'responsable': 'Equipo Ejecutor',
            'firma_texto': '',
            'firma_imagen_ruta': '',
        },
    ]

    conclusiones = [
        f'1. Se verificó la malla curricular y el estado de los juicios evaluativos registrados en SOFIA Plus '
        f'para la ficha {ficha.codigo}, con un avance global de aprobación del {stats.get("pct_global", 0)}%.',
        f'2. Se consolidó el estado de los {len(aprendices)} aprendices registrados ({len(activos)} activos/en formación, '
        f'{len(con_pendientes)} con resultados pendientes por evaluar y {len(con_novedad)} con novedades de retiro/cancelación/traslado).',
    ]

    return {
        'titulo_reunion': f'CIERRE DE FICHA ({ficha.codigo}) — {ficha.nombre_programa}',
        'agenda': (
            '1. Verificación de juicios evaluativos en SENA SOFIA Plus.\n'
            '2. Revisión del estado de la ficha frente a la línea de tiempo y planeación pedagógica.\n'
            '3. Consolidado de novedades académicas, aprendices en etapa productiva y compromisos de cierre.'
        ),
        'objetivos': (
            '1. Verificar que el desarrollo de la formación cumpla con la línea de tiempo y la planeación pedagógica.\n'
            '2. Verificar el estado de los aprendices según listado oficial de SOFIA Plus y novedades académicas.\n'
            '3. Informar a la coordinación académica las novedades y estado de cierre de la ficha.'
        ),
        'desarrollo': '\n'.join(lines),
        'conclusiones': '\n'.join(conclusiones),
        'anexos_texto': 'Reporte oficial de juicios evaluativos descargado de SOFIA Plus y listado final de aprendices.',
        'datos_especificos': {
            'pct_global': stats.get('pct_global', 0),
            'total_aprendices': len(aprendices),
            'aprendices_activos': len(activos),
            'aprendices_con_pendientes': len(con_pendientes),
            'compromisos': compromisos,
            'asistentes': asistentes_base(instructores),
            'anexos_imagenes': [],
        },
    }
