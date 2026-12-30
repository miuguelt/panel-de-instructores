"""Rutas complementarias de programación: cambios recientes, copia de periodo y exportación Excel."""

from __future__ import annotations

import io

from flask import abort, flash, jsonify, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from app.routes.programacion_soporte import (
    _entero,
    equipos_del_usuario,
    fichas_visibles,
    parametros_vista,
    quiere_json,
    rango_de_vista,
    responder_error,
    titulo_de_rango,
    url_calendario,
)
from app.services import programacion_instructores as pi
from app.services.permisos import coordinacion_required, puede_entrar_a_coordinacion
from app.services.programacion_copia import copiar_programacion_periodo
from app.services.programacion_excel import exportar_programacion_xlsx
from app.services.programacion_historial import (
    contar_cambios_pendientes,
    listar_cambios_programacion,
    marcar_cambio_revisado,
    marcar_cambios_revisados,
)
from app.services.programacion_perspectivas import (
    construir_perspectiva_equipos,
    construir_perspectiva_programas,
    semanas_del_mes,
)


def _url_cambios(equipo_id: int | None = None, solo_pendientes: bool = False) -> str:
    return url_for(
        'programacion.cambios_recientes',
        equipo=equipo_id or None,
        solo_pendientes='1' if solo_pendientes else None,
    )


def registrar_rutas_gestion(bp) -> None:
    """Registra historial de cambios, revisión ligera, copia de periodo y Excel en `bp`."""

    @bp.route('/cambios', methods=['GET'])
    @login_required
    def cambios_recientes():
        if not puede_entrar_a_coordinacion():
            abort(403)
        equipo_id = _entero(request.args.get('equipo'))
        solo_pendientes = request.args.get('solo_pendientes') == '1'
        cambios = listar_cambios_programacion(
            current_user,
            equipo_id=equipo_id,
            solo_pendientes=solo_pendientes,
        )
        return render_template(
            'programacion/cambios.html',
            cambios=cambios,
            equipos=equipos_del_usuario(),
            equipo_filtro=equipo_id,
            solo_pendientes=solo_pendientes,
            total_pendientes=contar_cambios_pendientes(current_user),
        )

    @bp.route('/cambios/<int:cambio_id>/revisar', methods=['POST'])
    @login_required
    @coordinacion_required
    def revisar_cambio(cambio_id: int):
        cambio = marcar_cambio_revisado(cambio_id, current_user)
        if cambio is None:
            abort(404)
        flash('Cambio marcado como revisado.', 'success')
        equipo_id = _entero(request.form.get('equipo'))
        solo_pendientes = request.form.get('solo_pendientes') == '1'
        volver = request.form.get('volver')
        if volver == 'tablero':
            return redirect(url_for('coordinacion_tablero.inicio'))
        return redirect(_url_cambios(equipo_id, solo_pendientes))

    @bp.route('/cambios/revisar-todos', methods=['POST'])
    @login_required
    @coordinacion_required
    def revisar_todos_cambios():
        equipo_id = _entero(request.form.get('equipo'))
        total = marcar_cambios_revisados(current_user, equipo_id=equipo_id)
        if total:
            flash(f'Marcaste {total} cambio(s) como revisado(s).', 'success')
        else:
            flash('No había cambios pendientes por revisar.', 'info')
        return redirect(_url_cambios(equipo_id, False))

    @bp.route('/copiar', methods=['POST'])
    @login_required
    def copiar_periodo():
        if not puede_entrar_a_coordinacion():
            abort(403)
        params = parametros_vista(request.form, desde_post=True)
        modo = request.form.get('modo_copia') or params['vista']
        equipo_copia = _entero(request.form.get('equipo_copia'))
        try:
            res = copiar_programacion_periodo(
                current_user,
                modo=modo,
                origen_fecha=request.form.get('origen_fecha'),
                destino_fecha=request.form.get('destino_fecha'),
                equipo_id=equipo_copia,
                motivo=request.form.get('motivo'),
            )
        except pi.ErrorProgramacion as error:
            return responder_error(params, error)
        if res['creadas']:
            mensaje = f"Copiaste {res['creadas']} asignación(es) al nuevo periodo."
            if res['omitidas']:
                mensaje += f" Se omitieron {res['omitidas']} por choque o festivo."
            categoria = 'warning' if res['omitidas'] else 'success'
        else:
            mensaje = (
                f"No se crearon asignaciones nuevas; se omitieron {res['omitidas']} "
                'por choque o falta de días hábiles.'
            )
            categoria = 'warning'
        flash(mensaje, categoria)
        destino = url_calendario(
            {**params, 'vista': modo, 'fecha': res['destino_desde']},
            fecha=res['destino_desde'],
        )
        if quiere_json():
            return jsonify(
                ok=True,
                redirect=destino,
                creadas=res['creadas'],
                omitidas=res['omitidas'],
                detalle_omitidas=res['detalle_omitidas'],
            ), 200
        return redirect(destino)

    @bp.route('/exportar.xlsx', methods=['GET'])
    @login_required
    def exportar_excel():
        if not puede_entrar_a_coordinacion():
            abort(403)
        params = parametros_vista(request.args)
        desde, hasta, _, _ = rango_de_vista(params['vista'], params['fecha'])
        instructores, propios = pi.instructores_visibles(current_user, desde, hasta, params['equipo'])
        filas = pi.ocupacion(instructores, desde, hasta)
        dias = pi.dias_del_rango(desde, hasta)
        semanas = semanas_del_mes(desde, hasta, dias)
        grupos = construir_perspectiva_equipos(filas, semanas, propios)
        perspectiva_programas = construir_perspectiva_programas(
            fichas_visibles(params['equipo']), desde, hasta, semanas, programa_filtro=params['programa'],
        )
        titulo = titulo_de_rango(params['vista'], desde, hasta)
        contenido = exportar_programacion_xlsx(titulo, desde, hasta, filas, grupos, perspectiva_programas)
        nombre = f'Programacion_{desde:%Y%m%d}_{hasta:%Y%m%d}.xlsx'
        return send_file(
            io.BytesIO(contenido),
            as_attachment=True,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            download_name=nombre,
        )
