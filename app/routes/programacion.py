"""Calendario de programación de instructores para coordinación y líderes de equipo."""

from __future__ import annotations

from datetime import date

from flask import Blueprint, abort, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.orm import joinedload

from app import db
from app.models.ficha import Ficha
from app.models.instructor import Instructor
from app.models.programacion import DIAS_SEMANA, JORNADAS, AsignacionProgramacion
from app.routes.programacion_soporte import (
    NOMBRES_MES,
    VISTAS,
    _entero,
    autorizar_datos,
    autorizar_par,
    equipos_del_usuario,
    fichas_visibles,
    normalizar_disponibilidad,
    parametros_vista,
    rango_de_vista,
    responder_error,
    responder_exito,
    titulo_de_rango,
    url_calendario,
)
from app.services import programacion_instructores as pi
from app.services.permisos import puede_entrar_a_coordinacion, puede_programar
from app.services.programacion_perspectivas import (
    PERSPECTIVAS,
    construir_matriz_jornadas,
    construir_perspectiva_equipos,
    construir_perspectiva_general,
    construir_perspectiva_programas,
    semanas_del_mes,
)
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


@programacion_bp.route('/', methods=['GET'])
@login_required
def calendario():
    """Vista panorámica: perspectivas mensual/semanal, disponibilidad y programación."""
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
    return render_template(
        'programacion/calendario.html',
        params=params, desde=desde, hasta=hasta, anterior=anterior, siguiente=siguiente,
        titulo_rango=titulo_de_rango(params['vista'], desde, hasta),
        dias=dias, semanas=semanas, grupos=grupos,
        perspectiva_general=perspectiva_general,
        perspectiva_programas=perspectiva_programas,
        matriz_jornadas=matriz_jornadas,
        programas_filtro=perspectiva_programas['programas_disponibles'],
        alertas=pi.alertas(filas), resumen=pi.resumen(filas), equipos=equipos_del_usuario(),
        instructores_form=(
            Instructor.query.options(joinedload(Instructor.equipo))
            .filter(Instructor.activo.is_(True), Instructor.rol != 'coordinacion')
            .order_by(Instructor.nombre).all()
        ),
        fichas=Ficha.query.options(joinedload(Ficha.equipo)).order_by(Ficha.codigo).all(),
        dias_semana=DIAS_SEMANA, jornadas=JORNADAS, hoy=date.today(), puede_programar=puede_programar,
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
        AsignacionProgramacion.query
        .filter(AsignacionProgramacion.instructor_id == current_user.id,
                AsignacionProgramacion.fecha_fin >= date.today())
        .order_by(AsignacionProgramacion.fecha_inicio).limit(20).all()
    )
    return render_template(
        'programacion/mi_programacion.html',
        params=params, desde=desde, hasta=hasta, anterior=anterior, siguiente=siguiente,
        titulo_rango=titulo_de_rango('semana', desde, hasta),
        dias=pi.dias_del_rango(desde, hasta), fila=fila, proximas=proximas, hoy=date.today(),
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
        alertas=pi.alertas(filas), resumen=pi.resumen(filas), equipos=[equipo],
        dias_semana=DIAS_SEMANA, hoy=date.today(), puede_programar=None,
    )


@programacion_bp.route('/fichas/<int:ficha_id>/competencias', methods=['GET'])
@login_required
def competencias_ficha(ficha_id):
    """Lista las competencias conocidas de la ficha en formato JSON."""
    if not puede_entrar_a_coordinacion():
        abort(403)
    if not db.session.get(Ficha, ficha_id):
        abort(404)
    return jsonify(pi.competencias_de_ficha(ficha_id))


@programacion_bp.route('/disponibilidad', methods=['GET'])
@login_required
def disponibilidad():
    """Consulta inmediata de disponibilidad y conflictos por instructor en un rango."""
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
        )
    except pi.ErrorProgramacion as error:
        return jsonify(valido=False, error=str(error), instructores={})
    return jsonify(normalizar_disponibilidad(res))


