"""Prellenado automático de actas de cierre de etapa lectiva."""

from __future__ import annotations

from collections import Counter
from typing import Any

from app.models.aprendiz import etiqueta_estado
from app.models.archivo_ficha import (
    ArchivoFichaVersion,
    TIPO_PLANEACION,
    TIPO_PROGRAMA,
)
from app.models.juicio import JuicioEvaluativo
from app.services.actas_consultas import (
    asistentes_base,
    construir_tabla_competencias,
    fecha_es,
)
from app.services.actas_redaccion import concordar, pluralizar
from app.services.analisis_juicios_ficha import analizar_juicios_ficha
from app.services.cierre_lectivo import cargar_pendientes
from app.services.comite_productiva import analizar_ficha as analizar_productiva
from app.services.novedades import cargar_datos_ficha


def _datos_reunion_defecto(hoy, datos_reunion: dict[str, Any] | None) -> dict[str, Any]:
    cfg = datos_reunion or {}
    return {
        'fecha_reunion': cfg.get('fecha_reunion') or hoy,
        'hora_inicio': str(cfg.get('hora_inicio') or '08:00').strip() or '08:00',
        'hora_fin': str(cfg.get('hora_fin') or '10:00').strip() or '10:00',
        'lugar_enlace': str(
            cfg.get('lugar_enlace') or 'Centro de Gestión Agroempresarial del Oriente — Subsede Vélez'
        ).strip(),
        'modalidad': str(cfg.get('modalidad') or 'Presencial').strip() or 'Presencial',
    }


