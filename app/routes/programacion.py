"""Calendario de programación de instructores para coordinación y líderes de equipo."""

from __future__ import annotations
from app.helpers import fecha_hoy_colombia

from datetime import date

from flask import Blueprint, abort, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.orm import joinedload

from app import db
from app.models.ficha import Ficha
from app.models.instructor import Instructor
from app.models.programacion import DIAS_SEMANA, HORAS_POR_JORNADA, JORNADAS, AsignacionProgramacion
from app.routes.programacion_soporte import (
    NOMBRES_MES,
    VISTAS,
    _entero,
    autorizar_datos,
    autorizar_par,
    equipos_del_usuario,
    es_peticion_inline,
    fichas_visibles,
    normalizar_disponibilidad,
    parametros_vista,
    rango_de_vista,
    responder_error,
    responder_exito,
    titulo_de_rango,
    url_calendario,
)
from app.routes.programacion_gestion import registrar_rutas_gestion
from app.routes.programacion_tablero_api import registrar_rutas_tablero
from app.services import programacion_instructores as pi
from app.services.coordinacion_notificaciones import (
    capturar_estados_horas,
    notificar_cambio_programacion,
    notificar_desbalance_horas,
)
from app.services.permisos import ids_equipos_liderados, puede_entrar_a_coordinacion, puede_programar
from app.services.programacion_catalogo_comp import competencias_enriquecidas_de_ficha
from app.services.programacion_copia import sugerir_origen_periodo
from app.services.programacion_historial import (
    contar_cambios_pendientes,
    ids_asignaciones_con_cambios_pendientes,
    registrar_cambio_programacion,
    snapshot_asignacion,
)
from app.services.programacion_horas import evaluar_balance_instructor, periodos_afectados_por_rango
from app.services.programacion_perspectivas import (
    PERSPECTIVAS,
    construir_matriz_jornadas,
    construir_perspectiva_equipos,
    construir_perspectiva_general,
    construir_perspectiva_programas,
    semanas_del_mes,
)
from app.services.programacion_tablero import construir_estado_tablero
from app.services.programacion_tramos import liberar_tramo_asignacion, reemplazar_instructor_asignacion

programacion_bp = Blueprint('programacion', __name__)

_parametros_vista = parametros_vista
_MENSAJES_LIBERAR = {
    'eliminada': 'Liberaste todo el tramo; la asignación quedó eliminada.',
    'dividida': 'Liberaste el tramo elegido y conservaste los dos bloques restantes.',
    'recortada_fin': 'Liberaste el tramo final de la asignación.',
    'recortada_inicio': 'Liberaste el tramo inicial de la asignación.',
}

__all__ = (
    'NOMBRES_MES', 'PERSPECTIVAS', 'VISTAS', '_entero', '_parametros_vista',
    'equipos_del_usuario', 'programacion_bp', 'rango_de_vista', 'titulo_de_rango', 'url_calendario',
)


def _resumen_cambio(verbo: str, instructor: Instructor | None, ficha: Ficha | None, asig: AsignacionProgramacion | None, snap: dict | None = None) -> str:
    nombre = instructor.nombre if instructor else (snap or {}).get('instructor_nombre') or 'Instructor'
    codigo = ficha.codigo if ficha else (snap or {}).get('ficha_codigo') or ''
    if asig is not None:
        return (
            f'{verbo} {nombre} en ficha {codigo} '
            f'({asig.fecha_inicio:%d/%m/%Y} al {asig.fecha_fin:%d/%m/%Y}, {asig.jornada_etiqueta.lower()}).'
        )
    s = snap or {}
    return (
        f'{verbo} {nombre} en ficha {codigo} '
        f"({s.get('fecha_inicio', '')} al {s.get('fecha_fin', '')}, {str(s.get('jornada_etiqueta', '')).lower()})."
    )


