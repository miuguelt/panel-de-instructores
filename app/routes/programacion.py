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
from app.routes.programacion_gestion import registrar_rutas_gestion
from app.services import programacion_instructores as pi
from app.services.coordinacion_notificaciones import notificar_cambio_programacion
from app.services.permisos import ids_equipos_liderados, puede_entrar_a_coordinacion, puede_programar
from app.services.programacion_copia import sugerir_origen_periodo
from app.services.programacion_historial import (
    contar_cambios_pendientes,
    ids_asignaciones_con_cambios_pendientes,
    registrar_cambio_programacion,
    snapshot_asignacion,
)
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
) -> None:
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
    db.session.commit()


def _ordenar_para_lider(items, propios_ids: set[int]):
    return sorted(items, key=lambda item: (0 if item.equipo_id in propios_ids else 1))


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
        instructores_form=instructores_form,
        fichas=fichas,
        equipos_propios_ids=propios_lider,
        cambios_pendientes_ids=cambios_pendientes_ids,
        total_cambios_pendientes=contar_cambios_pendientes(current_user),
        origen_copia_sugerido=sugerir_origen_periodo(params['vista'], desde),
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
        cambios_pendientes_ids=set(), total_cambios_pendientes=0,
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
    _registrar_y_notificar(
        'crear',
        _resumen_cambio('Programó a', asignacion.instructor, asignacion.ficha, asignacion),
        asignacion=asignacion,
        ficha=asignacion.ficha,
        instructor=asignacion.instructor,
        despues=snapshot_asignacion(asignacion),
        motivo=request.form.get('motivo'),
    )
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
    antes = snapshot_asignacion(asignacion)
    inst_anterior = asignacion.instructor
    eq_anterior = inst_anterior.equipo if inst_anterior else None
    try:
        autorizar_datos(datos)
        pi.guardar_asignacion(datos, creado_por_id=current_user.id, asignacion=asignacion)
    except pi.ErrorProgramacion as error:
        return responder_error(params, error)
    cambio_inst = inst_anterior if (inst_anterior and inst_anterior.id != asignacion.instructor_id) else None
    _registrar_y_notificar(
        'editar',
        _resumen_cambio('Editó la asignación de', asignacion.instructor, asignacion.ficha, asignacion),
        asignacion=asignacion,
        ficha=asignacion.ficha,
        instructor=asignacion.instructor,
        instructor_anterior=cambio_inst,
        equipo_anterior=eq_anterior if cambio_inst else None,
        antes=antes,
        despues=snapshot_asignacion(asignacion),
        motivo=request.form.get('motivo'),
    )
    return responder_exito(params, 'Guardaste los cambios de la asignación.')


@programacion_bp.route('/asignaciones/<int:asignacion_id>/eliminar', methods=['POST'])
@login_required
def eliminar_asignacion(asignacion_id):
    """Elimina una asignación autorizada (HTML o JSON)."""
    asignacion = _asignacion_autorizada(asignacion_id)
    params = _parametros_vista(request.form, desde_post=True)
    instructor = asignacion.instructor
    ficha = asignacion.ficha
    antes = snapshot_asignacion(asignacion)
    nombre = instructor.nombre
    pi.eliminar_asignacion(asignacion)
    _registrar_y_notificar(
        'eliminar',
        _resumen_cambio('Quitó la asignación de', instructor, ficha, None, antes),
        asignacion=None,
        ficha=ficha,
        instructor=instructor,
        antes=antes,
        motivo=request.form.get('motivo'),
    )
    return responder_exito(params, f'Quitaste la asignación de {nombre}.')


@programacion_bp.route('/asignaciones/<int:asignacion_id>/liberar-tramo', methods=['POST'])
@login_required
def liberar_tramo(asignacion_id):
    """Libera un tramo de fechas dentro de una asignación existente."""
    asignacion = _asignacion_autorizada(asignacion_id)
    params = _parametros_vista(request.form, desde_post=True)
    instructor = asignacion.instructor
    ficha = asignacion.ficha
    antes = snapshot_asignacion(asignacion)
    try:
        res = liberar_tramo_asignacion(
            asignacion,
            request.form.get('fecha_desde'),
            request.form.get('fecha_hasta'),
            creado_por_id=current_user.id,
        )
    except pi.ErrorProgramacion as error:
        return responder_error(params, error)
    restante = res['asignaciones'][0] if res['asignaciones'] else None
    despues = snapshot_asignacion(restante) if restante else None
    rango_lib = f"{request.form.get('fecha_desde') or ''} al {request.form.get('fecha_hasta') or ''}"
    _registrar_y_notificar(
        'liberar_tramo',
        f'Liberó tramo ({rango_lib}) de {instructor.nombre} en ficha {ficha.codigo}.',
        asignacion=restante,
        ficha=ficha,
        instructor=instructor,
        antes=antes,
        despues=despues,
        motivo=request.form.get('motivo'),
    )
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
    inst_anterior = asignacion.instructor
    eq_anterior = inst_anterior.equipo if inst_anterior else None
    ficha = asignacion.ficha
    antes = snapshot_asignacion(asignacion)
    try:
        autorizar_par(nuevo, ficha)
        res = reemplazar_instructor_asignacion(
            asignacion,
            request.form.get('nuevo_instructor_id'),
            fecha_desde=request.form.get('fecha_desde'),
            fecha_hasta=request.form.get('fecha_hasta'),
            es_apoyo_transversal=request.form.get('es_apoyo_transversal'),
            creado_por_id=current_user.id,
        )
    except pi.ErrorProgramacion as error:
        return responder_error(params, error)
    reemplazo = res['reemplazo']
    _registrar_y_notificar(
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
        motivo=request.form.get('motivo'),
    )
    return responder_exito(params, f'Reemplazaste el instructor por {nombre_nuevo} en el tramo elegido.')


registrar_rutas_gestion(programacion_bp)

