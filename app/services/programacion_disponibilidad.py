"""Evaluación inmediata de disponibilidad y conflictos por instructor visible en un rango."""

from __future__ import annotations

from datetime import date
from typing import Any

from app import db
from app.models.ficha import Ficha
from app.models.instructor import Instructor
from app.models.programacion import JORNADAS, AsignacionProgramacion
from app.services.programacion_base import (
    MAX_DIAS_ASIGNACION,
    ErrorProgramacion,
    _Rango,
    dias_desde_mascara,
    es_cruce_de_equipo,
    es_transversal,
    fechas_de_asignacion,
    normalizar_mascara_dias,
    parsear_booleano,
    parsear_fecha,
    parsear_horas_sesion,
)
from app.services.programacion_choques import (
    _asignaciones_solapadas_ficha,
    choques_desde_existentes,
    choques_ficha_desde_existentes,
    detalle_choques,
    detalle_choques_ficha,
    mensaje_choque,
    mensaje_choque_ficha,
)
from app.services.programacion_consultas import asignaciones_en_rango, instructores_visibles
from app.services.programacion_horas import proyectar_cambio_horas, rango_consulta_horas


def _resolver_entero_opcional(valor: Any) -> int | None:
    if valor in (None, '', 0, '0'):
        return None
    try:
        numero = int(valor)
    except (TypeError, ValueError):
        return 0
    return numero if numero > 0 else 0


def _validar_parametros_disponibilidad(
    fecha_inicio: Any,
    fecha_fin: Any,
    dias_semana: Any,
    jornada: str,
    ficha_id: Any,
    competencia: str | None,
    excluir_id: Any,
) -> tuple[date, date, int, list[date], Ficha | None, str | None, int | None]:
    f_ini = parsear_fecha(fecha_inicio)
    f_fin = parsear_fecha(fecha_fin)
    if not f_ini:
        raise ErrorProgramacion('Indica la fecha de inicio.')
    if not f_fin:
        raise ErrorProgramacion('Indica la fecha de finalización.')
    if f_fin < f_ini:
        raise ErrorProgramacion('La fecha de finalización no puede ser anterior a la de inicio.')
    if (f_fin - f_ini).days + 1 > MAX_DIAS_ASIGNACION:
        raise ErrorProgramacion('Una asignación no puede superar un año; divídela en varias.')
    if jornada not in JORNADAS:
        raise ErrorProgramacion('Elige la jornada: mañana, tarde o noche.')
    mascara = normalizar_mascara_dias(dias_semana)
    if not mascara:
        raise ErrorProgramacion('Marca al menos un día de la semana.')
    fechas_solicitadas = fechas_de_asignacion(_Rango({
        'fecha_inicio': f_ini, 'fecha_fin': f_fin, 'dias_semana': mascara,
    }))
    if not fechas_solicitadas:
        raise ErrorProgramacion('Las fechas y días elegidos no incluyen ningún día hábil.')
    ficha_num = _resolver_entero_opcional(ficha_id)
    ficha = None
    if ficha_num is not None:
        ficha = db.session.get(Ficha, ficha_num) if ficha_num > 0 else None
        if not ficha:
            raise ErrorProgramacion('Elige la ficha donde se orienta la competencia.')
    comp_limpia = ' '.join(str(competencia or '').split()) or None
    if comp_limpia and len(comp_limpia) > 300:
        raise ErrorProgramacion('El nombre de la competencia no puede superar 300 caracteres.')
    excluir_num = _resolver_entero_opcional(excluir_id)
    excluir_int = excluir_num if (excluir_num and excluir_num > 0) else None
    return f_ini, f_fin, mascara, fechas_solicitadas, ficha, comp_limpia, excluir_int


