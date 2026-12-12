"""Servicio de radicación de justificaciones y avisos anticipados (Acuerdo 009, Art. 28-29)."""

from __future__ import annotations

from datetime import date

from sqlalchemy.exc import SQLAlchemyError

from app import db
from app.helpers import utc_now
from app.models.asistencia import JustificacionInasistencia, RegistroAsistencia, SesionAsistencia
from app.services.alertas_contexto import fecha_colombia
from app.services.alertas_notificaciones import _notificar_instructores
from app.services.archivos import ArchivoService, ErrorArchivo, TiposCarpeta
from app.services.justificaciones_reglas import (
    ErrorReglaJustificacion,
    calcular_ventana_justificacion,
    evaluar_posibilidad_radicacion,
    validar_datos_radicacion,
)
from app.services.justificaciones_revision import (  # noqa: F401
    cerrar_justificaciones_vencidas,
    dias_plazo_ficha,
    recalcular_indicadores_justificacion,
    revisar_justificacion,
    vincular_avisos_anticipados_en_sesion,
)


def _guardar_soporte_si_aplica(archivo, documento: str, sufijo: str):
    if not archivo or not getattr(archivo, 'filename', ''):
        return None
    return ArchivoService.guardar(
        archivo=archivo,
        carpeta=TiposCarpeta.JUSTIFICACIONES,
        prefijo_extra=f'{documento}_{sufijo}',
    )


def radicar_justificacion(
    ficha,
    aprendiz,
    registro: RegistroAsistencia,
    causal: str,
    explicacion: str | None,
    archivo,
    declara_veracidad: bool,
    hoy: date | None = None,
    permitir_extemporanea: bool = True,
) -> JustificacionInasistencia:
    """Radica o subsana la justificación de una inasistencia registrada."""
    hoy = hoy or fecha_colombia(utc_now())
    cerrar_justificaciones_vencidas(ficha.id, hoy=hoy)

    if registro.estado != 'FALTA':
        raise ErrorReglaJustificacion('Esta sesión ya no figura como falta sin justificar.')

    fecha_falta = registro.sesion.fecha
    dias_plazo = dias_plazo_ficha(ficha.id)
    ventana = calcular_ventana_justificacion(fecha_falta, hoy, dias_plazo)
    existente = registro.justificacion

    evaluacion = evaluar_posibilidad_radicacion(
        ventana,
        estado_actual=existente.estado if existente else None,
        intento_actual=existente.intento if existente else 0,
        permitir_extemporanea=permitir_extemporanea,
    )

    tiene_archivo_nuevo = bool(archivo and getattr(archivo, 'filename', ''))
    tiene_archivo_previo = bool(existente and existente.soporte_url)
    causal_ok, explicacion_ok, _tipo = validar_datos_radicacion(
        causal, explicacion, tiene_archivo_nuevo or tiene_archivo_previo, declara_veracidad, 'no_programada',
    )

    archivo_anterior = (existente.soporte_url if existente else None) or registro.soporte_url
    try:
        archivo_guardado = _guardar_soporte_si_aplica(archivo, aprendiz.documento, f'inasistencia_{registro.id}')
    except ErrorArchivo as exc:
        raise ErrorReglaJustificacion(str(exc)) from exc

    if existente:
        justificacion = existente
        justificacion.causal = causal_ok
        justificacion.explicacion = explicacion_ok
        justificacion.declara_veracidad = True
        justificacion.estado = 'en_revision'
        justificacion.es_extemporanea = evaluacion['es_extemporanea']
        justificacion.intento = evaluacion['nuevo_intento']
        justificacion.fecha_limite = ventana['fecha_limite']
        justificacion.respuesta_instructor = None
        justificacion.revisada_por = None
        justificacion.revisada_en = None
        justificacion.cerrada_en = None
        if archivo_guardado:
            justificacion.soporte_url = archivo_guardado.url
            justificacion.soporte_nombre = archivo_guardado.nombre_original
    else:
        justificacion = JustificacionInasistencia(
            ficha_id=ficha.id,
            aprendiz_id=aprendiz.id,
            registro_id=registro.id,
            fecha_falta=fecha_falta,
            fecha_limite=ventana['fecha_limite'],
            tipo_ausencia='no_programada',
            causal=causal_ok,
            explicacion=explicacion_ok,
            soporte_url=archivo_guardado.url if archivo_guardado else None,
            soporte_nombre=archivo_guardado.nombre_original if archivo_guardado else None,
            declara_veracidad=True,
            estado='en_revision',
            es_extemporanea=evaluacion['es_extemporanea'],
            intento=evaluacion['nuevo_intento'],
        )
        db.session.add(justificacion)

    if archivo_guardado:
        registro.soporte_url = archivo_guardado.url
    if explicacion_ok:
        registro.nota = explicacion_ok

    try:
        db.session.flush()
        etiqueta_ext = ' (radicación extemporánea)' if justificacion.es_extemporanea else ''
        _notificar_instructores(
            ficha,
            f'{aprendiz.nombre_completo} envió una justificación{etiqueta_ext} para la sesión '
            f'del {fecha_falta.strftime("%d/%m/%Y")} ({justificacion.etiqueta_causal}).',
            'justificacion_pendiente',
            f'justificacion-radicada:{justificacion.id}:v{justificacion.intento}',
            f'/instructor/fichas/{ficha.id}/justificaciones',
        )
        db.session.commit()
    except SQLAlchemyError as exc:
        db.session.rollback()
        if archivo_guardado:
            ArchivoService.eliminar(archivo_guardado.url)
        raise ErrorReglaJustificacion('No fue posible registrar tu justificación. Inténtalo de nuevo.') from exc

    if archivo_guardado and archivo_anterior and archivo_anterior != archivo_guardado.url:
        ArchivoService.eliminar(archivo_anterior)

    recalcular_indicadores_justificacion(ficha.id, ficha.instructor_id)
    return justificacion


