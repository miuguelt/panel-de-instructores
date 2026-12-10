"""Lógica de persistencia para entregas de evidencias y planes del aprendiz."""

from __future__ import annotations

from datetime import datetime

from flask import current_app
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.models.grupo import Grupo
from app.models.tarea import Entrega
from app.services.archivos import ArchivoService, ErrorArchivo, TiposCarpeta


def procesar_subida_evidencia(ficha, aprendiz, tarea, form, files, mod_aprendiz):
    """Guarda o actualiza la entrega de una tarea para el aprendiz o su grupo."""
    ficha_id = ficha.id
    if tarea.es_actividad_clase:
        return 'Esta actividad se revisa en clase; no requiere que subas nada.', 'error'

    grupo_entrega = None
    if tarea.es_grupal:
        grupos_aprendiz = {
            g.id for g in aprendiz.grupos_asignados.filter(Grupo.activo.is_(True), Grupo.ficha_id == ficha_id).all()
        }
        grupo_entrega = next((g for g in tarea.grupos if g.id in grupos_aprendiz), None)
        if not grupo_entrega:
            return 'Esta tarea no está asignada a un grupo activo tuyo.', 'error'

    enlace_repo = form.get('enlace_repositorio', '').strip()
    archivo = files.get('archivo_evidencia')
    consulta = Entrega.query.filter_by(tarea_id=tarea.id)
    consulta = consulta.filter_by(grupo_id=grupo_entrega.id) if grupo_entrega else consulta.filter_by(aprendiz_id=aprendiz.id)
    entrega_existente = consulta.order_by(Entrega.fecha_entrega.desc(), Entrega.id.desc()).first()

    tiene_archivo_previo = bool(entrega_existente and entrega_existente.archivo_url)
    tiene_nuevo_archivo = bool(archivo and archivo.filename)
    tiene_archivo = tiene_nuevo_archivo or tiene_archivo_previo

    if tarea.requiere_archivo and not tiene_archivo:
        return 'Esta tarea requiere adjuntar un archivo de evidencia.', 'error'
    if not tiene_archivo and not enlace_repo:
        return 'Debes subir un archivo o indicar un enlace.', 'error'

    archivo_url = None
    archivo_url_previo = entrega_existente.archivo_url if entrega_existente else None
    if tiene_nuevo_archivo:
        try:
            resultado = ArchivoService.guardar(
                archivo=archivo,
                carpeta=TiposCarpeta.ENTREGAS,
                subcarpeta=(
                    f'ficha_{ficha_id}/instructor_{tarea.instructor_id}/'
                    f'{"grupo_" + str(grupo_entrega.id) if grupo_entrega else "aprendiz_" + str(aprendiz.id)}/tarea_{tarea.id}'
                ),
                prefijo_extra=f'tarea_{tarea.id}',
            )
            archivo_url = resultado.url
        except ErrorArchivo as exc:
            return str(exc), 'error'
        except Exception:
            current_app.logger.exception('No se pudo procesar el archivo de evidencia de la tarea %s.', tarea.id)
            return 'No fue posible procesar el archivo. Comprueba que esté completo e inténtalo de nuevo.', 'error'

    justificacion_retraso = form.get('justificacion_retraso', '').strip() or None

    def _actualizar(entrega):
        if archivo_url:
            entrega.archivo_url = archivo_url
        if 'enlace_repositorio' in form:
            entrega.enlace_repositorio = enlace_repo or None
        if justificacion_retraso:
            entrega.justificacion_retraso = justificacion_retraso
        entrega.fecha_entrega = datetime.utcnow()
        entrega.calificada = False
        entrega.estado_revision = 'pendiente'
        entrega.revisada_en = None

    try:
        if entrega_existente:
            _actualizar(entrega_existente)
        else:
            mod_aprendiz.db.session.add(Entrega(
                tarea_id=tarea.id,
                aprendiz_id=aprendiz.id,
                grupo_id=grupo_entrega.id if grupo_entrega else None,
                archivo_url=archivo_url,
                enlace_repositorio=enlace_repo or None,
                justificacion_retraso=justificacion_retraso,
            ))
        mod_aprendiz.db.session.commit()
    except IntegrityError:
        mod_aprendiz.db.session.rollback()
        try:
            c2 = Entrega.query.filter_by(tarea_id=tarea.id)
            c2 = c2.filter_by(grupo_id=grupo_entrega.id) if grupo_entrega else c2.filter_by(aprendiz_id=aprendiz.id)
            entrega_existente = c2.order_by(Entrega.fecha_entrega.desc(), Entrega.id.desc()).first()
            if not entrega_existente:
                if archivo_url:
                    ArchivoService.eliminar(archivo_url)
                current_app.logger.error('No se encontró la entrega canónica después de un conflicto en tarea %s.', tarea.id)
                return 'No fue posible guardar la evidencia. Intenta nuevamente.', 'error'
            archivo_url_previo = entrega_existente.archivo_url
            _actualizar(entrega_existente)
            mod_aprendiz.db.session.commit()
        except SQLAlchemyError:
            mod_aprendiz.db.session.rollback()
            if archivo_url:
                ArchivoService.eliminar(archivo_url)
            current_app.logger.exception('Falló el segundo intento de persistir la evidencia de la tarea %s.', tarea.id)
            return 'No fue posible registrar la evidencia. Intenta nuevamente.', 'error'
    except SQLAlchemyError:
        mod_aprendiz.db.session.rollback()
        if archivo_url:
            ArchivoService.eliminar(archivo_url)
        current_app.logger.exception('No se pudo persistir la evidencia de la tarea %s.', tarea.id)
        return 'No fue posible registrar la evidencia. Intenta nuevamente.', 'error'

    if archivo_url and archivo_url_previo and archivo_url_previo != archivo_url:
        ArchivoService.eliminar(archivo_url_previo)

    fallo_indicadores = False
    if current_app.config.get('IMPORTACIONES_ASINCRONAS'):
        try:
            from app.services.importacion_jobs import encolar_indicadores_ficha
            encolar_indicadores_ficha(ficha_id, tarea.instructor_id or ficha.instructor_id)
        except Exception:
            mod_aprendiz.db.session.rollback()
            fallo_indicadores = True
            current_app.logger.exception('La evidencia de la tarea %s quedó guardada, pero falló el encolado de indicadores.', tarea.id)
    else:
        for nombre, fn in (('alertas', mod_aprendiz.actualizar_alertas_ficha), ('ranking', mod_aprendiz.actualizar_participacion_ficha)):
            try:
                fn(ficha_id)
            except Exception:
                mod_aprendiz.db.session.rollback()
                fallo_indicadores = True
                current_app.logger.exception('La evidencia de la tarea %s quedó guardada, pero falló la actualización de %s.', tarea.id, nombre)

    if fallo_indicadores:
        return (
            'La evidencia quedó guardada, pero no fue posible actualizar todos los indicadores. '
            'Tu instructor ya puede revisarla; vuelve a cargar la página más tarde.',
            'warning',
        )
    if tarea.fecha_limite and datetime.utcnow() > tarea.fecha_limite:
        return 'Evidencia extemporánea guardada correctamente. Tu justificación ha sido registrada para valoración del instructor.', 'info'
    return 'Evidencia guardada correctamente. Tu instructor ya puede revisarla.', 'success'


