"""Rutas JSON del tablero interactivo unificado de programación."""

from __future__ import annotations

from flask import abort, jsonify, request
from flask_login import current_user, login_required

from app import db
from app.models.instructor import Instructor
from app.models.programacion import AsignacionProgramacion
from app.routes.programacion_soporte import (
    _entero,
    autorizar_datos,
    autorizar_par,
    parametros_vista,
    responder_error,
)
from app.services import programacion_instructores as pi
from app.services.coordinacion_notificaciones import capturar_estados_horas
from app.services.permisos import puede_entrar_a_coordinacion, puede_programar
from app.services.programacion_historial import snapshot_asignacion
from app.services.programacion_tablero import construir_estado_tablero
from app.services.programacion_tablero_acciones import (
    duplicar_asignacion,
    ejecutar_deshacer,
    guardar_solo_dias_libres,
    intercambiar_asignaciones,
)


def _leer_payload() -> dict:
    if request.is_json:
        return request.get_json(silent=True) or {}
    datos = request.form.to_dict()
    if 'dias_semana' in request.form:
        datos['dias_semana'] = request.form.getlist('dias_semana')
    return datos


def _asignacion_o_error(asignacion_id: int) -> AsignacionProgramacion:
    asig = db.session.get(AsignacionProgramacion, asignacion_id)
    if not asig:
        abort(404)
    if not puede_programar(asig.instructor, asig.ficha):
        abort(403)
    return asig


def _params_payload(datos: dict) -> dict:
    return parametros_vista(datos, desde_post=True)