def _alerta_exceso_en_rango(instructor: Instructor | None, rango_inicio: date, rango_fin: date) -> dict | None:
    if not instructor:
        return None
    periodos = periodos_afectados_por_rango(instructor, rango_inicio, rango_fin)
    if not periodos:
        return None
    asigs = pi.asignaciones_en_rango([instructor.id], periodos[0][0], periodos[-1][1])
    excesos = [
        ev for p_ini, p_fin in periodos
        if (ev := evaluar_balance_instructor(instructor, asigs, p_ini, p_fin))['es_exceso']
    ]
    if not excesos:
        return None
    peor = sorted(excesos, key=lambda e: (0 if e['estado'] == 'exceso_critico' else 1, e['periodo_clave']))[0]
    return {
        'estado': peor['estado'],
        'etiqueta': peor['etiqueta'],
        'periodo_clave': peor['periodo_clave'],
        'periodo_texto': peor['periodo_texto'],
        'horas_programadas': peor['horas_programadas'],
        'horas_programadas_texto': peor['horas_programadas_texto'],
        'horas_maximo': peor['horas_maximo'],
        'horas_maximo_texto': peor['horas_maximo_texto'],
        'diferencia_texto': peor['diferencia_texto'],
        'mensaje': peor['mensaje'],
        'norma_corta': peor['norma_corta'],
    }


def _registrar_y_notificar(
    accion: str,
    resumen: str,
    *,
    asignacion: AsignacionProgramacion | None,
    ficha: Ficha | None,
    instructor: Instructor | None,
    instructor_anterior: Instructor | None = None,
    equipo_anterior=None,
    antes: dict | None = None,
    despues: dict | None = None,
    motivo: str | None = None,
    rango_inicio: date | None = None,
    rango_fin: date | None = None,
    estados_previos: dict[tuple[int, str], str] | None = None,
) -> dict | None:
    alerta_exceso = None
    if rango_inicio and rango_fin and instructor and accion in ('crear', 'editar', 'reemplazar', 'duplicar', 'intercambiar'):
        alerta_exceso = _alerta_exceso_en_rango(instructor, rango_inicio, rango_fin)
        if alerta_exceso is not None:
            despues = dict(despues or {})
            despues['alerta_horas'] = alerta_exceso

    eq_ficha = ficha.equipo if ficha else None
    eq_inst = instructor.equipo if instructor else None
    equipo_id = (eq_ficha.id if eq_ficha else None) or (eq_inst.id if eq_inst else None)
    cambio = registrar_cambio_programacion(
        current_user,
        accion,
        asignacion=asignacion,
        ficha_id=ficha.id if ficha else None,
        instructor_id=instructor.id if instructor else None,
        instructor_anterior_id=instructor_anterior.id if instructor_anterior else None,
        equipo_id=equipo_id,
        antes=antes,
        despues=despues,
        resumen=resumen,
        motivo=motivo,
    )
    notificar_cambio_programacion(
        cambio,
        actor=current_user,
        ficha=ficha,
        instructor=instructor,
        instructor_anterior=instructor_anterior,
        equipo_ficha=eq_ficha,
        equipo_instructor=eq_inst,
        equipo_anterior=equipo_anterior,
    )
    if rango_inicio and rango_fin:
        notificar_desbalance_horas(
            current_user,
            (instructor, instructor_anterior),
            rango_inicio,
            rango_fin,
            accion=accion,
            ficha=ficha,
            estados_previos=estados_previos,
        )
    db.session.commit()
    return alerta_exceso


def _sufijo_alerta_exceso(alerta_exceso: dict | None) -> str:
    if not alerta_exceso:
        return ''
    return (
        f" Atención ({alerta_exceso['etiqueta']}): {alerta_exceso['mensaje']} "
        f"Norma: {alerta_exceso['norma_corta']}."
    )


def _ordenar_para_lider(items, propios_ids: set[int]):
    return sorted(items, key=lambda item: (0 if item.equipo_id in propios_ids else 1))


