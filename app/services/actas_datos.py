"""Construcción y prellenado automático de actas institucionales por ficha."""

from __future__ import annotations

from datetime import date
from typing import Any

from app.models.acta import (
    TIPO_ACTA_AVANCE,
    TIPO_ACTA_CIERRE,
    TIPO_ACTA_INICIO,
)
from app.models.aprendiz import Aprendiz
from app.models.corte import Corte
from app.services.actas_consultas import (
    asistentes_base,
    competencias_y_fases_planeacion,
    fecha_es,
    instructores_de_ficha,
    siguiente_numero_acta,
)
from app.services.actas_datos_seguimiento import prellenar_avance, prellenar_cierre
from app.services.periodo_formacion import obtener_periodo_formacion

CIUDAD_DEFECTO = 'Vélez, Santander'
DIRECCION_DEFECTO = 'Regional Santander / Centro de Gestión Agroempresarial del Oriente'
LUGAR_DEFECTO = 'Centro de Gestión Agroempresarial del Oriente — Subsede Vélez'


def _prellenar_inicio(ficha, periodo, aprendices, instructores) -> dict[str, Any]:
    fases, competencias, resumen_horas = competencias_y_fases_planeacion(ficha.id)
    en_formacion = sum(1 for a in aprendices if a.en_formacion)
    matriculados = len(aprendices)
    nombres_inst = ', '.join(i['nombre'] for i in instructores) or 'Por asignar'

    lines_desarrollo = [
        f'1. Alistamiento de las actividades de aprendizaje a orientar del programa de formación '
        f'{ficha.nombre_programa}, Ficha {ficha.codigo}.',
        f'   - Fecha de inicio en SOFIA Plus: {fecha_es(ficha.fecha_inicio)} | '
        f'Fecha de finalización: {fecha_es(ficha.fecha_fin)}.',
        f'   - Etapa lectiva: {fecha_es(periodo.get("inicio_lectiva"))} al {fecha_es(periodo.get("fin_lectiva"))}.',
        f'   - Etapa productiva ({ficha.duracion_productiva_meses or 6} meses): '
        f'{fecha_es(periodo.get("inicio_productiva"))} al {fecha_es(periodo.get("fin_productiva"))}.',
        f'2. Grupo ejecutor de instructores vinculados: {nombres_inst}.',
        f'3. Aprendices registrados en la ficha a la fecha: {matriculados} en total ({en_formacion} en formación activa).',
        '4. Disponibilidad de ambientes, equipos y materiales de formación: '
        'Ambiente de formación dotado con puestos de trabajo, tablero y recursos tecnológicos del CGAO Subsede Vélez.',
    ]
    if fases:
        lines_desarrollo.append('5. Fases del proyecto formativo identificadas en planeación:')
        for f in fases:
            desc = f' — {f["actividad"]}' if f.get('actividad') else ''
            lines_desarrollo.append(f'   • {f["fase"]}{desc}')
    if competencias:
        lines_desarrollo.append(f'6. Competencias del programa ({len(competencias)} registradas):')
        for idx, c in enumerate(competencias, 1):
            hrs = f' ({c["horas"]:g} h)' if c.get('horas') else ''
            lines_desarrollo.append(f'   {idx}. {c["nombre"]}{hrs}')

    compromisos = [
        {
            'actividad': f'Verificar disponibilidad y programación de instructores de la ficha {ficha.codigo} en SOFIA Plus.',
            'fecha': fecha_es(ficha.fecha_inicio),
            'responsable': 'Coordinación Académica',
            'firma_texto': '',
            'firma_imagen_ruta': '',
        },
        {
            'actividad': 'Cargar planeación pedagógica, cronograma e información inicial de la ficha en la plataforma institucional.',
            'fecha': fecha_es(ficha.fecha_inicio),
            'responsable': 'Equipo Ejecutor',
            'firma_texto': '',
            'firma_imagen_ruta': '',
        },
        {
            'actividad': 'Desarrollar y evaluar el proceso de inducción con los aprendices matriculados.',
            'fecha': fecha_es(ficha.fecha_inicio),
            'responsable': ficha.instructor.nombre if ficha.instructor else 'Instructor responsable',
            'firma_texto': '',
            'firma_imagen_ruta': '',
        },
    ]

    return {
        'titulo_reunion': (
            f'ALISTAMIENTO ACTIVIDADES DE APRENDIZAJE — ACTA DE INICIO FICHA {ficha.codigo} '
            f'({ficha.nombre_programa})'
        ),
        'agenda': (
            '1. Desarrollo e inicio de inducción del programa de formación.\n'
            '2. Verificación de criterios de inicio (ambientes, equipos, materiales y perfil de instructores).\n'
            '3. Alistamiento de actividades de aprendizaje según planeación pedagógica y proyecto formativo.'
        ),
        'objetivos': (
            f'1. Realizar el alistamiento de las actividades de aprendizaje a orientar en el programa '
            f'{ficha.nombre_programa}, ficha {ficha.codigo}.\n'
            '2. Verificar condiciones locativas, materiales de formación y equipo ejecutor asignado.'
        ),
        'desarrollo': '\n'.join(lines_desarrollo),
        'conclusiones': (
            f'El programa de formación {ficha.nombre_programa}, ficha {ficha.codigo}, '
            f'inicia su proceso formativo el {fecha_es(ficha.fecha_inicio)} con {matriculados} aprendices registrados '
            f'({en_formacion} en formación activa) y el equipo ejecutor definido.'
        ),
        'anexos_texto': 'Listado oficial de aprendices matriculados y planeación pedagógica de la ficha.',
        'datos_especificos': {
            'codigo_proyecto': '',
            'modalidad': 'Presencial',
            'materiales_disponibles': 'No',
            'ambientes_equipos': 'Ambiente de formación con equipos de cómputo, conectividad, tablero y televisor.',
            'perfil_instructores': 'Según diseño curricular vigente del programa de formación.',
            'horas_planeacion': resumen_horas.get('horas_total', 0),
            'fases': fases,
            'competencias': competencias,
            'compromisos': compromisos,
            'asistentes': asistentes_base(instructores),
            'anexos_imagenes': [],
        },
    }


