"""Programación de instructores por coordinación: validación, guardado y sincronización.

Una asignación ubica a un instructor en una ficha (con competencia opcional) durante un rango
de fechas, ciertos días de la semana y una jornada. Exporta de forma unificada los submódulos
de primitivas, consultas de ocupación y evaluación de disponibilidad en rango.
"""

from __future__ import annotations

from typing import Any

from app import db
from app.models.ficha import Ficha
from app.models.instructor import Instructor
from app.models.juicio import FichaCompetenciaProgramacion
from app.models.programacion import DIAS_SEMANA, JORNADAS, MASCARA_MAXIMA, AsignacionProgramacion
from app.services.programacion_base import (
    ETIQUETAS_NIVEL,
    MAX_DIAS_ASIGNACION,
    NIVEL_COMPLETO,
    NIVEL_EXCESO_HORAS,
    NIVEL_PARCIAL,
    NIVEL_SIN_DIAS_HABILES,
    NIVEL_SIN_PROGRAMACION,
    TIPO_INGLES,
    TIPO_TECNICA,
    TIPO_TRANSVERSAL,
    TIPOS_ENTRE_EQUIPOS,
    ErrorProgramacion,
    _Rango,
    dias_desde_mascara,
    es_cruce_de_equipo,
    es_dia_laborable,
    es_transversal,
    fechas_de_asignacion,
    lunes_de,
    mascara_desde_dias,
    normalizar_mascara_dias,
    parsear_booleano,
    parsear_fecha,
    parsear_horas_sesion,
    tipo_de_competencia,
    validar_cruce_de_equipo,
)
from app.services.programacion_competencias import guardar_programacion_competencia
from app.services.programacion_consultas import (
    _con_externos,
    agrupar_por_equipo,
    alertas,
    alertas_horas,
    asignaciones_en_rango,
    asignaciones_fuera_de_equipo,
    competencias_de_ficha,
    contar_alertas_semana,
    dias_del_rango,
    instructores_del_equipo,
    instructores_sin_vinculacion,
    instructores_visibles,
    nivel_ocupacion,
    ocupacion,
    porcentaje,
    resumen,
    resumen_horas,
)
from app.services.programacion_choques import (
    detalle_choques,
    detalle_choques_ficha,
    detectar_choques,
    detectar_choques_ficha,
    jornadas_libres_en_rango,
    mensaje_choque,
    mensaje_choque_ficha,
)
from app.services.programacion_disponibilidad import disponibilidad_en_rango