def registrar_rutas_tablero(bp, registrar_y_notificar) -> None:
    """Registra los endpoints JSON del tablero interactivo sin recarga de página."""

    @bp.route('/tablero', methods=['GET'])
    @login_required
    def estado_tablero():
        if not puede_entrar_a_coordinacion():
            abort(403)
        params = parametros_vista(request.args)
        return jsonify(construir_estado_tablero(current_user, params))

    @bp.route('/asignaciones/intercambiar', methods=['POST'])
    @login_required
    def intercambiar():
        if not puede_entrar_a_coordinacion():
            abort(403)
        datos = _leer_payload()
        params = _params_payload(datos)
        id_a = _entero(datos.get('asignacion_a_id')) or 0
        id_b = _entero(datos.get('asignacion_b_id')) or 0
        asig_a = _asignacion_o_error(id_a)
        asig_b = _asignacion_o_error(id_b)
        antes_a = snapshot_asignacion(asig_a)
        antes_b = snapshot_asignacion(asig_b)
        inst_a, inst_b = asig_a.instructor, asig_b.instructor
        r_ini = min(asig_a.fecha_inicio, asig_b.fecha_inicio)
        r_fin = max(asig_a.fecha_fin, asig_b.fecha_fin)
        estados_previos = capturar_estados_horas([inst_a, inst_b], r_ini, r_fin)
        try:
            autorizar_par(inst_b, asig_a.ficha)
            autorizar_par(inst_a, asig_b.ficha)
            intercambiar_asignaciones(
                asig_a, asig_b,
                permitir_traslape_ficha=datos.get('permitir_traslape_ficha'),
            )
        except pi.ErrorProgramacion as error:
            return responder_error(params, error)

        resumen = (
            f'Intercambió a {inst_a.nombre} (ficha {asig_a.ficha.codigo}) '
            f'y {inst_b.nombre} (ficha {asig_b.ficha.codigo}).'
        )
        registrar_y_notificar(
            'intercambiar',
            resumen,
            asignacion=asig_a,
            ficha=asig_a.ficha,
            instructor=asig_a.instructor,
            instructor_anterior=inst_a,
            equipo_anterior=inst_a.equipo if inst_a else None,
            antes={'a': antes_a, 'b': antes_b},
            despues={'a': snapshot_asignacion(asig_a), 'b': snapshot_asignacion(asig_b)},
            motivo=datos.get('motivo'),
            rango_inicio=r_ini,
            rango_fin=r_fin,
            estados_previos=estados_previos,
        )
        return jsonify(
            ok=True,
            mensaje=f'Intercambiaste a {inst_a.nombre} y {inst_b.nombre}.',
            undo={
                'tipo': 'deshacer_intercambio',
                'asignacion_a_id': asig_a.id,
                'asignacion_b_id': asig_b.id,
                'permitir_traslape_ficha': bool(antes_a.get('permitir_traslape_ficha') or antes_b.get('permitir_traslape_ficha')),
            },
            tablero=construir_estado_tablero(current_user, params),
        ), 200

    @bp.route('/asignaciones/<int:asignacion_id>/duplicar', methods=['POST'])
    @login_required
    def duplicar(asignacion_id: int):
        asignacion = _asignacion_o_error(asignacion_id)
        datos = _leer_payload()
        params = _params_payload(datos)
        inst_dest_id = _entero(datos.get('instructor_id')) or asignacion.instructor_id
        inst_dest = db.session.get(Instructor, inst_dest_id)
        f_ini_prev = pi.parsear_fecha(datos.get('fecha_inicio'))
        f_fin_prev = pi.parsear_fecha(datos.get('fecha_fin'))
        estados_previos = (
            capturar_estados_horas([inst_dest], f_ini_prev, f_fin_prev)
            if inst_dest and f_ini_prev and f_fin_prev else {}
        )
        try:
            autorizar_par(inst_dest, asignacion.ficha)
            copia = duplicar_asignacion(
                asignacion,
                datos.get('fecha_inicio'),
                datos.get('fecha_fin'),
                instructor_id=inst_dest_id,
                jornada=datos.get('jornada'),
                dias_semana=datos.get('dias_semana'),
                permitir_traslape_ficha=datos.get('permitir_traslape_ficha'),
                observacion=datos.get('observacion'),
                creado_por_id=current_user.id,
            )
        except pi.ErrorProgramacion as error:
            return responder_error(params, error)

        registrar_y_notificar(
            'duplicar',
            (
                f'Duplicó a {copia.instructor.nombre} en ficha {copia.ficha.codigo} '
                f'({copia.fecha_inicio:%d/%m/%Y} al {copia.fecha_fin:%d/%m/%Y}, {copia.jornada_etiqueta.lower()}).'
            ),
            asignacion=copia,
            ficha=copia.ficha,
            instructor=copia.instructor,
            despues=snapshot_asignacion(copia),
            motivo=datos.get('motivo'),
            rango_inicio=copia.fecha_inicio,
            rango_fin=copia.fecha_fin,
            estados_previos=estados_previos,
        )
        return jsonify(
            ok=True,
            mensaje=f'Duplicaste la asignación de {copia.instructor.nombre} en ficha {copia.ficha.codigo}.',
            asignacion_id=copia.id,
            undo={'tipo': 'eliminar_ids', 'ids': [copia.id]},
            tablero=construir_estado_tablero(current_user, params),
        ), 200

    @bp.route('/asignaciones/solo-libres', methods=['POST'])
    @login_required
    def crear_solo_libres():
        if not puede_entrar_a_coordinacion():
            abort(403)
        datos = _leer_payload()
        params = _params_payload(datos)
        inst_dest = db.session.get(Instructor, _entero(datos.get('instructor_id')) or 0)
        f_ini_prev = pi.parsear_fecha(datos.get('fecha_inicio'))
        f_fin_prev = f_ini_prev if datos.get('modo') == 'dia' else pi.parsear_fecha(datos.get('fecha_fin'))
        estados_previos = (
            capturar_estados_horas([inst_dest], f_ini_prev, f_fin_prev)
            if inst_dest and f_ini_prev and f_fin_prev else {}
        )
        try:
            autorizar_datos(datos)
            res = guardar_solo_dias_libres(datos, creado_por_id=current_user.id)
        except pi.ErrorProgramacion as error:
            return responder_error(params, error)

        creadas = res['asignaciones']
        primera = creadas[0]
        for asig in creadas:
            registrar_y_notificar(
                'crear',
                (
                    f'Programó a {asig.instructor.nombre} en ficha {asig.ficha.codigo} '
                    f'({asig.fecha_inicio:%d/%m/%Y} al {asig.fecha_fin:%d/%m/%Y}, {asig.jornada_etiqueta.lower()}).'
                ),
                asignacion=asig,
                ficha=asig.ficha,
                instructor=asig.instructor,
                despues=snapshot_asignacion(asig),
                motivo=datos.get('motivo') or 'Solo días libres',
                rango_inicio=asig.fecha_inicio,
                rango_fin=asig.fecha_fin,
                estados_previos=estados_previos,
            )
        omitidas = res['fechas_omitidas']
        mensaje = f'Programaste los días libres de {primera.instructor.nombre} en ficha {primera.ficha.codigo}.'
        if omitidas:
            mensaje += f' Se omitieron {len(omitidas)} día(s) ocupado(s).'
        return jsonify(
            ok=True,
            mensaje=mensaje,
            asignacion_ids=[a.id for a in creadas],
            omitidas=omitidas,
            undo={'tipo': 'eliminar_ids', 'ids': [a.id for a in creadas]},
            tablero=construir_estado_tablero(current_user, params),
        ), 200

    @bp.route('/deshacer', methods=['POST'])
    @login_required
    def deshacer():
        if not puede_entrar_a_coordinacion():
            abort(403)
        datos = _leer_payload()
        params = _params_payload(datos)
        operacion = datos.get('undo') if isinstance(datos.get('undo'), dict) else {}
        try:
            res = ejecutar_deshacer(
                operacion,
                current_user.id,
                autorizar_asig_fn=lambda a: _asignacion_o_error(a.id),
                autorizar_datos_fn=autorizar_datos,
            )
        except pi.ErrorProgramacion as error:
            return responder_error(params, error)

        asig = res['asignacion']
        registrar_y_notificar(
            'editar' if asig is not None else 'eliminar',
            res['mensaje'],
            asignacion=asig,
            ficha=asig.ficha if asig else None,
            instructor=asig.instructor if asig else None,
            despues=snapshot_asignacion(asig) if asig else None,
            motivo='Deshacer acción reciente',
        )
        return jsonify(
            ok=True,
            mensaje=res['mensaje'],
            tablero=construir_estado_tablero(current_user, params),
        ), 200
