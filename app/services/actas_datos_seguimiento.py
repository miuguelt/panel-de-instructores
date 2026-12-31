"""Prellenado automático de actas de avance y cierre de ficha."""

from __future__ import annotations

from typing import Any

from app.models.alertas import Alerta, PlanMejoramiento
from app.models.aprendiz import ESTADOS_EN_FORMACION
from app.models.archivo_ficha import (
    ArchivoFichaVersion,
    TIPO_PLANEACION,
    TIPO_PROGRAMA,
    TIPO_REPORTE_JUICIOS,
)
from app.models.juicio import JuicioEvaluativo
from app.services.actas_aprendices import agrupar_por_estado, resumen_por_estado
from app.services.actas_consultas import (
    asistentes_base,
    construir_tabla_competencias,
    construir_tabla_fases,
    fecha_es,
)
from app.services.actas_datos_cierre import _datos_reunion_defecto, prellenar_cierre
from app.services.actas_redaccion import concordar, pluralizar
from app.services.analisis_juicios_ficha import analizar_juicios_ficha
from app.services.analisis_planeacion import construir_analisis
from app.services.cierre_lectivo import cargar_pendientes
from app.services.novedades import aplazamiento_vigente, cargar_datos_ficha


def _observacion_avance(pendientes_por_ap: dict[int, int]):
    """Observación de seguimiento por aprendiz: RAPs pendientes o al día."""
    def _obs(aprendiz) -> str:
        if not aprendiz.en_formacion:
            return 'Sin seguimiento académico activo por su estado.'
        pend = pendientes_por_ap.get(aprendiz.id, 0)
        if pend:
            return f'{pluralizar(pend, "RAP pendiente", "RAPs pendientes")} por evaluar.'
        return 'Al día con los RAPs registrados.'
    return _obs