def validar_datos(datos: dict[str, Any]) -> dict[str, Any]:
    """Normaliza y valida los datos del formulario; lanza ErrorProgramacion si algo falla."""
    try:
        instructor_id = int(datos.get('instructor_id') or 0)
        ficha_id = int(datos.get('ficha_id') or 0)
    except (TypeError, ValueError):
        instructor_id = ficha_id = 0
    competencia_raw = ' '.join(str(datos.get('competencia') or '').split())
    es_apoyo_transversal = parsear_booleano(datos.get('es_apoyo_transversal'))
    permitir_traslape_ficha = parsear_booleano(datos.get('permitir_traslape_ficha'))
    permitir_compartir_ambiente = parsear_booleano(datos.get('permitir_compartir_ambiente'))
    motivo_ambiente_compartido = ' '.join(str(datos.get('motivo_ambiente_compartido') or '').split())[:300] or None
    ambiente_raw = str(datos.get('ambiente_id') or '').strip()
    ambiente_id = None
    if ambiente_raw:
        if not ambiente_raw.isdigit():
            raise ErrorProgramacion('Selecciona un ambiente válido.')
        ambiente_id = int(ambiente_raw)

    fecha_inicio = parsear_fecha(datos.get('fecha_inicio'))
    modo = datos.get('modo') or 'semanas'
    fecha_fin = fecha_inicio if modo == 'dia' else parsear_fecha(datos.get('fecha_fin'))
    jornada = datos.get('jornada') or ''
    horas_sesion = parsear_horas_sesion(datos.get('horas_sesion'))
    observacion = ' '.join(str(datos.get('observacion') or '').split())[:300] or None
    excepcion_horas = parsear_booleano(datos.get('excepcion_horas'))
    motivo_excepcion_horas = ' '.join(str(datos.get('motivo_excepcion_horas') or '').split())[:300] or None

    instructor = db.session.get(Instructor, instructor_id) if instructor_id else None
    ficha = db.session.get(Ficha, ficha_id) if ficha_id else None
    if not instructor:
        raise ErrorProgramacion('Elige el instructor que vas a programar.')
    if not ficha:
        raise ErrorProgramacion('Elige la ficha donde se orienta la competencia.')
    if ambiente_id is not None:
        from app.models.ambiente import Ambiente

        amb_obj = db.session.get(Ambiente, ambiente_id)
        if not amb_obj or amb_obj.estado == 'inactivo':
            raise ErrorProgramacion('El ambiente seleccionado no existe o está inactivo.')
        if amb_obj.estado == 'mantenimiento':
            raise ErrorProgramacion(
                f'El ambiente {amb_obj.etiqueta_completa} está en mantenimiento. Elige otro ambiente disponible.',
            )
    if len(competencia_raw) > 300:
        raise ErrorProgramacion('El nombre de la competencia no puede superar 300 caracteres.')
    competencia = competencia_raw or None
    if not fecha_inicio:
        raise ErrorProgramacion('Indica la fecha de inicio.')
    if not fecha_fin:
        raise ErrorProgramacion('Indica la fecha de finalización.')
    if fecha_fin < fecha_inicio:
        raise ErrorProgramacion('La fecha de finalización no puede ser anterior a la de inicio.')
    if (fecha_fin - fecha_inicio).days + 1 > MAX_DIAS_ASIGNACION:
        raise ErrorProgramacion('Una asignación no puede superar un año; divídela en varias.')
    if jornada not in JORNADAS:
        raise ErrorProgramacion('Elige la jornada: mañana, tarde o noche.')

    if modo == 'dia':
        if fecha_inicio.weekday() == 6:
            raise ErrorProgramacion('El domingo no se programa formación.')
        dias_semana = 1 << fecha_inicio.weekday()
    else:
        dias_semana = normalizar_mascara_dias(datos.get('dias_semana'))
        if not dias_semana:
            raise ErrorProgramacion('Marca al menos un día de la semana.')
    dias_semana &= MASCARA_MAXIMA
    validar_cruce_de_equipo(instructor, ficha, competencia, es_apoyo_transversal=es_apoyo_transversal)

    return {
        'instructor_id': instructor_id,
        'ficha_id': ficha_id,
        'competencia': competencia,
        'es_apoyo_transversal': es_apoyo_transversal,
        'permitir_traslape_ficha': permitir_traslape_ficha,
        'ambiente_id': ambiente_id,
        'permitir_compartir_ambiente': permitir_compartir_ambiente,
        'motivo_ambiente_compartido': motivo_ambiente_compartido,
        'fecha_inicio': fecha_inicio,
        'fecha_fin': fecha_fin,
        'dias_semana': dias_semana,
        'jornada': jornada,
        'horas_sesion': horas_sesion,
        'observacion': observacion,
        'excepcion_horas': excepcion_horas,
        'motivo_excepcion_horas': motivo_excepcion_horas,
    }


def _verificar_choque_ambiente_al_guardar(
    limpio: dict[str, Any],
    excluir_id: int | None,
) -> dict[str, Any]:
    from app.models.ambiente import Ambiente
    from app.services.ambientes_horarios import detectar_choques_ambiente

    ficha = db.session.get(Ficha, limpio['ficha_id'])
    amb_efectivo_id = limpio['ambiente_id'] if limpio['ambiente_id'] is not None else (ficha.ambiente_id if ficha else None)
    if not amb_efectivo_id:
        return {'hay_choque': False, 'fichas_conflicto': [], 'fechas_choque': []}
    db.session.query(Ambiente.id).filter_by(id=amb_efectivo_id).with_for_update().first()
    res = detectar_choques_ambiente(
        amb_efectivo_id,
        limpio['ficha_id'],
        limpio['fecha_inicio'],
        limpio['fecha_fin'],
        limpio['dias_semana'],
        limpio['jornada'],
        excluir_asig_id=excluir_id,
    )
    if res['hay_choque'] and (not limpio['permitir_compartir_ambiente'] or not limpio['motivo_ambiente_compartido']):
        mensaje = res['mensaje']
        if limpio['permitir_compartir_ambiente'] and not limpio['motivo_ambiente_compartido']:
            mensaje = 'Indica el motivo por el que compartirán el ambiente.'
        raise ErrorProgramacion(mensaje, codigo='choque_ambiente', detalle={
            'fechas_choque': res['fechas_choque'],
            'ocupantes': res['ocupantes'],
            'ambiente_id': amb_efectivo_id,
        })
    return res