@programacion_bp.route('/', methods=['GET'])
@login_required
def calendario():
    """Vista panorámica: perspectivas mensual/semanal, disponibilidad, horas y programación."""
    if not puede_entrar_a_coordinacion():
        return redirect(url_for('programacion.mi_programacion'))
    params = _parametros_vista(request.args)
    desde, hasta, anterior, siguiente = rango_de_vista(params['vista'], params['fecha'])
    instructores, propios = pi.instructores_visibles(current_user, desde, hasta, params['equipo'])
    filas = pi.ocupacion(instructores, desde, hasta)
    dias = pi.dias_del_rango(desde, hasta)
    semanas = semanas_del_mes(desde, hasta, dias)
    grupos = construir_perspectiva_equipos(filas, semanas, propios)
    perspectiva_programas = construir_perspectiva_programas(
        fichas_visibles(params['equipo']), desde, hasta, semanas, programa_filtro=params['programa'],
    )
    matriz_jornadas = construir_matriz_jornadas(filas, semanas, jornada_filtro=params['jornada'])
    perspectiva_general = construir_perspectiva_general(filas, grupos, perspectiva_programas, semanas)
    asig_ids = {a.id for f in filas for a in f['asignaciones']}
    for prog in perspectiva_programas.get('programas', []):
        for fi in prog.get('fichas', []):
            for sw in fi.get('semanas', []):
                asig_ids.update(a.id for a in sw.get('asignaciones', []))
    cambios_pendientes_ids = (
        ids_asignaciones_con_cambios_pendientes(asig_ids)
        if current_user.es_coordinacion else set()
    )
    instructores_form = (
        Instructor.query.options(joinedload(Instructor.equipo))
        .filter(Instructor.activo.is_(True), Instructor.rol != 'coordinacion')
        .order_by(Instructor.nombre).all()
    )
    fichas = Ficha.query.options(joinedload(Ficha.equipo)).order_by(Ficha.codigo).all()
    propios_lider = ids_equipos_liderados() if not current_user.es_coordinacion else set()
    if propios_lider:
        instructores_form = _ordenar_para_lider(instructores_form, propios_lider)
        fichas = _ordenar_para_lider(fichas, propios_lider)
    tablero_inicial = construir_estado_tablero(
        current_user,
        params,
        contexto_precargado={
            'desde': desde,
            'hasta': hasta,
            'anterior': anterior,
            'siguiente': siguiente,
            'filas': filas,
            'dias': dias,
            'semanas': semanas,
            'grupos': grupos,
            'perspectiva_programas': perspectiva_programas,
            'perspectiva_general': perspectiva_general,
            'cambios_pendientes_ids': cambios_pendientes_ids,
        },
    )
    from app.services.ambientes_catalogo import listar_ambientes

    ambientes_form = listar_ambientes(incluir_inactivos=False)
    return render_template(
        'programacion/calendario.html',
        params=params, desde=desde, hasta=hasta, anterior=anterior, siguiente=siguiente,
        titulo_rango=titulo_de_rango(params['vista'], desde, hasta),
        dias=dias, semanas=semanas, grupos=grupos,
        perspectiva_general=perspectiva_general,
        perspectiva_programas=perspectiva_programas,
        matriz_jornadas=matriz_jornadas,
        programas_filtro=perspectiva_programas['programas_disponibles'],
        alertas=pi.alertas(filas),
        alertas_horas=pi.alertas_horas(filas),
        instructores_sin_vinculacion=pi.instructores_sin_vinculacion(filas),
        resumen={**pi.resumen(filas), **pi.resumen_horas(filas)}, equipos=equipos_del_usuario(),
        instructores_form=instructores_form,
        fichas=fichas,
        ambientes_form=ambientes_form,
        equipos_propios_ids=propios_lider,
        cambios_pendientes_ids=cambios_pendientes_ids,
        total_cambios_pendientes=contar_cambios_pendientes(current_user),
        origen_copia_sugerido=sugerir_origen_periodo(params['vista'], desde),
        tablero_inicial=tablero_inicial,
        dias_semana=DIAS_SEMANA, jornadas=JORNADAS, horas_por_jornada=HORAS_POR_JORNADA,
        hoy=fecha_hoy_colombia(), puede_programar=puede_programar,
    )


@programacion_bp.route('/mia', methods=['GET'])
@login_required
def mi_programacion():
    """Semana del propio instructor, en solo lectura."""
    params = _parametros_vista(request.args, vista_defecto='semana')
    params['vista'] = 'semana'
    desde, hasta, anterior, siguiente = rango_de_vista('semana', params['fecha'])
    fila = pi.ocupacion([current_user], desde, hasta)[0]
    proximas = (
        AsignacionProgramacion.query.options(
            joinedload(AsignacionProgramacion.ambiente),
            joinedload(AsignacionProgramacion.ficha).joinedload(Ficha.ambiente),
        )
        .filter(AsignacionProgramacion.instructor_id == current_user.id,
                AsignacionProgramacion.fecha_fin >= fecha_hoy_colombia())
        .order_by(AsignacionProgramacion.fecha_inicio).limit(20).all()
    )
    return render_template(
        'programacion/mi_programacion.html',
        params=params, desde=desde, hasta=hasta, anterior=anterior, siguiente=siguiente,
        titulo_rango=titulo_de_rango('semana', desde, hasta),
        dias=pi.dias_del_rango(desde, hasta), fila=fila, proximas=proximas, hoy=fecha_hoy_colombia(),
    )


