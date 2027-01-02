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

    @bp.route('/complementarias', methods=['GET', 'POST'])
    @login_required
    def complementarias():
        from app.helpers import fecha_hoy_colombia
        from app.models.instructor import Instructor
        from app.models.programacion import TIPOS_ACTIVIDAD_COMPLEMENTARIA
        from app.services.programacion_complementarias import (
            TOPE_COMPLEMENTARIAS_SEMANA,
            horas_complementarias_en_semana,
            listar_complementarias,
            registrar_actividad_complementaria,
        )

        es_gestor = bool(current_user.es_coordinacion)
        if request.method == 'POST':
            if not es_gestor:
                abort(403)
            inst_id = _entero(request.form.get('instructor_id')) or 0
            try:
                registrar_actividad_complementaria(inst_id, request.form.to_dict(), actor_id=current_user.id)
                flash('Actividad complementaria registrada correctamente.', 'success')
            except pi.ErrorProgramacion as error:
                flash(str(error), 'error')
            return redirect(url_for('programacion.complementarias', instructor_id=inst_id or None))

        inst_filtro = _entero(request.args.get('instructor_id')) if es_gestor else current_user.id
        hoy = fecha_hoy_colombia()
        actividades = listar_complementarias(instructor_id=inst_filtro)
        instructores = (
            Instructor.query.filter(Instructor.activo.is_(True))
            .order_by(Instructor.nombre).all()
            if es_gestor else [current_user]
        )
        resumen_semana = (
            horas_complementarias_en_semana(inst_filtro, hoy) if inst_filtro else None
        )
        return render_template(
            'programacion/complementarias.html',
            actividades=actividades,
            instructores=instructores,
            instructor_filtro=inst_filtro,
            tipos=TIPOS_ACTIVIDAD_COMPLEMENTARIA,
            tope_semanal=TOPE_COMPLEMENTARIAS_SEMANA,
            resumen_semana=resumen_semana,
            es_gestor=es_gestor,
            hoy=hoy,
        )

    @bp.route('/complementarias/<int:actividad_id>/eliminar', methods=['POST'])
    @login_required
    @coordinacion_required
    def eliminar_complementaria(actividad_id: int):
        from app.services.programacion_complementarias import eliminar_actividad_complementaria

        if not eliminar_actividad_complementaria(actividad_id):
            abort(404)
        flash('Actividad complementaria eliminada.', 'success')
        return redirect(url_for('programacion.complementarias'))

    @bp.route('/reporte-ops', methods=['GET'])
    @login_required
    @coordinacion_required
    def reporte_ops():
        from app.helpers import fecha_hoy_colombia
        from app.services.programacion_ops_reporte import construir_reporte_ops_mensual

        hoy = fecha_hoy_colombia()
        anio = _entero(request.args.get('anio')) or hoy.year
        mes = _entero(request.args.get('mes')) or hoy.month
        equipo_id = _entero(request.args.get('equipo'))
        reporte = construir_reporte_ops_mensual(anio, mes, equipo_id=equipo_id)
        return render_template(
            'programacion/reporte_ops.html',
            reporte=reporte,
            equipos=equipos_del_usuario(),
            equipo_filtro=equipo_id,
        )

    @bp.route('/reporte-ops.xlsx', methods=['GET'])
    @login_required
    @coordinacion_required
    def reporte_ops_excel():
        from app.helpers import fecha_hoy_colombia
        from app.services.programacion_ops_reporte import (
            construir_reporte_ops_mensual,
            exportar_reporte_ops_excel,
        )

        hoy = fecha_hoy_colombia()
        anio = _entero(request.args.get('anio')) or hoy.year
        mes = _entero(request.args.get('mes')) or hoy.month
        equipo_id = _entero(request.args.get('equipo'))
        reporte = construir_reporte_ops_mensual(anio, mes, equipo_id=equipo_id)
        contenido = exportar_reporte_ops_excel(reporte)
        nombre = f"Ejecucion_OPS_{reporte['anio']}_{reporte['mes']:02d}.xlsx"
        return send_file(
            io.BytesIO(contenido),
            as_attachment=True,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            download_name=nombre,
        )

    @bp.route('/asistente', methods=['GET'])
    @login_required
    def asistente():
        from datetime import date, timedelta
        from app.helpers import fecha_hoy_colombia
        from app.models.programacion import JORNADAS
        from app.services.permisos import puede_entrar_a_coordinacion
        from app.services.programacion_asistente import construir_radar_brechas_asistente

        if not puede_entrar_a_coordinacion(current_user):
            abort(403)
        hoy = fecha_hoy_colombia()
        try:
            desde = date.fromisoformat(request.args.get('desde') or hoy.isoformat())
        except ValueError:
            desde = hoy
        try:
            hasta = date.fromisoformat(request.args.get('hasta') or (desde + timedelta(days=13)).isoformat())
        except ValueError:
            hasta = desde + timedelta(days=13)
        jornada = request.args.get('jornada') if request.args.get('jornada') in JORNADAS else 'manana'
        equipo_id = _entero(request.args.get('equipo'))
        ficha_id = _entero(request.args.get('ficha_id'))
        competencia = (request.args.get('competencia') or '').strip() or None
        panel = construir_radar_brechas_asistente(
            current_user, desde, hasta, equipo_id=equipo_id, ficha_id=ficha_id,
            competencia=competencia, jornada=jornada,
        )
        return render_template(
            'programacion/asistente.html',
            panel=panel,
            jornadas=JORNADAS,
            equipos=equipos_del_usuario(),
            equipo_filtro=equipo_id,
        )

    @bp.route('/asistente/aplicar', methods=['POST'])
    @login_required
    def asistente_aplicar():
        from app import db
        from app.models.ficha import Ficha
        from app.models.instructor import Instructor
        from app.services.permisos import puede_programar
        from app.services.programacion_base import ErrorProgramacion
        from app.services.programacion_instructores import guardar_asignacion

        ficha_id = _entero(request.form.get('ficha_id'))
        inst_id = _entero(request.form.get('instructor_id'))
        ficha = db.session.get(Ficha, ficha_id) if ficha_id else None
        inst = db.session.get(Instructor, inst_id) if inst_id else None
        if not ficha or not inst or not puede_programar(inst, ficha, current_user):
            abort(403)
        try:
            guardar_asignacion(
                {
                    'instructor_id': inst.id,
                    'ficha_id': ficha.id,
                    'ambiente_id': request.form.get('ambiente_id') or '',
                    'competencia': request.form.get('competencia') or '',
                    'es_apoyo_transversal': request.form.get('es_apoyo_transversal') or '',
                    'fecha_inicio': request.form.get('fecha_inicio'),
                    'fecha_fin': request.form.get('fecha_fin'),
                    'jornada': request.form.get('jornada') or 'manana',
                    'dias_semana': request.form.getlist('dias_semana') or ['0', '1', '2', '3', '4'],
                },
                creado_por_id=current_user.id,
                actor=current_user,
            )
            flash(f'Asignación creada para {inst.nombre} en ficha {ficha.codigo}.', 'success')
        except ErrorProgramacion as exc:
            flash(str(exc), 'error')
        return redirect(url_for(
            'programacion.asistente',
            ficha_id=ficha.id,
            desde=request.form.get('fecha_inicio'),
            hasta=request.form.get('fecha_fin'),
            jornada=request.form.get('jornada') or 'manana',
        ))