def radicar_aviso_anticipado(
    ficha,
    aprendiz,
    fecha_ausencia: date,
    causal: str,
    explicacion: str | None,
    archivo,
    declara_veracidad: bool,
    hoy: date | None = None,
) -> JustificacionInasistencia:
    """Registra una inasistencia programada con antelación (Art. 28)."""
    hoy = hoy or fecha_colombia(utc_now())
    if fecha_ausencia < hoy:
        raise ErrorReglaJustificacion(
            'El aviso anticipado aplica para fechas de hoy o posteriores. Para fechas pasadas justifica desde la sesión.'
        )

    registro_existente = (
        RegistroAsistencia.query.join(SesionAsistencia)
        .filter(
            SesionAsistencia.ficha_id == ficha.id,
            SesionAsistencia.fecha == fecha_ausencia,
            RegistroAsistencia.aprendiz_id == aprendiz.id,
        )
        .first()
    )
    if registro_existente:
        if registro_existente.estado == 'FALTA':
            return radicar_justificacion(
                ficha, aprendiz, registro_existente, causal, explicacion, archivo, declara_veracidad, hoy=hoy,
            )
        raise ErrorReglaJustificacion('Ya existe una marcación de asistencia registrada para esa fecha.')

    aviso_previo = JustificacionInasistencia.query.filter_by(
        ficha_id=ficha.id, aprendiz_id=aprendiz.id, fecha_falta=fecha_ausencia,
    ).first()
    if aviso_previo and aviso_previo.estado in ('en_revision', 'aprobada'):
        raise ErrorReglaJustificacion('Ya registraste un aviso previo para esa fecha.')

    tiene_archivo = bool(archivo and getattr(archivo, 'filename', ''))
    causal_ok, explicacion_ok, _tipo = validar_datos_radicacion(
        causal, explicacion, tiene_archivo, declara_veracidad, 'programada',
    )
    dias_plazo = dias_plazo_ficha(ficha.id)
    ventana = calcular_ventana_justificacion(fecha_ausencia, hoy, dias_plazo)

    try:
        archivo_guardado = _guardar_soporte_si_aplica(
            archivo, aprendiz.documento, f'aviso_{fecha_ausencia.isoformat()}',
        )
    except ErrorArchivo as exc:
        raise ErrorReglaJustificacion(str(exc)) from exc

    justificacion = JustificacionInasistencia(
        ficha_id=ficha.id,
        aprendiz_id=aprendiz.id,
        registro_id=None,
        fecha_falta=fecha_ausencia,
        fecha_limite=ventana['fecha_limite'],
        tipo_ausencia='programada',
        causal=causal_ok,
        explicacion=explicacion_ok,
        soporte_url=archivo_guardado.url if archivo_guardado else None,
        soporte_nombre=archivo_guardado.nombre_original if archivo_guardado else None,
        declara_veracidad=True,
        estado='en_revision',
        es_extemporanea=False,
        intento=1,
    )
    db.session.add(justificacion)
    try:
        db.session.flush()
        _notificar_instructores(
            ficha,
            f'{aprendiz.nombre_completo} reportó un aviso previo de inasistencia programada '
            f'para el {fecha_ausencia.strftime("%d/%m/%Y")} ({justificacion.etiqueta_causal}).',
            'justificacion_pendiente',
            f'justificacion-aviso:{justificacion.id}',
            f'/instructor/fichas/{ficha.id}/justificaciones',
        )
        db.session.commit()
    except SQLAlchemyError as exc:
        db.session.rollback()
        if archivo_guardado:
            ArchivoService.eliminar(archivo_guardado.url)
        raise ErrorReglaJustificacion('No fue posible registrar el aviso previo. Inténtalo de nuevo.') from exc
    return justificacion