@programacion_bp.route('/equipo', methods=['GET'])
@login_required
def mi_equipo():
    """Programación del equipo ejecutor del instructor, en solo lectura, para todo el equipo."""
    equipo = current_user.equipo if current_user.equipo and current_user.equipo.activo else None
    if equipo is None:
        return render_template('programacion/sin_equipo.html')
    params = _parametros_vista(request.args, vista_defecto='semana')
    params.update({'equipo': None, 'programa': None, 'jornada': None, 'perspectiva': 'equipos'})
    desde, hasta, anterior, siguiente = rango_de_vista(params['vista'], params['fecha'])
    filas = pi.ocupacion(pi.instructores_del_equipo(equipo.id, desde, hasta), desde, hasta)
    dias = pi.dias_del_rango(desde, hasta)
    semanas = semanas_del_mes(desde, hasta, dias)
    return render_template(
        'programacion/calendario.html', solo_lectura=True, ruta='programacion.mi_equipo',
        equipo_vista=equipo,
        params=params, desde=desde, hasta=hasta, anterior=anterior, siguiente=siguiente,
        titulo_rango=titulo_de_rango(params['vista'], desde, hasta),
        dias=dias, semanas=semanas, grupos=construir_perspectiva_equipos(filas, semanas, {equipo.id}),
        perspectiva_general=None, perspectiva_programas=None,
        matriz_jornadas=None, programas_filtro=[],
        cambios_pendientes_ids=set(), total_cambios_pendientes=0,
        alertas=pi.alertas(filas),
        alertas_horas=pi.alertas_horas(filas),
        instructores_sin_vinculacion=[],
        resumen={**pi.resumen(filas), **pi.resumen_horas(filas)}, equipos=[equipo],
        dias_semana=DIAS_SEMANA, horas_por_jornada=HORAS_POR_JORNADA,
        hoy=fecha_hoy_colombia(), puede_programar=None,
    )


@programacion_bp.route('/fichas/<int:ficha_id>/competencias', methods=['GET'])
@login_required
def competencias_ficha(ficha_id):
    """Lista las competencias conocidas de la ficha en formato JSON."""
    if not puede_entrar_a_coordinacion():
        abort(403)
    if not db.session.get(Ficha, ficha_id):
        abort(404)
    if request.args.get('detalle') == '1':
        return jsonify(competencias_enriquecidas_de_ficha(ficha_id))
    return jsonify(pi.competencias_de_ficha(ficha_id))


@programacion_bp.route('/disponibilidad', methods=['GET'])
@login_required
def disponibilidad():
    """Consulta inmediata de disponibilidad, conflictos y proyección horaria en un rango."""
    if not puede_entrar_a_coordinacion():
        abort(403)
    dias_raw = []
    for item in request.args.getlist('dias_semana'):
        dias_raw.extend(parte.strip() for parte in item.split(',') if parte.strip())
    try:
        res = pi.disponibilidad_en_rango(
            current_user,
            request.args.get('fecha_inicio'),
            request.args.get('fecha_fin'),
            dias_raw,
            request.args.get('jornada') or '',
            ficha_id=request.args.get('ficha_id'),
            competencia=request.args.get('competencia'),
            es_apoyo_transversal=request.args.get('es_apoyo_transversal'),
            excluir_id=request.args.get('excluir_id'),
            permitir_traslape_ficha=request.args.get('permitir_traslape_ficha'),
            horas_sesion=request.args.get('horas_sesion'),
            ambiente_id=request.args.get('ambiente_id'),
            permitir_compartir_ambiente=request.args.get('permitir_compartir_ambiente'),
        )
    except pi.ErrorProgramacion as error:
        return jsonify(valido=False, error=str(error), instructores={})
    return jsonify(normalizar_disponibilidad(res))


def _datos_formulario() -> dict:
    if request.is_json:
        datos = request.get_json(silent=True) or {}
        if isinstance(datos.get('dias_semana'), str):
            datos['dias_semana'] = [p.strip() for p in datos['dias_semana'].split(',') if p.strip()]
        return datos
    datos = request.form.to_dict()
    datos['dias_semana'] = request.form.getlist('dias_semana')
    return datos