def prellenar_avance(
    ficha,
    periodo,
    aprendices,
    instructores,
    hoy,
    corte=None,
    datos_reunion: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Construye los campos prellenados para un acta de seguimiento y avance."""
    reunion = _datos_reunion_defecto(hoy, datos_reunion)
    fecha_reunion = reunion['fecha_reunion']
    hora_inicio = reunion['hora_inicio']
    hora_fin = reunion['hora_fin']
    lugar_enlace = reunion['lugar_enlace']
    modalidad = reunion['modalidad']

    cfg = datos_reunion or {}
    codigo_proyecto = str(cfg.get('codigo_proyecto') or getattr(ficha, 'codigo_programa', '') or '').strip()
    materiales_disponibles = str(cfg.get('materiales_disponibles') or 'Sí').strip() or 'Sí'
    ambientes_equipos = str(
        cfg.get('ambientes_equipos')
        or (
            'Ambiente de formación dotado con sillas individuales, equipos de cómputo, conectividad, '
            'tablero, televisor y acceso a biblioteca para desarrollar los resultados de aprendizaje '
            'específicos, transversales y básicos del programa.'
        )
    ).strip()

    juicios = JuicioEvaluativo.query.filter_by(ficha_id=ficha.id).all()
    stats = analizar_juicios_ficha(juicios, aprendices)
    version_plan = ArchivoFichaVersion.obtener_version_activa(ficha.id, TIPO_PLANEACION)
    version_prog = ArchivoFichaVersion.obtener_version_activa(ficha.id, TIPO_PROGRAMA)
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

    tabla_fases = construir_tabla_fases(ficha, periodo, version_plan=version_plan)
    tabla_competencias = construir_tabla_competencias(
        juicios,
        aprendices,
        version_plan=version_plan,
        version_prog=version_prog,
    )

    _, novedades = cargar_datos_ficha(ficha.id)
    alertas_activas = Alerta.query.filter_by(ficha_id=ficha.id, estado='activa').count()
    alertas_comite = Alerta.query.filter_by(ficha_id=ficha.id, estado='escalada_comite').count()
    from app.services.planes_estrategia import es_plan_abierto
    planes_pendientes = sum(
        1 for p in PlanMejoramiento.query.filter_by(ficha_id=ficha.id).all()
        if es_plan_abierto(p)
    )
    aplazamientos = sum(1 for lista in novedades.values() if aplazamiento_vigente(lista, hoy))

    en_formacion = sum(1 for a in aprendices if a.estado in ESTADOS_EN_FORMACION and a.activo)
    pendientes_por_ap = cargar_pendientes(ficha.id, [a.id for a in aprendices])
    aprendices_por_estado = agrupar_por_estado(aprendices, _observacion_avance(pendientes_por_ap))
    resumen_estados = resumen_por_estado(aprendices_por_estado)

    pct_tiempo = periodo.get('porcentaje', 0) if periodo.get('configurado') else 0
    pct_raps = stats.get('pct_global', 0)
    etiqueta_corte = corte.nombre if corte else f'Seguimiento al {fecha_es(fecha_reunion)}'
    dias_rest = periodo.get('dias_restantes_lectiva', 'N/A')
    dias_txt = pluralizar(dias_rest, 'día restante', 'días restantes') if isinstance(dias_rest, int) else f'{dias_rest} días restantes'

    lines = [
        '1. Revisión del avance cronológico del programa de formación y equipo ejecutor:',
        (
            f'Reunido el equipo ejecutor el {fecha_es(fecha_reunion)}, de {hora_inicio} a {hora_fin}, '
            f'en {lugar_enlace} (modalidad {modalidad}), se realizó el seguimiento académico y operativo '
            f'correspondiente a {etiqueta_corte} de la ficha {ficha.codigo} ({ficha.nombre_programa}). '
            f'El periodo lectivo abarca del {fecha_es(periodo.get("inicio_lectiva"))} al '
            f'{fecha_es(periodo.get("fin_lectiva"))}, encontrándose en la fase '
            f'«{periodo.get("fase_label", "Por definir")}» con un avance en tiempo del {pct_tiempo}% '
            f'y {dias_txt} de etapa lectiva.'
        ),
    ]
    if analisis_plan:
        res_p = analisis_plan['resumen']
        brecha = res_p['brecha_vs_esperado']
        lines.append(
            f'• Comparativo con planeación pedagógica: avance real del {res_p["avance_global"]}% frente a un '
            f'avance esperado por horas del {res_p["avance_esperado"]}% (brecha de {brecha:+d} '
            f'{concordar(abs(brecha), "punto porcentual", "puntos porcentuales")}), con '
            f'{res_p["resultados_completos"]} de {pluralizar(res_p["resultados_planeados"], "resultado de aprendizaje completado", "resultados de aprendizaje completados")}.'
        )
        detalle_plan = (
            f'Esperado: {res_p["avance_esperado"]}% · Brecha: {brecha:+d} pp · '
            f'{res_p["resultados_completos"]}/{res_p["resultados_planeados"]} RAPs'
        )
        valor_plan = f'{res_p["avance_global"]}%'
    else:
        lines.append(
            '• Comparativo con planeación pedagógica: aún no se registra una planeación pedagógica activa en el sistema '
            'para calcular la brecha por horas.'
        )
        valor_plan = 'Sin planeación'
        detalle_plan = 'No hay planeación pedagógica activa para calcular brecha por horas.'

    lines.append('1.1 Grupo de instructores vinculado al programa:')
    if instructores:
        for inst in instructores:
            lines.append(f'  - {inst["nombre"]} — {inst["rol"]}')
    else:
        lines.append('  - Equipo ejecutor pendiente por asignar en el sistema.')

    lines.append('2. Aprendices matriculados a la fecha y seguimiento de novedades:')
    lines.append(
        f'• Población total registrada: {pluralizar(len(aprendices), "aprendiz", "aprendices")}, de los cuales '
        f'{en_formacion} {concordar(en_formacion, "permanece", "permanecen")} en formación activa.'
    )
    if aprendices_por_estado:
        lines.append(
            '• El resumen por estado y el listado de aprendices agrupado por estado se presentan en las tablas adjuntas.'
        )
    lines.append(
        '• Alertas y debido proceso: '
        f'{pluralizar(alertas_activas, "alerta temprana activa", "alertas tempranas activas")}, '
        f'{pluralizar(alertas_comite, "caso escalado a comité de evaluación y seguimiento", "casos escalados a comité de evaluación y seguimiento")}, '
        f'{pluralizar(planes_pendientes, "plan de mejoramiento pendiente", "planes de mejoramiento pendientes")} y '
        f'{pluralizar(aplazamientos, "aplazamiento vigente", "aplazamientos vigentes")}.'
    )

    lines.append('3. Disponibilidad de ambientes, equipos, modalidad y materiales de formación:')
    lines.append(f'• Modalidad de formación: {modalidad}, desarrollada en {lugar_enlace}.')
    lines.append(f'• Ambientes y equipos disponibles: {ambientes_equipos}')
    cod_txt = codigo_proyecto or 'Por definir'
    lines.append(
        f'• Materiales de formación (código proyecto SENA SOFIA Plus: {cod_txt}): '
        f'disponibilidad reportada — {materiales_disponibles}.'
    )

    lines.append('4. Análisis de juicios evaluativos y detalle de competencias:')
    total_con_juicios = stats['resumen'].get('total_aprendices_con_juicios', 0)
    lines.append(
        f'• Aprobación global de juicios evaluativos: {pct_raps}% sobre '
        f'{pluralizar(total_con_juicios, "aprendiz con juicios registrados", "aprendices con juicios registrados")}.'
    )
    comps_eval = sum(1 for c in tabla_competencias if int(c.get('evaluados') or 0) > 0)
    comps_pend = len(tabla_competencias) - comps_eval
    lines.append(
        f'• Consolidado por competencia: {pluralizar(len(tabla_competencias), "competencia analizada", "competencias analizadas")} '
        f'({comps_eval} con evaluación registrada y {pluralizar(comps_pend, "pendiente por iniciar o evaluar", "pendientes por iniciar o evaluar")}). '
        'El cronograma por fases y el detalle por competencia se presentan a continuación.'
    )

    resumen_indicadores = [
        {
            'indicador': 'Avance en tiempo lectivo',
            'valor': f'{pct_tiempo}%',
            'detalle': f'Fase «{periodo.get("fase_label", "Por definir")}» · {dias_txt}',
        },
        {
            'indicador': 'Juicios evaluativos aprobados',
            'valor': f'{pct_raps}%',
            'detalle': (
                f'{pluralizar(total_con_juicios, "aprendiz con juicios", "aprendices con juicios")} · '
                f'{comps_eval}/{len(tabla_competencias)} competencias evaluadas'
            ),
        },
        {
            'indicador': 'Planeación pedagógica',
            'valor': valor_plan,
            'detalle': detalle_plan,
        },
        {
            'indicador': 'Población y alertas',
            'valor': f'{en_formacion}/{len(aprendices)} activos',
            'detalle': (
                f'{pluralizar(alertas_activas, "alerta activa", "alertas activas")} · '
                f'{pluralizar(planes_pendientes, "plan pendiente", "planes pendientes")} · '
                f'{alertas_comite} en comité'
            ),
        },
    ]

    compromisos = [
        {
            'actividad': 'Actualizar la evaluación y el registro de juicios pendientes en SENA SOFIA Plus para los resultados ejecutados.',
            'fecha': fecha_es(fecha_reunion),
            'responsable': 'Equipo Ejecutor',
            'firma_texto': '',
            'firma_imagen_ruta': '',
        },
        {
            'actividad': 'Realizar seguimiento documentado a los aprendices con alertas tempranas o planes de mejoramiento vigentes.',
            'fecha': fecha_es(fecha_reunion),
            'responsable': ficha.instructor.nombre if ficha.instructor else 'Instructor responsable',
            'firma_texto': '',
            'firma_imagen_ruta': '',
        },
        {
            'actividad': 'Cargar el acta diligenciada, sus soportes y evidencias en el repositorio dispuesto por la Coordinación Académica.',
            'fecha': fecha_es(fecha_reunion),
            'responsable': 'Equipo Ejecutor',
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
            '1. Revisión del avance cronológico y comparativo frente a la planeación pedagógica vigente.\n'
            '2. Verificación de aprendices matriculados, novedades académicas, alertas tempranas y planes de mejoramiento.\n'
            '3. Validación de modalidad, disponibilidad de ambientes, equipos y materiales de formación.\n'
            '4. Revisión de fases del proyecto formativo y detalle de competencias y resultados de aprendizaje (RAPs).'
        ),
        'objetivos': (
            f'1. Evaluar el avance académico, operativo y de competencias de la ficha {ficha.codigo} ({ficha.nombre_programa}) '
            'frente a la línea de tiempo y la planeación pedagógica.\n'
            '2. Verificar las condiciones locativas, materiales de formación, novedades académicas y compromisos de mejora.'
        ),
        'desarrollo': '\n'.join(lines),
        'conclusiones': (
            f'1. Al corte del {fecha_es(fecha_reunion)}, la ficha {ficha.codigo} alcanza un {pct_raps}% de juicios '
            f'evaluativos aprobados frente a un {pct_tiempo}% de tiempo lectivo transcurrido, manteniendo '
            f'{pluralizar(en_formacion, "aprendiz en formación activa", "aprendices en formación activa")} de '
            f'{pluralizar(len(aprendices), "matriculado", "matriculados")}.\n'
            f'2. Verificadas las condiciones de modalidad ({modalidad}), materiales ({materiales_disponibles}) y '
            f'ambientes de formación, se prioriza el registro oportuno de juicios en SENA SOFIA Plus y el '
            f'acompañamiento a {pluralizar(planes_pendientes, "plan de mejoramiento pendiente", "planes de mejoramiento pendientes")} '
            f'y {pluralizar(alertas_activas, "alerta activa", "alertas activas")}.\n'
            f'Siendo las {hora_fin} del {fecha_es(fecha_reunion)}, se da por terminada la reunión y se suscribe la presente acta.'
        ),
        'anexos_texto': 'Reporte oficial de juicios evaluativos, consolidado de seguimiento de aprendices y planeación pedagógica vigente.',
        'datos_especificos': {
            'plantilla_modelo_version': 4,
            'docx_layout_version': 3,
            'periodo_label': etiqueta_corte,
            'codigo_proyecto': codigo_proyecto,
            'modalidad': modalidad,
            'materiales_disponibles': materiales_disponibles,
            'ambientes_equipos': ambientes_equipos,
            'pct_tiempo': pct_tiempo,
            'pct_raps': pct_raps,
            'alertas_activas': alertas_activas,
            'alertas_comite': alertas_comite,
            'planes_pendientes': planes_pendientes,
            'resumen_indicadores': resumen_indicadores,
            'tabla_fases': tabla_fases,
            'tabla_competencias': tabla_competencias,
            'resumen_estados': resumen_estados,
            'aprendices_por_estado': aprendices_por_estado,
            'compromisos': compromisos,
            'asistentes': asistentes_base(instructores),
            'anexos_imagenes': [],
        },
    }


__all__ = ['prellenar_avance', 'prellenar_cierre']