def _construir_tabla_aprendices_cierre(
    sin_pendientes: list,
    con_pendientes: list,
    con_novedad: list,
    pendientes_por_ap: dict[int, int],
) -> list[dict[str, str]]:
    """Arma las filas consolidadas del estado final de aprendices en tres grupos ordenados."""
    filas: list[dict[str, str]] = []
    for a in sin_pendientes:
        tipo_doc = getattr(a, 'tipo_documento', None) or 'CC'
        filas.append({
            'nombre': a.nombre_completo,
            'documento': f'{tipo_doc} {a.documento}',
            'estado': etiqueta_estado(a.estado),
            'observacion': 'Al día; sin RAPs pendientes para etapa productiva.',
        })
    for a in con_pendientes:
        pend = pendientes_por_ap.get(a.id, 0)
        tipo_doc = getattr(a, 'tipo_documento', None) or 'CC'
        filas.append({
            'nombre': a.nombre_completo,
            'documento': f'{tipo_doc} {a.documento}',
            'estado': etiqueta_estado(a.estado),
            'observacion': f'{pluralizar(pend, "RAP pendiente", "RAPs pendientes")} por evaluar o registrar.',
        })
    for a in con_novedad:
        tipo_doc = getattr(a, 'tipo_documento', None) or 'CC'
        filas.append({
            'nombre': a.nombre_completo,
            'documento': f'{tipo_doc} {a.documento}',
            'estado': etiqueta_estado(a.estado),
            'observacion': 'Novedad académica, retiro, cancelación o traslado registrado.',
        })
    return filas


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
    version_plan = ArchivoFichaVersion.obtener_version_activa(ficha.id, TIPO_PLANEACION)
    version_prog = ArchivoFichaVersion.obtener_version_activa(ficha.id, TIPO_PROGRAMA)
    tabla_competencias = construir_tabla_competencias(
        juicios,
        aprendices,
        version_plan=version_plan,
        version_prog=version_prog,
    )

    estados = Counter(etiqueta_estado(a.estado) for a in aprendices)
    activos = [a for a in aprendices if a.en_formacion]
    sin_pendientes = [a for a in activos if pendientes_por_ap.get(a.id, 0) == 0]
    con_pendientes = [a for a in activos if pendientes_por_ap.get(a.id, 0) > 0]
    con_novedad = [a for a in aprendices if not a.en_formacion]
    pct_global = stats.get('pct_global', 0)

    lines = [
        '1. Verificación del reporte oficial de juicios evaluativos y periodo lectivo:',
        (
            f'Reunido el equipo ejecutor el {fecha_es(fecha_reunion)}, de {hora_inicio} a {hora_fin}, '
            f'en {lugar_enlace} (modalidad {modalidad}), se descargó y verificó el reporte oficial de juicios '
            f'evaluativos desde SENA SOFIA Plus para la ficha {ficha.codigo} ({ficha.nombre_programa}). '
            f'El periodo lectivo abarca del {fecha_es(periodo.get("inicio_lectiva"))} al '
            f'{fecha_es(periodo.get("fin_lectiva"))}, con fecha de finalización total de la ficha el '
            f'{fecha_es(ficha.fecha_fin)}, registrando una aprobación global de juicios del '
            f'{pct_global}% en los aprendices en formación.'
        ),
        '2. Consolidado de competencias desarrolladas:',
    ]

    comps = stats.get('competencias_stats', [])
    if comps:
        completas = sum(1 for c in comps if c.get('pct', 0) == 100)
        lines.append(
            f'Se revisaron {pluralizar(len(comps), "competencia del reporte de juicios evaluativos", "competencias del reporte de juicios evaluativos")} '
            f'({completas} con aprobación total y {len(comps) - completas} con resultados parciales o pendientes). '
            'El detalle de aprendices evaluados, por evaluar y RAPs se presenta en la tabla adjunta.'
        )
    else:
        lines.append('• Sin competencias registradas: no se encontraron juicios cargados en el sistema a la fecha del cierre.')

    resumen_estados = ', '.join(f'{k}: {v}' for k, v in sorted(estados.items())) if estados else 'Sin registros'
    lines.append('3. Estado final de aprendices, novedades académicas y etapa productiva:')
    if aprendices:
        lines.append(
            f'De {pluralizar(len(aprendices), "aprendiz registrado", "aprendices registrados")} en la ficha ({resumen_estados}), '
            f'se consolida el cierre académico en tres grupos: '
            f'{pluralizar(len(sin_pendientes), "aprendiz sin RAPs pendientes", "aprendices sin RAPs pendientes")}, '
            f'{pluralizar(len(con_pendientes), "aprendiz con RAPs pendientes por evaluar", "aprendices con RAPs pendientes por evaluar")} y '
            f'{pluralizar(len(con_novedad), "aprendiz con novedad académica, retiro, cancelación o traslado", "aprendices con novedad académica, retiro, cancelación o traslado")}.'
        )
    else:
        lines.append('• Sin aprendices registrados: no se encontraron aprendices asociados a la ficha a la fecha del cierre.')

    if productiva_rem:
        lines.append(
            f'• Observaciones y remisiones de etapa productiva detectadas ({len(productiva_rem)}):'
        )
        for r in productiva_rem[:15]:
            lines.append(f'  - {r["nombre"]} — {r["documento"]}: {r["motivo"]}')

    tabla_aprendices_cierre = _construir_tabla_aprendices_cierre(
        sin_pendientes, con_pendientes, con_novedad, pendientes_por_ap
    )

    resumen_cierre = [
        {
            'grupo': 'En formación sin RAPs pendientes',
            'cantidad': str(len(sin_pendientes)),
            'detalle': 'Habilitados para continuidad o etapa productiva sin pendientes lectivos.',
        },
        {
            'grupo': 'En formación con RAPs pendientes',
            'cantidad': str(len(con_pendientes)),
            'detalle': 'Requieren registro o evaluación de resultados de aprendizaje pendientes.',
        },
        {
            'grupo': 'Con novedad, retiro o traslado',
            'cantidad': str(len(con_novedad)),
            'detalle': 'Estados no activos verificados en el listado oficial de la ficha.',
        },
        {
            'grupo': 'Total aprendices / Aprobación global',
            'cantidad': str(len(aprendices)),
            'detalle': f'Aprobación global de juicios en activos: {pct_global}%.',
        },
    ]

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
            f'1. Verificado el cierre del periodo lectivo de la ficha {ficha.codigo} según el reporte oficial '
            f'de SENA SOFIA Plus, se registra una aprobación global de juicios evaluativos del {pct_global}%.'
        ),
        (
            f'2. De {pluralizar(len(aprendices), "aprendiz registrado", "aprendices registrados")}, '
            f'{len(sin_pendientes)} {concordar(len(sin_pendientes), "culmina", "culminan")} sin RAPs pendientes, '
            f'{len(con_pendientes)} {concordar(len(con_pendientes), "mantiene", "mantienen")} resultados pendientes por evaluar y '
            f'{len(con_novedad)} {concordar(len(con_novedad), "registra", "registran")} novedad académica de retiro, cancelación o traslado.'
        ),
        (
            '3. Se acuerda remitir el consolidado de competencias, novedades y observaciones de etapa productiva '
            'a Coordinación Académica para el trámite institucional correspondiente.'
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
            'plantilla_modelo_version': 3,
            'docx_layout_version': 3,
            'modalidad': modalidad,
            'pct_global': pct_global,
            'total_aprendices': len(aprendices),
            'aprendices_activos': len(activos),
            'aprendices_sin_pendientes': len(sin_pendientes),
            'aprendices_con_pendientes': len(con_pendientes),
            'resumen_cierre': resumen_cierre,
            'tabla_competencias': tabla_competencias,
            'tabla_aprendices_cierre': tabla_aprendices_cierre,
            'compromisos': compromisos,
            'asistentes': asistentes_base(instructores),
            'anexos_imagenes': [],
        },
    }