def _responder_inline(params: dict, mensaje: str, *, asignacion_id=None, undo=None, fecha=None):
    return jsonify(
        ok=True,
        mensaje=mensaje,
        redirect=url_calendario(params, fecha),
        asignacion_id=asignacion_id,
        undo=undo,
        tablero=construir_estado_tablero(current_user, params),
    ), 200


def _asignacion_autorizada(asignacion_id: int) -> AsignacionProgramacion:
    asignacion = db.session.get(AsignacionProgramacion, asignacion_id)
    if not asignacion:
        abort(404)
    if not puede_programar(asignacion.instructor, asignacion.ficha):
        abort(403)
    return asignacion


@programacion_bp.route('/asignaciones', methods=['POST'])
@login_required
def crear_asignacion():
    """Crea una asignación de programación (HTML o JSON)."""
    if not puede_entrar_a_coordinacion():
        abort(403)
    fuente = (request.get_json(silent=True) or {}) if request.is_json else request.form
    params = _parametros_vista(fuente, desde_post=True)
    datos = _datos_formulario()
    inst_prev = db.session.get(Instructor, _entero(datos.get('instructor_id')) or 0)
    f_ini_prev = pi.parsear_fecha(datos.get('fecha_inicio'))
    f_fin_prev = f_ini_prev if datos.get('modo') == 'dia' else pi.parsear_fecha(datos.get('fecha_fin'))
    estados_previos = (
        capturar_estados_horas([inst_prev], f_ini_prev, f_fin_prev)
        if inst_prev and f_ini_prev and f_fin_prev else {}
    )
    try:
        autorizar_datos(datos)
        asignacion = pi.guardar_asignacion(datos, creado_por_id=current_user.id, actor=current_user)
    except pi.ErrorProgramacion as error:
        return responder_error(params, error)
    from app.services.programacion_cohesion import verificar_perfil_instructor_competencia

    perfil_check = verificar_perfil_instructor_competencia(
        asignacion.instructor, asignacion.ficha, asignacion.competencia,
    )
    aviso_perfil = f" {perfil_check['mensaje']}" if perfil_check.get('mensaje') else ''
    alerta_exceso = _registrar_y_notificar(
        'crear',
        _resumen_cambio('Programó a', asignacion.instructor, asignacion.ficha, asignacion),
        asignacion=asignacion,
        ficha=asignacion.ficha,
        instructor=asignacion.instructor,
        despues=snapshot_asignacion(asignacion),
        motivo=fuente.get('motivo'),
        rango_inicio=asignacion.fecha_inicio,
        rango_fin=asignacion.fecha_fin,
        estados_previos=estados_previos,
    )
    fecha_destino = asignacion.fecha_inicio if params['vista'] == 'semana' else None
    mensaje = (
        f'Programaste a {asignacion.instructor.nombre} en la ficha {asignacion.ficha.codigo}.'
        f'{_sufijo_alerta_exceso(alerta_exceso)}{aviso_perfil}'
    )
    if es_peticion_inline():
        return _responder_inline(
            params, mensaje, asignacion_id=asignacion.id,
            undo={'tipo': 'eliminar_ids', 'ids': [asignacion.id]}, fecha=fecha_destino,
        )
    return responder_exito(params, mensaje, fecha=fecha_destino)