def procesar_subida_evidencia_plan(ficha, aprendiz, plan, form, files, mod_aprendiz):
    """Guarda la evidencia de cumplimiento de un plan de mejoramiento."""
    ficha_id = ficha.id
    if plan.estado not in ('pendiente', 'requiere_ajustes'):
        return 'Este plan ya no acepta nuevas evidencias porque está cerrado.', 'warning'
    archivo = files.get('archivo_evidencia_plan')
    if not archivo or not archivo.filename:
        return 'Adjunta un archivo que demuestre el cumplimiento de las actividades acordadas.', 'error'
    try:
        resultado = ArchivoService.guardar(
            archivo=archivo,
            carpeta=TiposCarpeta.PLANES_MEJORAMIENTO,
            subcarpeta=f'ficha_{ficha_id}/aprendiz_{aprendiz.id}/plan_{plan.id}',
            prefijo_extra=f'plan_{plan.id}',
        )
    except ErrorArchivo as exc:
        return str(exc), 'error'

    archivo_anterior = plan.evidencia_url
    estaba_en_ajustes = plan.estado == 'requiere_ajustes'
    plan.evidencia_url = resultado.url
    plan.evidencia_enviada_en = datetime.utcnow()
    plan.observaciones_aprendiz = form.get('observaciones_aprendiz', '').strip() or None
    if estaba_en_ajustes:
        plan.estado = 'pendiente'
        plan.actualizado_en = datetime.utcnow()
    try:
        mod_aprendiz.db.session.commit()
    except Exception:
        mod_aprendiz.db.session.rollback()
        ArchivoService.eliminar(resultado.url)
        current_app.logger.exception('No se pudo registrar evidencia del plan %s', plan.id)
        return 'No fue posible registrar la evidencia. Intenta nuevamente.', 'error'

    if archivo_anterior and archivo_anterior != resultado.url:
        ArchivoService.eliminar(archivo_anterior)

    if plan.creado_por:
        try:
            mensaje_notif = (
                f'{aprendiz.nombre_completo} envió correcciones para su plan de mejoramiento.'
                if estaba_en_ajustes else
                f'{aprendiz.nombre_completo} envió evidencia para su plan de mejoramiento.'
            )
            mod_aprendiz.registrar_notificacion(
                'instructor', plan.creado_por, mensaje_notif,
                'plan_evidencia', f'plan-evidencia:{plan.id}:{plan.evidencia_enviada_en}',
                ficha_id, f'/instructor/fichas/{ficha_id}/planes-mejoramiento#plan-{plan.id}',
            )
            mod_aprendiz.db.session.commit()
        except Exception:
            mod_aprendiz.db.session.rollback()
            current_app.logger.exception('La evidencia del plan %s quedó guardada, pero falló la notificación.', plan.id)
            return 'La evidencia quedó guardada, pero no fue posible enviar la notificación. Tu instructor puede consultar el plan.', 'warning'
    return 'Evidencia del plan enviada. Tu instructor la revisará antes de cerrar el plan.', 'success'
