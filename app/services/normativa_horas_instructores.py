"""Normativa colombiana y del SENA sobre jornada laboral y horas de instructores.

Módulo separado de ``app.services.normativa_catalogo`` porque ese catálogo exige
un PDF local con hash SHA-256 verificado para el Reglamento del Aprendiz. Aquí se
referencian las normas vigentes en el Normograma del SENA y el Gestor Normativo
de Función Pública para funcionarios de planta y contratistas (OPS).
"""

from __future__ import annotations

from typing import Any

from app.models.instructor import VINCULACION_CONTRATISTA, VINCULACION_PLANTA

NORMAS_HORAS: dict[str, dict[str, str]] = {
    'res_0642_2004_directas': {
        'id': 'res_0642_2004_directas',
        'titulo': 'Resolución SENA 0642 de 2004 — Artículo 1°',
        'referencia': 'Resolución SENA 0642 de 2004, art. 1°',
        'referencia_corta': 'Res. SENA 0642/2004, art. 1°',
        'entidad': 'Dirección General del SENA',
        'cita': (
            'Fija la jornada laboral semanal del grupo ocupacional Instructor en 42,5 horas, '
            'de las cuales 32 horas semanales corresponden a actividades directas de '
            'Formación Profesional Integral.'
        ),
        'url_oficial': 'https://normograma.sena.edu.co/compilacion/docs/resolucion_sena_0642_2004.htm',
        'etiqueta_enlace': 'Abrir Resolución 642 de 2004 en Normograma SENA',
    },
    'res_0642_2004_complementarias': {
        'id': 'res_0642_2004_complementarias',
        'titulo': 'Resolución SENA 0642 de 2004 — Artículos 2° y 3°',
        'referencia': 'Resolución SENA 0642 de 2004, arts. 2° y 3°',
        'referencia_corta': 'Res. SENA 0642/2004, arts. 2° y 3°',
        'entidad': 'Dirección General del SENA',
        'cita': (
            'Las 10,5 horas restantes se dedican a preparación de sesiones, comités, equipo '
            'pedagógico, formación y atención a aprendices. El art. 3° autoriza dedicación '
            'excepcional de tiempo completo a proyectos o diseños curriculares.'
        ),
        'url_oficial': 'https://normograma.sena.edu.co/compilacion/docs/resolucion_sena_0642_2004.htm',
        'etiqueta_enlace': 'Abrir Resolución 642 de 2004 en Normograma SENA',
    },
    'decreto_249_2004_art24': {
        'id': 'decreto_249_2004_art24',
        'titulo': 'Decreto 249 de 2004 — Artículo 4° (num. 13) y Artículo 24 (num. 15)',
        'referencia': 'Decreto 249 de 2004, art. 24 num. 15',
        'referencia_corta': 'Decreto 249/2004, art. 24 num. 15',
        'entidad': 'Presidencia de la República',
        'cita': (
            'Asigna la función de controlar el cumplimiento de la jornada semanal de 42,5 horas '
            'de los instructores de planta y la dedicación de 32 horas semanales en actividades '
            'directas de Formación Profesional Integral.'
        ),
        'url_oficial': 'https://normograma.sena.edu.co/compilacion/docs/concepto_sena_0006287_2026.htm',
        'etiqueta_enlace': 'Consultar Concepto SENA 6287 de 2026',
    },
    'decretos_1014_1042_1978': {
        'id': 'decretos_1014_1042_1978',
        'titulo': 'Decretos Ley 1014 de 1978 (art. 22) y 1042 de 1978 (art. 33); Acuerdo SENA 11 de 1991',
        'referencia': 'Decreto Ley 1014/1978, art. 22 y Decreto Ley 1042/1978, art. 33',
        'referencia_corta': 'Dec. Ley 1014/1978 y 1042/1978',
        'entidad': 'Presidencia de la República / Consejo Directivo SENA',
        'cita': (
            'Fijan la jornada semanal de 42,5 horas para empleados públicos del SENA. '
            'Los sábados pueden programarse dentro del límite semanal sin recargo adicional '
            'salvo exceso (Concepto SENA 6287 de 2026). La Ley 2101 de 2021 y la reforma '
            'laboral Ley 2466 de 2025 del CST no aplican a empleados públicos del orden nacional.'
        ),
        'url_oficial': 'https://www.funcionpublica.gov.co/eva/gestornormativo/norma.php?i=279376',
        'etiqueta_enlace': 'Consultar concepto de Función Pública',
    },
    'ley_80_1993_ops': {
        'id': 'ley_80_1993_ops',
        'titulo': 'Ley 80 de 1993 — Artículo 32 (num. 3°) y Ley 1150 de 2007 (art. 2°)',
        'referencia': 'Ley 80 de 1993, art. 32 num. 3°',
        'referencia_corta': 'Ley 80/1993, art. 32 num. 3°',
        'entidad': 'Congreso de la República',
        'cita': (
            'Los contratos de prestación de servicios personales no generan relación laboral '
            'ni subordinación; se ejecutan con autonomía y por las obligaciones pactadas. '
            'Exceder la dedicación contratada genera riesgo de desnaturalización y contrato realidad.'
        ),
        'url_oficial': 'https://www.funcionpublica.gov.co/eva/gestornormativo/norma.php?i=304',
        'etiqueta_enlace': 'Abrir Ley 80 de 1993 en Función Pública',
    },
    'decreto_1082_2015_ops': {
        'id': 'decreto_1082_2015_ops',
        'titulo': 'Decreto 1082 de 2015 — Artículo 2.2.1.2.1.4.9',
        'referencia': 'Decreto 1082 de 2015, art. 2.2.1.2.1.4.9',
        'referencia_corta': 'Dec. 1082/2015, art. 2.2.1.2.1.4.9',
        'entidad': 'Presidencia de la República',
        'cita': (
            'Reglamenta los contratos de prestación de servicios profesionales y de apoyo a la '
            'gestión bajo contratación directa, sujetos estrictamente al objeto, plazo y '
            'dedicación definidos en el contrato.'
        ),
        'url_oficial': 'https://www.funcionpublica.gov.co/eva/gestornormativo/norma.php?i=77653',
        'etiqueta_enlace': 'Abrir Decreto 1082 de 2015 en Función Pública',
    },
    'circular_sena_contratistas': {
        'id': 'circular_sena_contratistas',
        'titulo': 'Circular SENA 3-2026-000216',
        'referencia': 'Circular SENA 3-2026-000216',
        'referencia_corta': 'Circular SENA 3-2026-000216',
        'entidad': 'Dirección General del SENA',
        'cita': (
            'Establece las asignaciones mensuales de referencia para instructores contratistas '
            'por período fijo: 160 horas mensuales (hasta 100 % tarifa), 120 horas mensuales '
            '(hasta 75 %) u 80 horas mensuales (hasta 50 %), según necesidad del servicio.'
        ),
        'url_oficial': 'https://normograma.sena.edu.co/compilacion/docs/circular_sena_0216_2026.htm',
        'etiqueta_enlace': 'Consultar lineamientos de contratación SENA',
    },
    'circular_074_2023_almuerzo': {
        'id': 'circular_074_2023_almuerzo',
        'titulo': 'Circular SENA 074 de 2023 — Horario de trabajo y almuerzo',
        'referencia': 'Circular SENA 074 de 2023',
        'referencia_corta': 'Circular SENA 074/2023',
        'entidad': 'Dirección General del SENA',
        'cita': (
            'El tiempo destinado al almuerzo no puede contabilizarse dentro de las 8,5 horas '
            'diarias de trabajo efectivo de los servidores públicos de planta.'
        ),
        'url_oficial': 'https://normograma.sena.edu.co/compilacion/docs/concepto_sena_0055850_2025.htm',
        'etiqueta_enlace': 'Consultar Concepto SENA 55850 de 2025',
    },
    'concepto_43348_2026_sindical': {
        'id': 'concepto_43348_2026_sindical',
        'titulo': 'Concepto SENA 43348 de 2026 — Permisos sindicales en planta',
        'referencia': 'Concepto SENA 43348 de 2026',
        'referencia_corta': 'Concepto SENA 43348/2026',
        'entidad': 'Dirección Jurídica del SENA',
        'cita': (
            'Orienta que los permisos sindicales de instructores de planta se imputan dentro '
            'de las 10,5 horas semanales complementarias (Res. 0642/2004, art. 2°) sin reposición.'
        ),
        'url_oficial': 'https://normograma.sena.edu.co/compilacion/docs/concepto_sena_0043348_2026.htm',
        'etiqueta_enlace': 'Consultar Concepto SENA 43348 de 2026',
    },
}

