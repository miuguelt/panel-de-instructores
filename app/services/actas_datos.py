"""Construcción y prellenado automático de actas institucionales por ficha."""

from __future__ import annotations
from app.helpers import fecha_hoy_colombia

from datetime import date
from typing import Any

from app.models.acta import (
    TIPO_ACTA_AVANCE,
    TIPO_ACTA_CIERRE,
    TIPO_ACTA_INICIO,
)
from app.models.aprendiz import Aprendiz
from app.models.archivo_ficha import ArchivoFichaVersion, TIPO_PLANEACION
from app.models.corte import Corte
from app.services.actas_aprendices import agrupar_por_estado, resumen_por_estado
from app.services.actas_consultas import (
    asistentes_base,
    competencias_y_fases_planeacion,
    construir_tabla_fases,
    fecha_es,
    instructores_de_ficha,
    siguiente_numero_acta,
)
from app.services.actas_datos_seguimiento import prellenar_avance, prellenar_cierre
from app.services.actas_redaccion import pluralizar, unir_lista_es
from app.services.periodo_formacion import obtener_periodo_formacion

CIUDAD_DEFECTO = 'Vélez, Santander'
DIRECCION_DEFECTO = 'Regional Santander / Centro de Gestión Agroempresarial del Oriente'
LUGAR_DEFECTO = 'Centro de Gestión Agroempresarial del Oriente — Subsede Vélez'


