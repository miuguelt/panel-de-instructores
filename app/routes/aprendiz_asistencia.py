"""Ruta de asistencia delegada para el aprendiz administrador."""

from __future__ import annotations
from app.helpers import fecha_hoy_colombia

from datetime import date

from flask import current_app, flash, redirect, render_template, request, url_for

from app import limiter
from app.models.aprendiz import Aprendiz
from app.models.asistencia import CAUSALES_JUSTIFICADAS, ESTADOS_ASISTENCIA, SesionAsistencia
from app.models.ficha import Ficha
from app.services.asistencia import guardar_asistencia
from app.services.cortes import corte_actual
from app.services.permisos import aprendiz_de_sesion, puede_administrar_ficha_como_aprendiz
from app.services.ranking import actualizar_participacion_ficha


def registrar_ruta_asistencia_aprendiz(aprendiz_bp):
    @aprendiz_bp.route('/<int:ficha_id>/asistencia/gestionar', methods=['GET', 'POST'])
    @limiter.limit('60 per minute')
    def asistencia_admin(ficha_id):
        from app.routes import aprendiz as mod_aprendiz

        ficha = mod_aprendiz.db.session.get(Ficha, ficha_id)
        actor = aprendiz_de_sesion(ficha_id) if puede_administrar_ficha_como_aprendiz(ficha_id) else None
        if not ficha or not actor:
            flash('Esta herramienta solo está disponible para el aprendiz administrador.', 'error')
            return redirect(url_for('aprendiz.panel', ficha_id=ficha_id))

        fecha_str = request.values.get('fecha', fecha_hoy_colombia().isoformat())
        try:
            fecha = date.fromisoformat(fecha_str)
        except (TypeError, ValueError):
            flash('La fecha de la sesión no tiene un formato válido.', 'error')
            return redirect(url_for('aprendiz.asistencia_admin', ficha_id=ficha_id))

        corte = corte_actual(ficha_id)
        corte_id = corte.id if corte else None
        aprendices = Aprendiz.query_llamado_lista(ficha_id).order_by(Aprendiz.apellidos, Aprendiz.nombre).all()
        if request.method == 'POST':
            estados_validos = {v for v, _ in ESTADOS_ASISTENCIA}
            causales_validas = {v for v, _ in CAUSALES_JUSTIFICADAS}
            registros = {}
            for ap in aprendices:
                estado = request.form.get(f'asistencia_{ap.id}')
                causal = request.form.get(f'causal_{ap.id}', '').strip()
                if estado not in estados_validos:
                    flash(f'Selecciona la asistencia de {ap.nombre_completo}.', 'error')
                    return redirect(url_for('aprendiz.asistencia_admin', ficha_id=ficha_id, fecha=fecha.isoformat()))
                if estado in ('FALTA_JUSTIFICADA', 'EXCUSA_MEDICA') and causal not in causales_validas:
                    flash(f'Selecciona una causal válida para {ap.nombre_completo}.', 'error')
                    return redirect(url_for('aprendiz.asistencia_admin', ficha_id=ficha_id, fecha=fecha.isoformat()))
                registros[ap.id] = (estado, causal if estado in ('FALTA_JUSTIFICADA', 'EXCUSA_MEDICA') else None)

            from app.services.ambientes_horarios import ambiente_hoy_para_ficha, jornada_actual_colombia
            amb_info = ambiente_hoy_para_ficha(ficha, fecha)
            jornada = amb_info.get('jornada') or jornada_actual_colombia()
            amb_id = amb_info.get('ambiente_id') or ficha.ambiente_id
            metadatos = {
                'jornada': jornada,
                'ambiente_id': amb_id,
                'ambiente_programado_id': amb_info.get('ambiente_id'),
                'cambio_ambiente': False,
            }
            try:
                guardar_asistencia(
                    ficha_id, fecha, registros, corte_id=corte_id, metadatos_sesion=metadatos,
                )
            except Exception:
                mod_aprendiz.db.session.rollback()
                current_app.logger.exception('Error al guardar asistencia delegada para ficha %s', ficha_id)
                flash('No fue posible guardar el llamado a lista. Inténtalo de nuevo.', 'error')
            else:
                if current_app.config.get('IMPORTACIONES_ASINCRONAS'):
                    try:
                        from app.services.importacion_jobs import encolar_indicadores_ficha
                        encolar_indicadores_ficha(ficha_id, ficha.instructor_id)
                    except Exception:
                        mod_aprendiz.db.session.rollback()
                else:
                    for fn, kw in (
                        (mod_aprendiz.actualizar_alertas_ficha, {}),
                        (actualizar_participacion_ficha, {'corte_id': corte_id}),
                    ):
                        try:
                            fn(ficha_id, **kw)
                        except Exception:
                            mod_aprendiz.db.session.rollback()
                flash('Llamado a lista guardado correctamente.', 'success')
            return redirect(url_for('aprendiz.asistencia_admin', ficha_id=ficha_id, fecha=fecha.isoformat()))

        consulta_sesion = SesionAsistencia.query.filter_by(ficha_id=ficha_id, fecha=fecha)
        if corte_id is None:
            consulta_sesion = consulta_sesion.filter(SesionAsistencia.corte_id.is_(None))
        else:
            consulta_sesion = consulta_sesion.filter(SesionAsistencia.corte_id == corte_id)
        sesion = consulta_sesion.order_by(SesionAsistencia.id.desc()).first()
        registros_map = {r.aprendiz_id: r for r in sesion.registros} if sesion else {}
        return render_template(
            'aprendiz/asistencia.html',
            ficha=ficha, actor=actor, aprendices=aprendices, registros_map=registros_map,
            fecha_actual=fecha.isoformat(), estados_asistencia=ESTADOS_ASISTENCIA, causales_justificadas=CAUSALES_JUSTIFICADAS,
        )