@programacion_bp.route('/asignaciones/<int:asignacion_id>', methods=['POST'])
@login_required
def editar_asignacion(asignacion_id):
    """Actualiza una asignación existente (HTML o JSON)."""
    asignacion = _asignacion_autorizada(asignacion_id)
    fuente = (request.get_json(silent=True) or {}) if request.is_json else request.form
    params = _parametros_vista(fuente, desde_post=True)
    datos = _datos_formulario()
    antes = snapshot_asignacion(asignacion)
    inst_anterior = asignacion.instructor
    eq_anterior = inst_anterior.equipo if inst_anterior else None
    r_ini_ant, r_fin_ant = asignacion.fecha_inicio, asignacion.fecha_fin
    inst_nuevo_prev = db.session.get(Instructor, _entero(datos.get('instructor_id')) or 0)
    f_ini_prev = pi.parsear_fecha(datos.get('fecha_inicio')) or r_ini_ant
    f_fin_prev = (
        f_ini_prev if datos.get('modo') == 'dia' else (pi.parsear_fecha(datos.get('fecha_fin')) or r_fin_ant)
    )
    r_ini_eval, r_fin_eval = min(r_ini_ant, f_ini_prev), max(r_fin_ant, f_fin_prev)
    estados_previos = capturar_estados_horas((inst_anterior, inst_nuevo_prev), r_ini_eval, r_fin_eval)
    try:
        autorizar_datos(datos)
        pi.guardar_asignacion(
            datos, creado_por_id=current_user.id, asignacion=asignacion, actor=current_user,
        )
    except pi.ErrorProgramacion as error:
        return responder_error(params, error)
    from app.services.programacion_cohesion import verificar_perfil_instructor_competencia

    perfil_check = verificar_perfil_instructor_competencia(
        asignacion.instructor, asignacion.ficha, asignacion.competencia,
    )
    aviso_perfil = f" {perfil_check['mensaje']}" if perfil_check.get('mensaje') else ''
    cambio_inst = inst_anterior if (inst_anterior and inst_anterior.id != asignacion.instructor_id) else None
    alerta_exceso = _registrar_y_notificar(
        'editar',
        _resumen_cambio('Editó la asignación de', asignacion.instructor, asignacion.ficha, asignacion),
        asignacion=asignacion,
        ficha=asignacion.ficha,
        instructor=asignacion.instructor,
        instructor_anterior=cambio_inst,
        equipo_anterior=eq_anterior if cambio_inst else None,
        antes=antes,
        despues=snapshot_asignacion(asignacion),
        motivo=fuente.get('motivo'),
        rango_inicio=min(r_ini_eval, asignacion.fecha_inicio),
        rango_fin=max(r_fin_eval, asignacion.fecha_fin),
        estados_previos=estados_previos,
    )
    mensaje = f'Guardaste los cambios de la asignación.{_sufijo_alerta_exceso(alerta_exceso)}{aviso_perfil}'
    if es_peticion_inline():
        return _responder_inline(
            params, mensaje, asignacion_id=asignacion.id,
            undo={'tipo': 'restaurar_snapshot', 'asignacion_id': asignacion.id, 'snapshot': antes},
        )
    return responder_exito(params, mensaje)


@programacion_bp.route('/asignaciones/<int:asignacion_id>/eliminar', methods=['POST'])
@login_required
def eliminar_asignacion(asignacion_id):
    """Elimina una asignación autorizada (HTML o JSON)."""
    asignacion = _asignacion_autorizada(asignacion_id)
    fuente = (request.get_json(silent=True) or {}) if request.is_json else request.form
    params = _parametros_vista(fuente, desde_post=True)
    instructor = asignacion.instructor
    ficha = asignacion.ficha
    antes = snapshot_asignacion(asignacion)
    nombre = instructor.nombre
    r_ini, r_fin = asignacion.fecha_inicio, asignacion.fecha_fin
    estados_previos = capturar_estados_horas([instructor], r_ini, r_fin)
    pi.eliminar_asignacion(asignacion)
    _registrar_y_notificar(
        'eliminar',
        _resumen_cambio('Quitó la asignación de', instructor, ficha, None, antes),
        asignacion=None,
        ficha=ficha,
        instructor=instructor,
        antes=antes,
        motivo=fuente.get('motivo'),
        rango_inicio=r_ini,
        rango_fin=r_fin,
        estados_previos=estados_previos,
    )
    mensaje = f'Quitaste la asignación de {nombre}.'
    if es_peticion_inline():
        return _responder_inline(
            params, mensaje,
            undo={'tipo': 'recrear_snapshots', 'snapshots': [antes]},
        )
    return responder_exito(params, mensaje)


