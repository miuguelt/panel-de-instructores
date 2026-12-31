"""Helpers de vista y cálculo para las rutas de asistencia del instructor."""

from __future__ import annotations

from datetime import date, datetime

from flask import current_app
from sqlalchemy.exc import IntegrityError, OperationalError

from app import db
from app.models.alertas import ConfiguracionAlertas
from app.models.aprendiz import Aprendiz
from app.models.asistencia import (
    CAUSALES_JUSTIFICADAS,
    ESTADOS_ASISTENCIA,
    RegistroAsistencia,
    SesionAsistencia,
)
from app.services.asistencia import (
    construir_calendario_mes,
    contar_sesiones_registradas,
    guardar_asistencia,
    mapa_asistencia_por_fecha,
    mes_inicial_calendario,
    resumen_asistencia_aprendiz,
)

DIAS_SEMANA_ES = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo']
MESES_ES = [
    '', 'Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio',
    'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre',
]


def procesar_post_asistencia(ficha_id, corte_id, form, pkg, usuario_id):
    """Valida, guarda la sesión de asistencia y dispara tareas secundarias."""
    fecha_str = form.get('fecha', '')
    if not fecha_str:
        return None, 'Debes indicar la fecha de la sesión.', 'error'
    try:
        fecha = datetime.strptime(fecha_str, '%Y-%m-%d').date()
    except ValueError:
        return None, 'La fecha de la sesión no tiene un formato válido.', 'error'

    aprendices = Aprendiz.query_llamado_lista(ficha_id).order_by(Aprendiz.apellidos).all()
    estados_validos = {valor for valor, _etiqueta in ESTADOS_ASISTENCIA}
    causales_validas = {valor for valor, _etiqueta in CAUSALES_JUSTIFICADAS}
    for aprendiz in aprendices:
        estado = form.get(f'asistencia_{aprendiz.id}')
        causal = form.get(f'causal_{aprendiz.id}', '')
        if estado not in estados_validos:
            return fecha, f'Selecciona la asistencia de {aprendiz.nombre} {aprendiz.apellidos}.', 'error'
        if estado in ('FALTA_JUSTIFICADA', 'EXCUSA_MEDICA') and causal not in causales_validas:
            return fecha, f'Selecciona una causal válida para {aprendiz.nombre} {aprendiz.apellidos}.', 'error'

    registros = {
        aprendiz.id: (form.get(f'asistencia_{aprendiz.id}'), form.get(f'causal_{aprendiz.id}', '') or None)
        for aprendiz in aprendices
    }

    from app.models.ambiente import Ambiente
    from app.models.ficha import Ficha
    from app.models.instructor import Instructor
    from app.models.programacion import JORNADAS
    from app.services.ambientes_horarios import (
        ambiente_hoy_para_ficha,
        detectar_choque_asistencia_en_fecha,
        jornada_actual_colombia,
    )

    ficha_obj = db.session.get(Ficha, ficha_id)
    jornada_raw = (form.get('jornada') or '').strip()
    jornada = jornada_raw if jornada_raw in JORNADAS else jornada_actual_colombia()
    amb_prog_info = ambiente_hoy_para_ficha(ficha_obj, fecha, jornada)
    amb_prog_id = amb_prog_info.get('ambiente_programado_id')

    amb_opcion = (form.get('ambiente_opcion') or '').strip()
    amb_texto_raw = ' '.join(str(form.get('ambiente_texto') or '').split())[:150]
    motivo_cambio = ' '.join(str(form.get('motivo_cambio_ambiente') or '').split())[:300] or None

    ambiente_id = None
    ambiente_texto = None
    if amb_opcion == '__otro__':
        ambiente_texto = amb_texto_raw or None
    elif amb_opcion.isdigit():
        cand = db.session.get(Ambiente, int(amb_opcion))
        if cand is not None:
            ambiente_id = cand.id
    elif amb_prog_id is not None:
        ambiente_id = amb_prog_id

    cambio_ambiente = bool(
        (amb_opcion == '__otro__' and ambiente_texto)
        or (amb_prog_id is not None and ambiente_id is not None and ambiente_id != amb_prog_id)
    )
    metadatos_sesion = {
        'usuario_id': usuario_id,
        'jornada': jornada,
        'ambiente_id': ambiente_id,
        'ambiente_texto': ambiente_texto,
        'ambiente_programado_id': amb_prog_id,
        'cambio_ambiente': cambio_ambiente,
        'motivo_cambio_ambiente': motivo_cambio if cambio_ambiente else None,
    }

    try:
        guardar_asistencia(
            ficha_id,
            fecha,
            registros,
            corte_id=corte_id,
            metadatos_sesion=metadatos_sesion,
            ajustar_aseo=False,
        )
    except OperationalError as exc:
        db.session.rollback()
        current_app.logger.error('Error de conexión con la base de datos al guardar asistencia: %s', str(exc))
        return fecha, 'Error de conexión con la base de datos. Por favor, inténtalo de nuevo en unos segundos.', 'error'
    except IntegrityError as exc:
        db.session.rollback()
        current_app.logger.error('Error de integridad al guardar asistencia: %s', str(exc))
        return fecha, 'Error de integridad: Ya existe un registro conflictivo para esta sesión.', 'error'
    except Exception as exc:
        db.session.rollback()
        current_app.logger.error('Error inesperado al guardar asistencia: %s', str(exc), exc_info=True)
        return fecha, 'Ocurrió un error inesperado al guardar la asistencia. Contacta al soporte si el problema persiste.', 'error'

    aviso_cruce = ''
    try:
        from app.services.ambientes_notificaciones import (
            notificar_cambio_ambiente_asistencia,
            notificar_cruce_ambiente,
        )

        actor_obj = db.session.get(Instructor, usuario_id) if usuario_id else None
        choque_info = (
            detectar_choque_asistencia_en_fecha(ambiente_id, ficha_id, fecha, jornada)
            if ambiente_id else {'hay_choque': False}
        )
        if choque_info.get('hay_choque') and ficha_obj:
            amb_obj = db.session.get(Ambiente, ambiente_id)
            aviso_cruce = f" {choque_info['mensaje']}"
            notificar_cruce_ambiente(
                actor_obj,
                amb_obj,
                fecha.strftime('%d/%m/%Y'),
                JORNADAS[jornada],
                ficha_obj,
                choque_info.get('fichas_conflicto', ()),
                origen='asistencia',
                motivo=motivo_cambio,
                instructores_afectados=(actor_obj,),
            )
            db.session.commit()
        if cambio_ambiente and ficha_obj:
            amb_nuevo_obj = db.session.get(Ambiente, ambiente_id) if ambiente_id else None
            amb_nuevo_txt = amb_nuevo_obj.etiqueta_completa if amb_nuevo_obj else (ambiente_texto or 'Otro lugar')
            notificar_cambio_ambiente_asistencia(
                actor_obj,
                ficha_obj,
                fecha,
                JORNADAS[jornada],
                amb_prog_info.get('ambiente_programado_nombre') or '',
                amb_nuevo_txt,
                motivo=motivo_cambio,
                hay_cruce=bool(choque_info.get('hay_choque')),
            )
            db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception(
            'La asistencia quedó guardada, pero falló la alerta de ambiente para ficha %s y fecha %s',
            ficha_id, fecha,
        )

    turno_aseo = None
    tareas_secundarias_fallidas = []
    try:
        turno_aseo = pkg.ajustar_turno_por_asistencia(ficha_id, fecha)
        db.session.commit()
    except Exception:
        db.session.rollback()
        tareas_secundarias_fallidas.append('turnos de aseo')
        current_app.logger.exception(
            'La asistencia quedó guardada, pero falló el ajuste de aseo para ficha %s y fecha %s',
            ficha_id, fecha,
        )

    if current_app.config.get('IMPORTACIONES_ASINCRONAS'):
        try:
            from app.services.importacion_jobs import encolar_indicadores_ficha
            encolar_indicadores_ficha(ficha_id, usuario_id)
        except Exception:
            db.session.rollback()
            tareas_secundarias_fallidas.append('alertas y ranking')
            current_app.logger.exception('La asistencia quedó guardada, pero falló el encolado de indicadores para ficha %s', ficha_id)
    else:
        for nombre, fn, kwargs in (
            ('alertas', pkg.actualizar_alertas_ficha, {}),
            ('ranking', pkg.actualizar_participacion_ficha, {'corte_id': corte_id}),
        ):
            try:
                fn(ficha_id, **kwargs)
            except Exception:
                db.session.rollback()
                tareas_secundarias_fallidas.append(nombre)
                current_app.logger.exception('La asistencia quedó guardada, pero falló la actualización de %s para ficha %s', nombre, ficha_id)

    mensaje = 'Asistencia guardada correctamente en la base de datos.'
    if aviso_cruce:
        mensaje += aviso_cruce
    if turno_aseo and getattr(turno_aseo, 'observacion', None) and 'Suplente por ausencia' in (turno_aseo.observacion or ''):
        mensaje += (
            ' Se reasignó el turno de aseo: el ausente quedó con reposición '
            'en el próximo cupo para mantener la equidad del grupo.'
        )
    if tareas_secundarias_fallidas:
        mensaje += (
            ' La asistencia está segura; se reintentará la actualización de '
            + ', '.join(tareas_secundarias_fallidas) + ' en la próxima operación.'
        )
    categoria = 'warning' if aviso_cruce else 'success'
    return fecha, mensaje, categoria