_CLAVES_PLANTA_BASE = (
    'res_0642_2004_directas',
    'decreto_249_2004_art24',
    'res_0642_2004_complementarias',
    'circular_074_2023_almuerzo',
    'concepto_43348_2026_sindical',
    'decretos_1014_1042_1978',
)
_CLAVES_PLANTA_CRITICO = (
    'decretos_1014_1042_1978',
    'res_0642_2004_directas',
    'decreto_249_2004_art24',
    'res_0642_2004_complementarias',
    'circular_074_2023_almuerzo',
    'concepto_43348_2026_sindical',
)
_CLAVES_CONTRATISTA = (
    'circular_sena_contratistas',
    'ley_80_1993_ops',
    'decreto_1082_2015_ops',
)


def norma_corta_para(tipo_vinculacion: str | None, estado: str) -> str:
    """Referencia normativa breve para mostrar en alertas, badges y notificaciones."""
    if tipo_vinculacion == VINCULACION_PLANTA:
        if estado == 'exceso_critico':
            return 'Res. SENA 0642/2004, art. 1° y Dec. Ley 1014/1978, art. 22 (máx. 42,5 h/sem)'
        return 'Res. SENA 0642/2004, art. 1° y Dec. 249/2004, art. 24 num. 15 (32 h dir./sem)'
    if tipo_vinculacion == VINCULACION_CONTRATISTA:
        if estado in ('pasado_horas', 'exceso_critico'):
            return 'Ley 80/1993, art. 32 num. 3° y Circular SENA 3-2026-000216'
        return 'Circular SENA 3-2026-000216 y Dec. 1082/2015, art. 2.2.1.2.1.4.9'
    return 'Sin vinculación definida para determinar norma aplicable'


