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


def _datos_reunion_defecto(hoy, datos_reunion: dict[str, Any] | None) -> dict[str, Any]:
    cfg = datos_reunion or {}
    return {
        'fecha_reunion': cfg.get('fecha_reunion') or hoy,
        'hora_inicio': str(cfg.get('hora_inicio') or '08:00').strip() or '08:00',
        'hora_fin': str(cfg.get('hora_fin') or '10:00').strip() or '10:00',
        'lugar_enlace': str(cfg.get('lugar_enlace') or 'Centro de Gestión Agroempresarial del Oriente — Subsede Vélez').strip(),
        'modalidad': str(cfg.get('modalidad') or 'Presencial').strip() or 'Presencial',
    }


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
    etiqueta_corte = corte.nombre if corte else f'Seguimiento al {fecha_es(fecha_reunion)}'

    lines = [
        '1. Revisión del avance cronológico y comparativo con la planeación pedagógica:',
        (
            f'   Reunido el equipo ejecutor el {fecha_es(fecha_reunion)}, de {hora_inicio} a {hora_fin}, '
            f'en {lugar_enlace} (modalidad {modalidad}), se realizó el seguimiento académico y operativo '
            f'correspondiente a {etiqueta_corte} de la ficha {ficha.codigo} ({ficha.nombre_programa}). '
            f'De acuerdo con el cronograma configurado, la ficha se encuentra en la fase «{periodo.get("fase_label", "Por definir")}», '
            f'con un avance en tiempo lectivo del {pct_tiempo}% y {periodo.get("dias_restantes_lectiva", "N/A")} '
            'días restantes de etapa lectiva.'
        ),
    ]
    if analisis_plan:
        res_p = analisis_plan['resumen']
        lines.append(
            f'   Al contrastar la ejecución frente a la planeación pedagógica vigente, se evidencia un avance real del '
            f'{res_p["avance_global"]}% frente a un avance esperado por horas del {res_p["avance_esperado"]}% '
            f'(brecha de {res_p["brecha_vs_esperado"]:+d} puntos porcentuales), con '
            f'{res_p["resultados_completos"]} de {res_p["resultados_planeados"]} resultados de aprendizaje completados.'
        )
    else:
        lines.append(
            '   No se registra una planeación pedagógica activa en el sistema para calcular el comparativo por horas.'
        )

    lines.append('2. Análisis de juicios evaluativos y competencias pendientes:')
    lines.append(
        f'   Según el reporte de juicios evaluativos cargado, la ficha presenta un {pct_raps}% de aprobación global '
        f'sobre {stats["resumen"].get("total_aprendices_con_juicios", 0)} aprendices con juicios registrados.'
    )
    peores = [c for c in stats.get('competencias_stats', []) if c.get('pendientes', 0) > 0][:8]
    if peores:
        lines.append('   A continuación se relacionan las competencias con resultados pendientes de aprobación:')
        for comp in peores:
            lines.append(
                f'   • {comp["nombre"]}: {comp["pct"]}% aprobado '
                f'({comp["aprobados"]}/{comp["total"]} juicios, {comp["pendientes"]} pendientes).'
            )
    else:
        lines.append('   No se registran competencias con juicios pendientes de aprobación a la fecha de corte.')

    lines.append('3. Seguimiento a aprendices, alertas tempranas, planes de mejoramiento y novedades:')
    resumen_estados = ', '.join(f'{k}: {v}' for k, v in sorted(estados.items())) if estados else 'Sin registros'
    lines.append(
        f'   La ficha cuenta con {len(aprendices)} aprendices registrados, de los cuales {en_formacion} permanecen '
        f'en formación activa (distribución por estado: {resumen_estados}).'
    )
    lines.append(
        f'   En materia de seguimiento y debido proceso, el sistema reporta {alertas_activas} alerta(s) temprana(s) activa(s), '
        f'{alertas_comite} caso(s) escalado(s) a comité de evaluación y seguimiento, '
        f'{planes_pendientes} plan(es) de mejoramiento pendiente(s) y {aplazamientos} aplazamiento(s) vigente(s).'
    )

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
    ]

    return {
        'titulo_reunion': (
            f'SEGUIMIENTO Y AVANCE DE FORMACIÓN ({etiqueta_corte}) — FICHA {ficha.codigo} '
            f'({ficha.nombre_programa})'
        ),
        'agenda': (
            '1. Revisión del avance cronológico de la formación frente a la planeación pedagógica vigente.\n'
            '2. Análisis del estado de los juicios evaluativos aprobados y competencias con resultados pendientes.\n'
            '3. Seguimiento a la población de aprendices, alertas tempranas, planes de mejoramiento y novedades académicas.'
        ),
        'objetivos': (
            f'1. Evaluar el avance académico y operativo de la ficha {ficha.codigo} ({ficha.nombre_programa}) '
            'frente a la línea de tiempo y la planeación pedagógica.\n'
            '2. Revisar las novedades académicas, alertas tempranas y planes de mejoramiento vigentes para definir acciones de mejora.'
        ),
        'desarrollo': '\n'.join(lines),
        'conclusiones': (
            f'1. En cumplimiento del primer objetivo, al corte del {fecha_es(fecha_reunion)}, la ficha {ficha.codigo} '
            f'presenta un {pct_raps}% de juicios evaluativos aprobados frente a un {pct_tiempo}% de tiempo lectivo '
            f'transcurrido, con {en_formacion} aprendices en formación activa.\n'
            f'2. En cumplimiento del segundo objetivo, el equipo ejecutor prioriza el registro oportuno de juicios en '
            f'SENA SOFIA Plus y el acompañamiento a los {planes_pendientes} plan(es) de mejoramiento pendiente(s) y '
            f'{alertas_activas} alerta(s) activa(s).\n'
            f'Siendo las {hora_fin} del {fecha_es(fecha_reunion)}, se da por terminada la reunión y se suscribe la presente acta.'
        ),
        'anexos_texto': 'Reporte de juicios evaluativos vigente y consolidado de seguimiento de aprendices.',
        'datos_especificos': {
            'periodo_label': etiqueta_corte,
            'modalidad': modalidad,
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


def prellenar_cierre(
    ficha,
    periodo,
    aprendices,
    instructores,
    hoy,
    datos_reunion: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Construye los campos prellenados para un acta de cierre de etapa lectiva."""
    reunion = _datos_reunion_defecto(hoy, datos_reunion)
    fecha_reunion = reunion['fecha_reunion']
    hora_inicio = reunion['hora_inicio']
    hora_fin = reunion['hora_fin']
    lugar_enlace = reunion['lugar_enlace']
    modalidad = reunion['modalidad']

    juicios = JuicioEvaluativo.query.filter_by(ficha_id=ficha.id).all()
    stats = analizar_juicios_ficha(juicios, aprendices)
    pendientes_por_ap = cargar_pendientes(ficha.id, [a.id for a in aprendices])
    etapas, novedades = cargar_datos_ficha(ficha.id)
    productiva_rem = analizar_productiva(ficha, aprendices, hoy, etapas, novedades)

    estados = Counter(etiqueta_estado(a.estado) for a in aprendices)
    activos = [a for a in aprendices if a.en_formacion]
    sin_pendientes = [a for a in activos if pendientes_por_ap.get(a.id, 0) == 0]
    con_pendientes = [a for a in activos if pendientes_por_ap.get(a.id, 0) > 0]
    con_novedad = [a for a in aprendices if not a.en_formacion]

    lines = [
        '1. Verificación del reporte oficial de juicios evaluativos y periodo lectivo:',
        (
            f'   Reunido el equipo ejecutor el {fecha_es(fecha_reunion)}, de {hora_inicio} a {hora_fin}, '
            f'en {lugar_enlace} (modalidad {modalidad}), se descargó y verificó el reporte oficial de juicios '
            f'evaluativos desde SENA SOFIA Plus para la ficha {ficha.codigo} ({ficha.nombre_programa}). '
            f'El periodo lectivo comprende del {fecha_es(periodo.get("inicio_lectiva"))} al '
            f'{fecha_es(periodo.get("fin_lectiva"))}, con fecha de finalización total de la ficha el '
            f'{fecha_es(ficha.fecha_fin)}, registrando una aprobación global de juicios del '
            f'{stats.get("pct_global", 0)}% en aprendices en formación.'
        ),
        '2. Consolidado de competencias desarrolladas:',
    ]

    comps = stats.get('competencias_stats', [])
    if comps:
        lines.append(f'   Se verificaron las {len(comps)} competencias registradas en el reporte de juicios evaluativos:')
        for comp in comps:
            lines.append(
                f'   • {comp["nombre"]}: {comp["aprobados"]}/{comp["total"]} juicios aprobados ({comp["pct"]}%).'
            )
    else:
        lines.append('   No se encontraron competencias con juicios cargados en el sistema a la fecha del cierre.')

    resumen_estados = ', '.join(f'{k}: {v}' for k, v in sorted(estados.items())) if estados else 'Sin registros'
    lines.append('3. Estado final de aprendices, novedades académicas y etapa productiva:')
    lines.append(
        f'   De los {len(aprendices)} aprendices registrados en la ficha ({resumen_estados}), '
        'se consolida el estado en tres grupos:'
    )
    lines.append(f'   • Aprendices en formación sin RAPs pendientes ({len(sin_pendientes)}):')
    if sin_pendientes:
        for a in sin_pendientes:
            lines.append(f'     - {a.nombre_completo} — CC/TI {a.documento} ({etiqueta_estado(a.estado)}) [Sin RAPs pendientes]')
    else:
        lines.append('     - Ningún aprendiz cumple esta condición a la fecha de corte.')

    lines.append(f'   • Aprendices en formación con RAPs pendientes por evaluar ({len(con_pendientes)}):')
    if con_pendientes:
        for a in con_pendientes:
            pend = pendientes_por_ap.get(a.id, 0)
            lines.append(f'     - {a.nombre_completo} — CC/TI {a.documento} ({etiqueta_estado(a.estado)}) [Pendientes: {pend} RAP(s)]')
    else:
        lines.append('     - Ningún aprendiz activo registra RAPs pendientes.')

    lines.append(f'   • Aprendices con novedad académica, retiro, cancelación o traslado ({len(con_novedad)}):')
    if con_novedad:
        for a in con_novedad:
            lines.append(f'     - {a.nombre_completo} — CC/TI {a.documento} ({etiqueta_estado(a.estado)})')
    else:
        lines.append('     - No se registran aprendices con novedades de retiro, cancelación o traslado.')

    if productiva_rem:
        lines.append(f'   • Observaciones y remisiones de etapa productiva detectadas ({len(productiva_rem)}):')
        for r in productiva_rem[:15]:
            lines.append(f'     - {r["nombre"]} ({r["documento"]}): {r["motivo"]}')

    compromisos = [
        {
            'actividad': 'Informar a la Coordinación Académica las novedades encontradas respecto a juicios evaluativos, aprendices pendientes y remisiones a etapa productiva.',
            'fecha': fecha_es(fecha_reunion),
            'responsable': ficha.instructor.nombre if ficha.instructor else 'Instructor responsable',
            'firma_texto': '',
            'firma_imagen_ruta': '',
        },
        {
            'actividad': 'Entregar el acta diligenciada y firmada y cargarla en el repositorio dispuesto por el centro de formación.',
            'fecha': fecha_es(fecha_reunion),
            'responsable': 'Equipo Ejecutor',
            'firma_texto': '',
            'firma_imagen_ruta': '',
        },
    ]

    conclusiones = [
        (
            f'1. En cumplimiento del primer objetivo, se verificó el desarrollo del periodo lectivo de la ficha '
            f'{ficha.codigo} y el estado de los juicios evaluativos en SENA SOFIA Plus, con una aprobación global '
            f'del {stats.get("pct_global", 0)}%.'
        ),
        (
            f'2. En cumplimiento del segundo objetivo, se validó el estado de los {len(aprendices)} aprendices '
            f'registrados: {len(sin_pendientes)} sin RAPs pendientes, {len(con_pendientes)} con resultados '
            f'pendientes por evaluar y {len(con_novedad)} con novedades de retiro, cancelación o traslado.'
        ),
        (
            '3. En cumplimiento del tercer objetivo, se acuerda remitir el presente consolidado y sus soportes a '
            'Coordinación Académica para el seguimiento de novedades y etapa productiva.'
        ),
        f'Siendo las {hora_fin} del {fecha_es(fecha_reunion)}, se da por terminada la reunión y se suscribe la presente acta.',
    ]

    return {
        'titulo_reunion': f'CIERRE DE FICHA {ficha.codigo} — ETAPA LECTIVA ({ficha.nombre_programa})',
        'agenda': (
            '1. Verificación del reporte oficial de juicios evaluativos en SENA SOFIA Plus y del cumplimiento frente al periodo lectivo.\n'
            '2. Revisión del consolidado de competencias desarrolladas y resultados de aprendizaje evaluados.\n'
            '3. Verificación del estado final de los aprendices, novedades académicas y remisiones a etapa productiva para informe a Coordinación Académica.'
        ),
        'objetivos': (
            f'1. Verificar el cumplimiento del desarrollo formativo de la ficha {ficha.codigo} frente al periodo lectivo establecido.\n'
            '2. Validar el estado académico de los aprendices y sus juicios evaluativos según el listado oficial de SENA SOFIA Plus.\n'
            '3. Consolidar las novedades académicas y remisiones de etapa productiva para su reporte formal ante Coordinación Académica.'
        ),
        'desarrollo': '\n'.join(lines),
        'conclusiones': '\n'.join(conclusiones),
        'anexos_texto': 'Reporte oficial de juicios evaluativos descargado de SENA SOFIA Plus y listado final de aprendices.',
        'datos_especificos': {
            'modalidad': modalidad,
            'pct_global': stats.get('pct_global', 0),
            'total_aprendices': len(aprendices),
            'aprendices_activos': len(activos),
            'aprendices_sin_pendientes': len(sin_pendientes),
            'aprendices_con_pendientes': len(con_pendientes),
            'compromisos': compromisos,
            'asistentes': asistentes_base(instructores),
            'anexos_imagenes': [],
        },
    }