def construir_borrador_prellenado(ficha, tipo: str, corte_id: int | None = None, hoy: date | None = None) -> dict[str, Any]:
    """Genera el diccionario completo de campos prellenados para crear un borrador de acta."""
    hoy = hoy or date.today()
    periodo = obtener_periodo_formacion(ficha, hoy)
    aprendices = (
        Aprendiz.query
        .filter_by(ficha_id=ficha.id)
        .order_by(Aprendiz.apellidos, Aprendiz.nombre)
        .all()
    )
    instructores = instructores_de_ficha(ficha)
    corte = Corte.query.filter_by(id=corte_id, ficha_id=ficha.id).first() if corte_id else None

    if tipo == TIPO_ACTA_INICIO:
        especifico = _prellenar_inicio(ficha, periodo, aprendices, instructores)
    elif tipo == TIPO_ACTA_AVANCE:
        especifico = prellenar_avance(ficha, periodo, aprendices, instructores, hoy, corte=corte)
    elif tipo == TIPO_ACTA_CIERRE:
        especifico = prellenar_cierre(ficha, periodo, aprendices, instructores, hoy)
    else:
        raise ValueError(f'Tipo de acta no soportado: {tipo}')

    return {
        'tipo': tipo,
        'corte_id': corte.id if corte else None,
        'numero_acta': siguiente_numero_acta(ficha.id),
        'ciudad': CIUDAD_DEFECTO,
        'fecha_reunion': hoy,
        'hora_inicio': '08:00',
        'hora_fin': '10:00',
        'lugar_enlace': LUGAR_DEFECTO,
        'direccion_regional_centro': DIRECCION_DEFECTO,
        **especifico,
    }


__all__ = [
    'CIUDAD_DEFECTO',
    'DIRECCION_DEFECTO',
    'LUGAR_DEFECTO',
    'construir_borrador_prellenado',
    'siguiente_numero_acta',
]