@programacion_bp.route('/asignaciones/<int:asignacion_id>/liberar-tramo', methods=['POST'])
@login_required
def liberar_tramo(asignacion_id):
    """Libera un tramo de fechas dentro de una asignación existente."""
    asignacion = _asignacion_autorizada(asignacion_id)
    fuente = (request.get_json(silent=True) or {}) if request.is_json else request.form
    params = _parametros_vista(fuente, desde_post=True)
    instructor = asignacion.instructor
    ficha = asignacion.ficha
    antes = snapshot_asignacion(asignacion)
    r_ini, r_fin = asignacion.fecha_inicio, asignacion.fecha_fin
    estados_previos = capturar_estados_horas([instructor], r_ini, r_fin)
    try:
        res = liberar_tramo_asignacion(
            asignacion,
            fuente.get('fecha_desde'),
            fuente.get('fecha_hasta'),
            creado_por_id=current_user.id,
        )
    except pi.ErrorProgramacion as error:
        return responder_error(params, error)
    restante = res['asignaciones'][0] if res['asignaciones'] else None
    extras = [a.id for a in res['asignaciones'][1:]]
    despues = snapshot_asignacion(restante) if restante else None
    rango_lib = f"{fuente.get('fecha_desde') or ''} al {fuente.get('fecha_hasta') or ''}"
    _registrar_y_notificar(
        'liberar_tramo',
        f'Liberó tramo ({rango_lib}) de {instructor.nombre} en ficha {ficha.codigo}.',
        asignacion=restante,
        ficha=ficha,
        instructor=instructor,
        antes=antes,
        despues=despues,
        motivo=fuente.get('motivo'),
        rango_inicio=r_ini,
        rango_fin=r_fin,
        estados_previos=estados_previos,
    )
    mensaje = _MENSAJES_LIBERAR[res['accion']]
    if es_peticion_inline():
        return _responder_inline(
            params, mensaje, asignacion_id=restante.id if restante else None,
            undo={
                'tipo': 'restaurar_snapshot',
                'asignacion_id': asignacion_id,
                'snapshot': antes,
                'eliminar_ids': extras,
            },
        )
    return responder_exito(params, mensaje)


@programacion_bp.route('/asignaciones/<int:asignacion_id>/reemplazar', methods=['POST'])
@login_required
def reemplazar_instructor(asignacion_id):
    """Reemplaza al instructor en toda la asignación o en un tramo indicado."""
    asignacion = _asignacion_autorizada(asignacion_id)
    fuente = (request.get_json(silent=True) or {}) if request.is_json else request.form
    params = _parametros_vista(fuente, desde_post=True)
    nuevo_id = _entero(fuente.get('nuevo_instructor_id')) or 0
    nuevo = db.session.get(Instructor, nuevo_id) if nuevo_id else None
    nombre_nuevo = nuevo.nombre if nuevo else 'el nuevo instructor'
    inst_anterior = asignacion.instructor
    eq_anterior = inst_anterior.equipo if inst_anterior else None
    ficha = asignacion.ficha
    antes = snapshot_asignacion(asignacion)
    r_ini, r_fin = asignacion.fecha_inicio, asignacion.fecha_fin
    estados_previos = capturar_estados_horas((inst_anterior, nuevo), r_ini, r_fin)
    try:
        autorizar_par(nuevo, ficha)
        res = reemplazar_instructor_asignacion(
            asignacion,
            fuente.get('nuevo_instructor_id'),
            fecha_desde=fuente.get('fecha_desde'),
            fecha_hasta=fuente.get('fecha_hasta'),
            es_apoyo_transversal=fuente.get('es_apoyo_transversal'),
            creado_por_id=current_user.id,
        )
    except pi.ErrorProgramacion as error:
        return responder_error(params, error)
    reemplazo = res['reemplazo']
    extras = [a.id for a in [reemplazo, *res.get('restantes', [])] if a.id != asignacion_id]
    alerta_exceso = _registrar_y_notificar(
        'reemplazar',
        f'Reemplazó a {inst_anterior.nombre} por {reemplazo.instructor.nombre} en ficha {ficha.codigo} '
        f'({reemplazo.fecha_inicio:%d/%m/%Y} al {reemplazo.fecha_fin:%d/%m/%Y}).',
        asignacion=reemplazo,
        ficha=ficha,
        instructor=reemplazo.instructor,
        instructor_anterior=inst_anterior,
        equipo_anterior=eq_anterior,
        antes=antes,
        despues=snapshot_asignacion(reemplazo),
        motivo=fuente.get('motivo'),
        rango_inicio=r_ini,
        rango_fin=r_fin,
        estados_previos=estados_previos,
    )
    mensaje = f'Reemplazaste el instructor por {nombre_nuevo} en el tramo elegido.{_sufijo_alerta_exceso(alerta_exceso)}'
    if es_peticion_inline():
        return _responder_inline(
            params, mensaje, asignacion_id=reemplazo.id,
            undo={
                'tipo': 'restaurar_snapshot',
                'asignacion_id': asignacion_id,
                'snapshot': antes,
                'eliminar_ids': extras,
            },
        )
    return responder_exito(params, mensaje)


registrar_rutas_gestion(programacion_bp)
registrar_rutas_tablero(programacion_bp, _registrar_y_notificar)