def construir_contexto_modal_asistencia(ficha, aprendiz, corte_id):
    """Construye estadísticas, racha y calendario mensual para el modal del aprendiz."""
    ficha_id = ficha.id
    consulta_registros = RegistroAsistencia.query.join(SesionAsistencia).filter(
        SesionAsistencia.ficha_id == ficha_id,
        RegistroAsistencia.aprendiz_id == aprendiz.id,
    )
    if corte_id is not None:
        consulta_registros = consulta_registros.filter(SesionAsistencia.corte_id == corte_id)
    registros = consulta_registros.order_by(SesionAsistencia.fecha.asc()).all()

    config_alertas = ConfiguracionAlertas.query.filter_by(ficha_id=ficha_id).first()
    asistencia_map = mapa_asistencia_por_fecha(registros)
    faltas = {}
    faltas_detalladas = []
    registros_por_fecha = {r.sesion.fecha.isoformat(): r for r in registros if r.sesion and r.sesion.fecha}
    total_asistencias = 0
    total_tardanzas = 0
    total_faltas_nj = 0
    total_faltas_j = 0
    conteo_dias_falta = {}
    causales_dict = dict(CAUSALES_JUSTIFICADAS)

    for fecha_iso, evento in sorted(asistencia_map.items()):
        fecha_obj = date.fromisoformat(fecha_iso)
        dia_nom = DIAS_SEMANA_ES[fecha_obj.weekday()]
        fecha_fmt = f'{dia_nom}, {fecha_obj.day} de {MESES_ES[fecha_obj.month]} de {fecha_obj.year}'
        causal_label = causales_dict.get(evento['causal_justificacion'], evento['causal_justificacion'] or '')
        evento['causal'] = causal_label
        evento['fecha_fmt'] = fecha_fmt
        evento.pop('causal_justificacion', None)
        estado = evento['estado']

        if estado == 'ASISTE':
            total_asistencias += 1
        elif estado == 'TARDANZA':
            total_tardanzas += 1
            total_asistencias += 1
        elif estado in ('FALTA', 'FALTA_JUSTIFICADA', 'EXCUSA_MEDICA'):
            if estado == 'FALTA':
                total_faltas_nj += 1
            else:
                total_faltas_j += 1
            conteo_dias_falta[dia_nom] = conteo_dias_falta.get(dia_nom, 0) + 1
            faltas[fecha_iso] = {'estado': estado, 'causal': causal_label}
            reg_obj = registros_por_fecha.get(fecha_iso)
            just_obj = reg_obj.justificacion if reg_obj else None
            faltas_detalladas.append({
                'registro_id': reg_obj.id if reg_obj else None,
                'fecha_iso': fecha_iso,
                'fecha_fmt': fecha_fmt,
                'dia_semana': dia_nom,
                'estado': estado,
                'causal': causal_label,
                'nota': evento['nota'],
                'justificacion': just_obj,
            })

    faltas_detalladas.reverse()
    racha_actual = 0
    for r in reversed(registros):
        if r.estado in ('ASISTE', 'TARDANZA'):
            racha_actual += 1
        else:
            break

    dia_mas_inasistencias = None
    max_faltas_dia = 0
    for dia, cnt in conteo_dias_falta.items():
        if cnt > max_faltas_dia:
            max_faltas_dia = cnt
            dia_mas_inasistencias = dia

    total_sesiones = contar_sesiones_registradas(ficha_id, corte_id=corte_id)
    total_faltas = total_faltas_nj + total_faltas_j
    pct_asistencia = resumen_asistencia_aprendiz(total_sesiones, total_faltas_nj)['pct']
    anio_inicial, mes_inicial = mes_inicial_calendario(asistencia_map)
    calendario = construir_calendario_mes(asistencia_map, anio_inicial, mes_inicial)

    return {
        'ficha': ficha,
        'aprendiz': aprendiz,
        'asistencia_map': asistencia_map,
        'calendario': calendario,
        'faltas': faltas,
        'faltas_detalladas': faltas_detalladas,
        'total_asistencias': total_asistencias,
        'total_tardanzas': total_tardanzas,
        'total_faltas_nj': total_faltas_nj,
        'total_faltas_j': total_faltas_j,
        'total_faltas': total_faltas,
        'total_sesiones': total_sesiones,
        'pct_asistencia': pct_asistencia,
        'racha_actual': racha_actual,
        'dia_mas_inasistencias': dia_mas_inasistencias,
        'max_faltas_dia': max_faltas_dia,
        'config_alertas': config_alertas,
    }