def sustento_normativo_horas(tipo_vinculacion: str | None, estado: str) -> list[dict[str, Any]]:
    """Lista ordenada de normas aplicables al tipo de vinculación y estado horario."""
    if tipo_vinculacion == VINCULACION_PLANTA:
        claves = _CLAVES_PLANTA_CRITICO if estado == 'exceso_critico' else _CLAVES_PLANTA_BASE
    elif tipo_vinculacion == VINCULACION_CONTRATISTA:
        claves = _CLAVES_CONTRATISTA
    else:
        return []
    return [dict(NORMAS_HORAS[clave]) for clave in claves]


def explicacion_riesgo_horas(tipo_vinculacion: str | None, estado: str) -> str:
    """Explicación operativa y jurídica breve del hallazgo para coordinación."""
    if tipo_vinculacion == VINCULACION_PLANTA:
        if estado == 'exceso_critico':
            return (
                'Supera la jornada laboral máxima semanal de 42,5 horas para empleados públicos '
                'del SENA. Riesgo de sobrecarga laboral y reconocimiento de tiempo suplementario '
                'o descanso compensatorio.'
            )
        if estado == 'pasado_horas':
            return (
                'Supera las 32 horas semanales de formación directa, restando tiempo a las '
                '10,5 horas obligatorias de preparación, comités y atención a aprendices.'
            )
        if estado == 'bajo_horas':
            return (
                'Tiene menos horas directas de las exigidas para la semana (prorrateadas si hubo '
                'festivos). Riesgo de subutilización de planta y brechas en la oferta formativa.'
            )
        return 'Cumple las horas semanales directas dentro de la jornada laboral vigente.'
    if tipo_vinculacion == VINCULACION_CONTRATISTA:
        if estado in ('pasado_horas', 'exceso_critico'):
            return (
                'Excede las horas mensuales pactadas o la vigencia del contrato OPS. Riesgo de '
                'obligaciones por fuera del objeto contractual y de desnaturalización del contrato '
                '(contrato realidad).'
            )
        if estado == 'bajo_horas':
            return (
                'Registra menos horas de las pactadas en el mes (prorrateadas si el contrato inició '
                'o finalizó a mitad de mes). Riesgo de subejecución o ajustes en la supervisión y pago.'
            )
        if estado == 'fuera_vigencia':
            return 'El periodo consultado está por fuera de las fechas vigentes del contrato OPS.'
        return 'Cumple las horas mensuales pactadas dentro de la vigencia contractual.'
    return (
        'Define si el instructor es funcionario de planta o contratista (OPS) para evaluar '
        'sus horas según la norma correspondiente.'
    )