def _datos_formulario() -> dict:
    datos = request.form.to_dict()
    datos['dias_semana'] = request.form.getlist('dias_semana')
    return datos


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
    params = _parametros_vista(request.form, desde_post=True)
    datos = _datos_formulario()
    try:
        autorizar_datos(datos)
        asignacion = pi.guardar_asignacion(datos, creado_por_id=current_user.id)
    except pi.ErrorProgramacion as error:
        return responder_error(params, error)
    fecha_destino = asignacion.fecha_inicio if params['vista'] == 'semana' else None
    return responder_exito(
        params,
        f'Programaste a {asignacion.instructor.nombre} en la ficha {asignacion.ficha.codigo}.',
        fecha=fecha_destino,
    )


@programacion_bp.route('/asignaciones/<int:asignacion_id>', methods=['POST'])
@login_required
def editar_asignacion(asignacion_id):
    """Actualiza una asignación existente (HTML o JSON)."""
    asignacion = _asignacion_autorizada(asignacion_id)
    params = _parametros_vista(request.form, desde_post=True)
    datos = _datos_formulario()
    try:
        autorizar_datos(datos)
        pi.guardar_asignacion(datos, creado_por_id=current_user.id, asignacion=asignacion)
    except pi.ErrorProgramacion as error:
        return responder_error(params, error)
    return responder_exito(params, 'Guardaste los cambios de la asignación.')


@programacion_bp.route('/asignaciones/<int:asignacion_id>/eliminar', methods=['POST'])
@login_required
def eliminar_asignacion(asignacion_id):
    """Elimina una asignación autorizada (HTML o JSON)."""
    asignacion = _asignacion_autorizada(asignacion_id)
    params = _parametros_vista(request.form, desde_post=True)
    nombre = asignacion.instructor.nombre
    pi.eliminar_asignacion(asignacion)
    return responder_exito(params, f'Quitaste la asignación de {nombre}.')


@programacion_bp.route('/asignaciones/<int:asignacion_id>/liberar-tramo', methods=['POST'])
@login_required
def liberar_tramo(asignacion_id):
    """Libera un tramo de fechas dentro de una asignación existente."""
    asignacion = _asignacion_autorizada(asignacion_id)
    params = _parametros_vista(request.form, desde_post=True)
    try:
        res = liberar_tramo_asignacion(
            asignacion,
            request.form.get('fecha_desde'),
            request.form.get('fecha_hasta'),
            creado_por_id=current_user.id,
        )
    except pi.ErrorProgramacion as error:
        return responder_error(params, error)
    return responder_exito(params, _MENSAJES_LIBERAR[res['accion']])


@programacion_bp.route('/asignaciones/<int:asignacion_id>/reemplazar', methods=['POST'])
@login_required
def reemplazar_instructor(asignacion_id):
    """Reemplaza al instructor en toda la asignación o en un tramo indicado."""
    asignacion = _asignacion_autorizada(asignacion_id)
    params = _parametros_vista(request.form, desde_post=True)
    nuevo_id = _entero(request.form.get('nuevo_instructor_id')) or 0
    nuevo = db.session.get(Instructor, nuevo_id) if nuevo_id else None
    nombre_nuevo = nuevo.nombre if nuevo else 'el nuevo instructor'
    try:
        autorizar_par(nuevo, asignacion.ficha)
        reemplazar_instructor_asignacion(
            asignacion,
            request.form.get('nuevo_instructor_id'),
            fecha_desde=request.form.get('fecha_desde'),
            fecha_hasta=request.form.get('fecha_hasta'),
            es_apoyo_transversal=request.form.get('es_apoyo_transversal'),
            creado_por_id=current_user.id,
        )
    except pi.ErrorProgramacion as error:
        return responder_error(params, error)
    return responder_exito(params, f'Reemplazaste el instructor por {nombre_nuevo} en el tramo elegido.')