def _prellenar_inicio(ficha, periodo, aprendices, instructores, datos_reunion: dict[str, Any]) -> dict[str, Any]:
    fases, competencias, resumen_horas = competencias_y_fases_planeacion(ficha.id)
    version_plan = ArchivoFichaVersion.obtener_version_activa(ficha.id, TIPO_PLANEACION)
    tabla_fases = construir_tabla_fases(ficha, periodo, version_plan=version_plan)
    en_formacion = sum(1 for a in aprendices if a.en_formacion)
    matriculados = len(aprendices)
    nombres_inst = ', '.join(i['nombre'] for i in instructores) or 'Por asignar'

    fecha_reunion = datos_reunion['fecha_reunion']
    hora_inicio = datos_reunion['hora_inicio']
    hora_fin = datos_reunion['hora_fin']
    lugar_enlace = datos_reunion['lugar_enlace']
    modalidad = datos_reunion['modalidad']
    ambientes_equipos = (
        'Ambiente de formación dotado con equipos de cómputo, conectividad, tablero y televisor '
        'en el Centro de Gestión Agroempresarial del Oriente — Subsede Vélez.'
    )
    perfil_instructores = 'Según el diseño curricular vigente del programa de formación.'
    codigo_proyecto = str(datos_reunion.get('codigo_proyecto') or getattr(ficha, 'codigo_programa', '') or '').strip()
    cod_txt = f' (código proyecto SENA SOFIA Plus: {codigo_proyecto})' if codigo_proyecto else ''

    aprendices_reg = pluralizar(matriculados, 'aprendiz registrado', 'aprendices registrados')
    aprendices_act = f'{en_formacion} en formación activa'
    meses_prod = ficha.duracion_productiva_meses or 6

    lines_desarrollo = [
        '1. Verificación del proceso de inducción y apertura formal del programa:',
        (
            f'El equipo ejecutor se reunió el {fecha_es(fecha_reunion)}, de {hora_inicio} a {hora_fin}, '
            f'en {lugar_enlace} (modalidad {modalidad}), para formalizar el inicio del programa de formación '
            f'{ficha.nombre_programa} (ficha {ficha.codigo}). Según el registro oficial en SENA SOFIA Plus, '
            f'la ficha inicia el {fecha_es(ficha.fecha_inicio)} y finaliza el {fecha_es(ficha.fecha_fin)}, con etapa '
            f'lectiva del {fecha_es(periodo.get("inicio_lectiva"))} al {fecha_es(periodo.get("fin_lectiva"))} y '
            f'etapa productiva de {pluralizar(meses_prod, "mes", "meses")} del '
            f'{fecha_es(periodo.get("inicio_productiva"))} al {fecha_es(periodo.get("fin_productiva"))}. '
            'Durante la jornada se dio apertura al proceso de inducción, socializando el reglamento del aprendiz, '
            'la metodología de formación por proyectos y los canales institucionales.'
        ),
        '2. Validación de criterios de inicio (equipo ejecutor, aprendices, ambientes y materiales):',
        (
            f'• Equipo ejecutor y población: participan {nombres_inst}, quienes cumplen el perfil requerido en el '
            f'diseño curricular vigente, con {aprendices_reg} ({aprendices_act}).'
        ),
        f'• Condiciones locativas y ambientes: {ambientes_equipos}',
        (
            f'• Materiales de formación{cod_txt}: se registra la revisión inicial de disponibilidad '
            'para su verificación y gestión oportuna ante la Coordinación Académica. '
            'La síntesis operativa del alistamiento se detalla en la tabla siguiente.'
        ),
        '3. Alistamiento de actividades de aprendizaje, fases y competencias:',
    ]
    horas_total = resumen_horas.get('horas_total', 0) if isinstance(resumen_horas, dict) else 0
    if horas_total:
        lines_desarrollo.append(
            f'Se revisó la planeación pedagógica registrada, la cual contempla una carga total de {horas_total:g} horas '
            '(el cronograma estimado por fases se detalla en la tabla siguiente).'
        )
    if fases:
        nombres_fases = unir_lista_es([f['fase'] for f in fases if f.get('fase')])
        if nombres_fases:
            lines_desarrollo.append(
                f'• Fases del proyecto formativo identificadas en planeación: {nombres_fases}.'
            )
    if competencias:
        etiqueta_comps = pluralizar(len(competencias), 'competencia registrada', 'competencias registradas')
        lines_desarrollo.append(f'• Competencias del programa ({etiqueta_comps}):')
        for idx, c in enumerate(competencias, 1):
            hrs = f' ({c["horas"]:g} h)' if c.get('horas') else ''
            lines_desarrollo.append(f'  {idx}. {c["nombre"]}{hrs}')
    if not fases and not competencias:
        lines_desarrollo.append(
            '• Planeación curricular pendiente: aún no se registra planeación pedagógica ni diseño curricular '
            'cargado en el sistema; el equipo ejecutor realizará el cargue correspondiente para el seguimiento.'
        )

    resumen_alistamiento = [
        {'aspecto': 'Programa y ficha', 'detalle': f'{ficha.nombre_programa} (Ficha {ficha.codigo})'},
        {'aspecto': 'Código proyecto SOFIA Plus', 'detalle': codigo_proyecto or 'Por definir'},
        {
            'aspecto': 'Vigencia de etapas',
            'detalle': (
                f'Lectiva: {fecha_es(periodo.get("inicio_lectiva"))} al {fecha_es(periodo.get("fin_lectiva"))} · '
                f'Productiva ({pluralizar(meses_prod, "mes", "meses")}): '
                f'{fecha_es(periodo.get("inicio_productiva"))} al {fecha_es(periodo.get("fin_productiva"))}'
            ),
        },
        {'aspecto': 'Modalidad y lugar', 'detalle': f'{modalidad} — {lugar_enlace}'},
        {
            'aspecto': 'Población y equipo ejecutor',
            'detalle': (
                f'{pluralizar(matriculados, "aprendiz", "aprendices")} ({en_formacion} en formación activa) · '
                f'Instructores: {nombres_inst}'
            ),
        },
    ]

    compromisos = [
        {
            'actividad': f'Verificar la disponibilidad y programación de instructores de la ficha {ficha.codigo} en SENA SOFIA Plus.',
            'fecha': fecha_es(ficha.fecha_inicio),
            'responsable': 'Coordinación Académica',
            'firma_texto': '',
            'firma_imagen_ruta': '',
        },
        {
            'actividad': 'Cargar la planeación pedagógica, el cronograma y la información inicial de la ficha en la plataforma institucional.',
            'fecha': fecha_es(ficha.fecha_inicio),
            'responsable': 'Equipo Ejecutor',
            'firma_texto': '',
            'firma_imagen_ruta': '',
        },
        {
            'actividad': 'Desarrollar y evaluar el proceso de inducción con los aprendices matriculados en la ficha.',
            'fecha': fecha_es(ficha.fecha_inicio),
            'responsable': ficha.instructor.nombre if ficha.instructor else 'Instructor responsable',
            'firma_texto': '',
            'firma_imagen_ruta': '',
        },
    ]

    return {
        'titulo_reunion': (
            f'ALISTAMIENTO DE ACTIVIDADES DE APRENDIZAJE — ACTA DE INICIO FICHA {ficha.codigo} '
            f'({ficha.nombre_programa})'
        ),
        'agenda': (
            '1. Verificación del proceso de inducción y apertura formal del programa de formación.\n'
            '2. Validación de criterios de inicio: equipo ejecutor, aprendices matriculados, modalidad, ambientes, equipos y materiales de formación.\n'
            '3. Alistamiento de las actividades de aprendizaje según planeación pedagógica, fases del proyecto formativo y competencias del programa.'
        ),
        'objetivos': (
            f'1. Verificar las condiciones académicas, operativas y locativas requeridas para el inicio oportuno del programa '
            f'{ficha.nombre_programa}, ficha {ficha.codigo}.\n'
            '2. Realizar el alistamiento de las actividades de aprendizaje, fases y competencias a orientar por el equipo ejecutor asignado.'
        ),
        'desarrollo': '\n'.join(lines_desarrollo),
        'conclusiones': (
            f'1. Verificadas las condiciones académicas y locativas de la ficha {ficha.codigo} ({ficha.nombre_programa}), '
            f'se confirma el inicio formal con {aprendices_reg} ({aprendices_act}), '
            f'modalidad {modalidad} y equipo ejecutor asignado en {lugar_enlace}.\n'
            '2. Socializada la estructura de fases y competencias en el sistema, el equipo ejecutor asume los compromisos '
            'de inducción, cargue de planeación pedagógica y seguimiento inicial.\n'
            f'Siendo las {hora_fin} del {fecha_es(fecha_reunion)}, se da por terminada la reunión y se suscribe la presente acta.'
        ),
        'anexos_texto': 'Listado oficial de aprendices matriculados y planeación pedagógica de la ficha.',
        'datos_especificos': {
            'plantilla_modelo_version': 4,
            'docx_layout_version': 3,
            'codigo_proyecto': codigo_proyecto,
            'modalidad': modalidad,
            'materiales_disponibles': 'Por verificar',
            'ambientes_equipos': ambientes_equipos,
            'perfil_instructores': perfil_instructores,
            'horas_planeacion': horas_total,
            'resumen_alistamiento': resumen_alistamiento,
            'resumen_estados': resumen_por_estado(agrupar_por_estado(aprendices)),
            'fases': fases,
            'tabla_fases': tabla_fases,
            'competencias': competencias,
            'compromisos': compromisos,
            'asistentes': asistentes_base(instructores),
            'anexos_imagenes': [],
        },
    }