def _evaluar_instructor(
    inst: Instructor,
    ficha: Ficha | None,
    comp_limpia: str | None,
    comp_transversal: bool,
    apoyo: bool,
    permitir_traslape: bool,
    jornada: str,
    f_ini: date,
    f_fin: date,
    mascara: int,
    fechas_set: set[date],
    existentes: list[AsignacionProgramacion],
    existentes_ficha: list[AsignacionProgramacion],
    equipos_propios: set[int] | None,
    excluir_int: int | None,
    horas_sesion: float | None = None,
) -> dict[str, Any]:
    choques = choques_desde_existentes(existentes, f_ini, f_fin, fechas_set, jornada)
    datos_inst = {
        'instructor_id': inst.id, 'fecha_inicio': f_ini, 'fecha_fin': f_fin,
        'dias_semana': mascara, 'jornada': jornada, 'horas_sesion': horas_sesion,
    }
    detalle = detalle_choques(datos_inst, choques, excluir_id=excluir_int, existentes=existentes)
    choques_ficha_inst = (
        choques_ficha_desde_existentes(existentes_ficha, f_ini, f_fin, fechas_set, jornada, instructor_id=inst.id)
        if ficha else []
    )
    detalle_ficha = detalle_choques_ficha(datos_inst, choques_ficha_inst) if choques_ficha_inst else None
    cruce = es_cruce_de_equipo(inst, ficha)
    requiere_apoyo = bool(cruce and not comp_limpia and not apoyo)
    bloqueado_tecnica = bool(cruce and comp_limpia and not comp_transversal)

    motivos = []
    mensajes = []
    if choques:
        motivos.append('choque')
        mensajes.append(mensaje_choque(choques, detalle))
    if bloqueado_tecnica:
        motivos.append('cruce_equipo_tecnica')
        equipo_ficha = ficha.equipo.nombre if ficha.equipo else 'de la ficha'
        mensajes.append(
            f'{inst.nombre} no pertenece al equipo ejecutor {equipo_ficha}: '
            'entre equipos solo se programan competencias transversales.'
        )
    if not motivos and requiere_apoyo:
        equipo_ficha = ficha.equipo.nombre if ficha.equipo else 'de la ficha'
        equipo_inst = inst.equipo.nombre if inst.equipo else 'Sin equipo asignado'
        mensajes.append(
            f'{inst.nombre} pertenece a {equipo_inst}; requiere confirmar apoyo transversal en {equipo_ficha}.'
        )
    estado = 'bloqueado' if motivos else 'disponible'
    msg_ficha = mensaje_choque_ficha(choques_ficha_inst) if choques_ficha_inst else None
    propuesta = _Rango({
        'fecha_inicio': f_ini, 'fecha_fin': f_fin, 'dias_semana': mascara,
        'jornada': jornada, 'horas_sesion': horas_sesion,
    })
    alerta_horas = proyectar_cambio_horas(inst, existentes, propuesta, excluir_id=excluir_int)
    return {
        'instructor_id': inst.id,
        'nombre': inst.nombre,
        'equipo_id': inst.equipo_id,
        'equipo_nombre': inst.equipo.nombre if inst.equipo else None,
        'externo': equipos_propios is not None and inst.equipo_id not in equipos_propios,
        'estado': estado,
        'disponible': estado == 'disponible',
        'motivos_bloqueo': motivos,
        'mensaje': ' '.join(mensajes) if mensajes else None,
        'choques': detalle['choques'],
        'fechas_choque': detalle['fechas_choque'],
        'fechas_libres': detalle['fechas_libres'],
        'jornadas_libres': detalle['jornadas_libres'],
        'jornadas_libres_etiquetas': detalle['jornadas_libres_etiquetas'],
        'ocupado_por': detalle['ocupado_por'],
        'cruce_equipo': cruce,
        'requiere_apoyo_transversal': requiere_apoyo,
        'es_transversal_competencia': bool(ficha and comp_limpia and comp_transversal),
        'choque_ficha': bool(choques_ficha_inst),
        'requiere_confirmacion_traslape': bool(choques_ficha_inst and not permitir_traslape),
        'choques_ficha': detalle_ficha['choques'] if detalle_ficha else [],
        'mensaje_choque_ficha': msg_ficha,
        'alerta_horas': alerta_horas,
    }