def guardar_asignacion(
    datos: dict[str, Any],
    creado_por_id: int | None,
    asignacion: AsignacionProgramacion | None = None,
    actor: Instructor | None = None,
) -> AsignacionProgramacion:
    """Valida, bloquea el instructor y el ambiente, comprueba choques y sincroniza Planeación."""
    limpio = validar_datos(datos)
    db.session.query(Instructor.id).filter_by(id=limpio['instructor_id']).with_for_update().first()
    excluir_id = asignacion.id if asignacion else None
    choques = detectar_choques(limpio, excluir_id=excluir_id)
    if choques:
        detalle = detalle_choques(limpio, choques, excluir_id=excluir_id)
        raise ErrorProgramacion(mensaje_choque(choques, detalle), codigo='choque', detalle=detalle)
    if not fechas_de_asignacion(_Rango(limpio)):
        raise ErrorProgramacion('Las fechas y días elegidos no incluyen ningún día hábil.')
    if not limpio['permitir_traslape_ficha']:
        choques_ficha = detectar_choques_ficha(limpio, excluir_id=excluir_id)
        if choques_ficha:
            detalle_f = detalle_choques_ficha(limpio, choques_ficha)
            raise ErrorProgramacion(mensaje_choque_ficha(choques_ficha), codigo='choque_ficha', detalle=detalle_f)
    from app.services.programacion_cohesion import (
        sincronizar_vinculo_ficha_instructor,
        validar_limites_horas_al_guardar,
    )

    instructor_obj = db.session.get(Instructor, limpio['instructor_id'])
    actor_efectivo = actor or (db.session.get(Instructor, creado_por_id) if creado_por_id else None)
    res_limites = validar_limites_horas_al_guardar(
        instructor_obj, limpio, excluir_id=excluir_id, actor=actor_efectivo,
    )
    choque_amb = _verificar_choque_ambiente_al_guardar(limpio, excluir_id=excluir_id)

    anterior = (asignacion.ficha_id, asignacion.competencia) if asignacion else None
    if asignacion is None:
        asignacion = AsignacionProgramacion(creado_por_id=creado_por_id)
        db.session.add(asignacion)
    for campo, valor in limpio.items():
        setattr(asignacion, campo, valor)
    if res_limites['excepcion_aplicada'] and actor_efectivo is not None:
        asignacion.excepcion_horas = True
        asignacion.motivo_excepcion_horas = limpio['motivo_excepcion_horas']
        asignacion.excepcion_autorizada_por_id = actor_efectivo.id
    else:
        asignacion.excepcion_horas = False
        asignacion.motivo_excepcion_horas = None
        asignacion.excepcion_autorizada_por_id = None
    db.session.commit()

    sincronizar_vinculo_ficha_instructor(asignacion.ficha_id, asignacion.instructor_id)

    if choque_amb.get('hay_choque') and limpio['permitir_compartir_ambiente']:
        from app.services.ambientes_notificaciones import notificar_cruce_ambiente

        amb = asignacion.ambiente_efectivo
        fechas_txt = ', '.join(choque_amb['fechas_choque'][:3])
        notificar_cruce_ambiente(
            actor_efectivo,
            amb,
            fechas_txt,
            asignacion.jornada_etiqueta,
            asignacion.ficha,
            choque_amb.get('fichas_conflicto', ()),
            origen='programacion',
            motivo=limpio['motivo_ambiente_compartido'],
            instructores_afectados=(asignacion.instructor,),
        )
        db.session.commit()

    sincronizar_competencia(asignacion.ficha_id, asignacion.competencia)
    if anterior and anterior != (asignacion.ficha_id, asignacion.competencia):
        sincronizar_competencia(*anterior)
    return asignacion


def eliminar_asignacion(asignacion: AsignacionProgramacion) -> None:
    """Elimina una asignación y recalcula la competencia si tenía nombre asignado."""
    ficha_id, competencia = asignacion.ficha_id, asignacion.competencia
    db.session.delete(asignacion)
    db.session.commit()
    sincronizar_competencia(ficha_id, competencia)


def sincronizar_competencia(ficha_id: int, competencia: str | None) -> FichaCompetenciaProgramacion | None:
    """Lleva el rango completo de las asignaciones a la programación de la competencia.

    Si no quedan asignaciones, solo elimina registros con origen_programacion='automatica'
    para preservar la programación manual del instructor.
    """
    competencia_limpia = ' '.join(str(competencia or '').split())
    if not ficha_id or not competencia_limpia:
        return None
    asignaciones = (AsignacionProgramacion.query
                    .filter_by(ficha_id=ficha_id, competencia=competencia_limpia)
                    .order_by(AsignacionProgramacion.fecha_inicio, AsignacionProgramacion.id).all())
    if not asignaciones:
        prog = FichaCompetenciaProgramacion.query.filter_by(
            ficha_id=ficha_id, competencia=competencia_limpia,
        ).first()
        if prog and getattr(prog, 'origen_programacion', 'manual') == 'automatica':
            from app.services.resultados_persistidos import invalidar_resultados_ficha

            db.session.delete(prog)
            ficha = db.session.get(Ficha, ficha_id)
            if ficha is not None:
                ficha.revision_calculos = (ficha.revision_calculos or 0) + 1
            db.session.commit()
            invalidar_resultados_ficha(ficha_id)
        return None
    return guardar_programacion_competencia(
        ficha_id, competencia_limpia,
        min(a.fecha_inicio for a in asignaciones),
        max(a.fecha_fin for a in asignaciones),
        instructor_id=asignaciones[0].instructor_id,
        origen_programacion='automatica',
    )