def construir_borrador_prellenado(
    ficha,
    tipo: str,
    corte_id: int | None = None,
    hoy: date | None = None,
    datos_reunion: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Genera el diccionario completo de campos prellenados para crear un borrador de acta."""
    hoy = hoy or fecha_hoy_colombia()
    reunion_cfg = datos_reunion or {}
    datos_norm = {
        'fecha_reunion': reunion_cfg.get('fecha_reunion') or hoy,
        'hora_inicio': str(reunion_cfg.get('hora_inicio') or '08:00').strip() or '08:00',
        'hora_fin': str(reunion_cfg.get('hora_fin') or '10:00').strip() or '10:00',
        'lugar_enlace': str(reunion_cfg.get('lugar_enlace') or LUGAR_DEFECTO).strip() or LUGAR_DEFECTO,
        'modalidad': str(reunion_cfg.get('modalidad') or 'Presencial').strip() or 'Presencial',
        'codigo_proyecto': str(reunion_cfg.get('codigo_proyecto') or '').strip(),
        'materiales_disponibles': str(reunion_cfg.get('materiales_disponibles') or '').strip(),
        'ambientes_equipos': str(reunion_cfg.get('ambientes_equipos') or '').strip(),
    }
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
        especifico = _prellenar_inicio(ficha, periodo, aprendices, instructores, datos_norm)
    elif tipo == TIPO_ACTA_AVANCE:
        especifico = prellenar_avance(ficha, periodo, aprendices, instructores, hoy, corte=corte, datos_reunion=datos_norm)
    elif tipo == TIPO_ACTA_CIERRE:
        especifico = prellenar_cierre(ficha, periodo, aprendices, instructores, hoy, datos_reunion=datos_norm)
    else:
        raise ValueError(f'Tipo de acta no soportado: {tipo}')

    return {
        'tipo': tipo,
        'corte_id': corte.id if corte else None,
        'numero_acta': siguiente_numero_acta(ficha.id),
        'ciudad': CIUDAD_DEFECTO,
        'fecha_reunion': datos_norm['fecha_reunion'],
        'hora_inicio': datos_norm['hora_inicio'],
        'hora_fin': datos_norm['hora_fin'],
        'lugar_enlace': datos_norm['lugar_enlace'],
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