def disponibilidad_en_rango(
    usuario,
    fecha_inicio: Any,
    fecha_fin: Any,
    dias_semana: Any,
    jornada: str,
    ficha_id: Any = None,
    competencia: str | None = None,
    es_apoyo_transversal: Any = False,
    excluir_id: Any = None,
    permitir_traslape_ficha: Any = False,
    horas_sesion: Any = None,
    ambiente_id: Any = None,
    permitir_compartir_ambiente: Any = False,
) -> dict[str, Any]:
    """Devuelve disponibilidad inmediata, conflictos y proyección horaria por instructor visible."""
    f_ini, f_fin, mascara, fechas_solicitadas, ficha, comp_limpia, excluir_int = _validar_parametros_disponibilidad(
        fecha_inicio, fecha_fin, dias_semana, jornada, ficha_id, competencia, excluir_id,
    )
    horas_val = parsear_horas_sesion(horas_sesion)
    apoyo = parsear_booleano(es_apoyo_transversal)
    permitir_traslape = parsear_booleano(permitir_traslape_ficha)
    permitir_compartir = parsear_booleano(permitir_compartir_ambiente)
    comp_transversal = es_transversal(ficha.id, comp_limpia) if (ficha and comp_limpia) else False
    visibles, equipos_propios = instructores_visibles(usuario, f_ini, f_fin)
    if (
        ficha is not None
        and usuario is not None
        and getattr(usuario, 'is_authenticated', False)
        and not usuario.es_coordinacion
        and equipos_propios
        and ficha.equipo_id in equipos_propios
    ):
        from sqlalchemy.orm import joinedload

        visibles = (
            Instructor.query.options(joinedload(Instructor.equipo))
            .filter(Instructor.activo.is_(True), Instructor.rol != 'coordinacion')
            .order_by(Instructor.nombre)
            .all()
        )

    por_instructor: dict[int, list[AsignacionProgramacion]] = {i.id: [] for i in visibles}
    q_desde, q_hasta = rango_consulta_horas(visibles, f_ini, f_fin)
    # También cubrimos el mes de f_fin cuando un contratista cruza cambio de mes.
    from calendar import monthrange
    fin_mes_fin = f_fin.replace(day=monthrange(f_fin.year, f_fin.month)[1])
    q_hasta = max(q_hasta, fin_mes_fin)
    for asig in asignaciones_en_rango(por_instructor, q_desde, q_hasta):
        if excluir_int is None or asig.id != excluir_int:
            por_instructor[asig.instructor_id].append(asig)

    existentes_ficha = (
        _asignaciones_solapadas_ficha(
            ficha.id, f_ini, f_fin, jornada,
            excluir_ids=[excluir_int] if excluir_int else None,
        )
        if ficha is not None else []
    )
    fechas_set = set(fechas_solicitadas)
    choques_ficha_global = (
        detalle_choques_ficha(
            {'fecha_inicio': f_ini, 'fecha_fin': f_fin, 'dias_semana': mascara},
            choques_ficha_desde_existentes(existentes_ficha, f_ini, f_fin, fechas_set, jornada),
        )['choques']
        if ficha is not None and existentes_ficha else []
    )
    from app.models.ambiente import Ambiente
    from app.services.ambientes_catalogo import aprendices_activos_por_ficha, evaluar_aforo
    from app.services.ambientes_horarios import detectar_choques_ambiente

    amb_num = _resolver_entero_opcional(ambiente_id)
    amb_efectivo_id = amb_num if (amb_num and amb_num > 0) else (ficha.ambiente_id if ficha else None)
    amb_obj = db.session.get(Ambiente, amb_efectivo_id) if amb_efectivo_id else None
    choque_amb = detectar_choques_ambiente(
        amb_efectivo_id,
        ficha.id if ficha else None,
        f_ini,
        f_fin,
        mascara,
        jornada,
        excluir_asig_id=excluir_int,
    ) if amb_efectivo_id else {
        'hay_choque': False, 'mensaje': '', 'alerta_mantenimiento': '',
    }
    alerta_aforo = None
    if ficha is not None and amb_obj is not None:
        conteo = aprendices_activos_por_ficha([ficha.id]).get(ficha.id, 0)
        ev_aforo = evaluar_aforo(conteo, amb_obj)
        alerta_aforo = ev_aforo if ev_aforo['excede'] else None

    items = [
        _evaluar_instructor(
            inst, ficha, comp_limpia, comp_transversal, apoyo, permitir_traslape, jornada,
            f_ini, f_fin, mascara, fechas_set, por_instructor[inst.id], existentes_ficha,
            equipos_propios, excluir_int,
            horas_sesion=horas_val,
        )
        for inst in visibles
    ]
    return {
        'fecha_inicio': f_ini.isoformat(),
        'fecha_fin': f_fin.isoformat(),
        'dias_semana': dias_desde_mascara(mascara),
        'jornada': jornada,
        'horas_sesion': horas_val,
        'ficha_id': ficha.id if ficha else None,
        'competencia': comp_limpia,
        'es_apoyo_transversal': apoyo,
        'permitir_traslape_ficha': permitir_traslape,
        'fechas_solicitadas': [f.isoformat() for f in fechas_solicitadas],
        'choques_ficha': choques_ficha_global,
        'ambiente_efectivo': (
            {'id': amb_obj.id, 'nombre': amb_obj.etiqueta_completa, 'estado': amb_obj.estado}
            if amb_obj else None
        ),
        'choque_ambiente': bool(choque_amb['hay_choque']),
        'requiere_compartir_ambiente': bool(choque_amb['hay_choque'] and not permitir_compartir),
        'mensaje_choque_ambiente': choque_amb.get('mensaje', ''),
        'alerta_mantenimiento': choque_amb.get('alerta_mantenimiento', ''),
        'alerta_aforo': alerta_aforo,
        'instructores': items,
        'por_instructor': {item['instructor_id']: item for item in items},
        'disponibles': [item['instructor_id'] for item in items if item['estado'] == 'disponible'],
        'bloqueados': [item['instructor_id'] for item in items if item['estado'] == 'bloqueado'],
    }
