"""Sincronización por lotes de aprendices y sesiones de asistencia."""

from app import db
from app.helpers import utc_now
from app.models.aprendiz import Aprendiz, ETIQUETAS_ESTADO
from app.models.asistencia import SesionAsistencia


def _sincronizar_aprendices_lote(ficha, registros, solo_agregar):
    """Crea o actualiza los aprendices de un lote usando inserción masiva."""
    aprendices_db = {
        a.documento: a
        for a in Aprendiz.query.filter(
            Aprendiz.ficha_id == ficha.id,
            Aprendiz.documento.in_({r['documento'] for r in registros}),
        ).all()
    }

    nuevos = actualizados = 0
    cambios_estado_aprendices = []
    aprendices_baja = []
    errores = []
    aprendices_pendientes = {}
    registros_validos = []

    from app.services.importacion_reconciliacion import (
        ESTADOS_BAJA_RECONCILIACION,
        reconciliar_aprendices_inactivos_post_importacion,
    )

    for registro in registros:
        documento = registro['documento']
        aprendiz = aprendices_db.get(documento)
        if not aprendiz:
            if not registro['nombre']:
                errores.append(
                    f"Fila {registro['fila']}: el documento {documento} no tiene nombre."
                )
                continue
            aprendiz = Aprendiz(
                documento=documento,
                nombre=registro['nombre'],
                apellidos=registro['apellidos'],
                tipo_documento=registro['tipo_documento'],
                estado=registro['estado'],
                ficha_id=ficha.id,
            )
            aprendices_pendientes[documento] = {
                'documento': documento,
                'nombre': registro['nombre'],
                'apellidos': registro['apellidos'],
                'tipo_documento': registro['tipo_documento'],
                'estado': registro['estado'],
                'ficha_id': ficha.id,
            }
            aprendices_db[documento] = aprendiz
            nuevos += 1
        elif not solo_agregar:
            cambios = False
            estado_anterior = aprendiz.estado
            for campo in ('nombre', 'apellidos', 'tipo_documento', 'estado'):
                valor = registro[campo]
                if valor and getattr(aprendiz, campo) != valor:
                    setattr(aprendiz, campo, valor)
                    cambios = True
            if cambios:
                actualizados += 1
                if documento not in aprendices_pendientes and registro['estado'] and estado_anterior != aprendiz.estado:
                    cambios_estado_aprendices.append({
                        'documento': documento,
                        'nombre': f'{aprendiz.apellidos} {aprendiz.nombre}'.strip(),
                        'estado_anterior': ETIQUETAS_ESTADO.get(estado_anterior, estado_anterior),
                        'estado_nuevo': ETIQUETAS_ESTADO.get(aprendiz.estado, aprendiz.estado),
                    })
                    estado_norm = (getattr(aprendiz, 'estado_normalizado', None) or (aprendiz.estado or '')).upper()
                    if estado_norm in ESTADOS_BAJA_RECONCILIACION:
                        aprendices_baja.append(aprendiz)
                if documento in aprendices_pendientes:
                    for campo in ('nombre', 'apellidos', 'tipo_documento', 'estado'):
                        aprendices_pendientes[documento][campo] = getattr(aprendiz, campo)
        registros_validos.append((registro, documento))

    if aprendices_pendientes:
        db.session.bulk_insert_mappings(
            Aprendiz,
            list(aprendices_pendientes.values()),
        )
        db.session.flush()
        aprendices_db.update({
            aprendiz.documento: aprendiz
            for aprendiz in Aprendiz.query.filter(
                Aprendiz.ficha_id == ficha.id,
                Aprendiz.documento.in_(list(aprendices_pendientes)),
            ).all()
        })

    if aprendices_baja:
        reconciliar_aprendices_inactivos_post_importacion(ficha.id, aprendices_baja)

    return (
        aprendices_db,
        registros_validos,
        nuevos,
        actualizados,
        cambios_estado_aprendices,
        errores,
    )


def _crear_sesiones_lote(ficha, registros):
    """Crea en bloque las sesiones de asistencia faltantes para las fechas del lote."""
    fechas_unicas = sorted({
        registro['fecha_juicio'].date()
        for registro in registros
        if registro['fecha_juicio'] is not None
    })
    if not fechas_unicas:
        return 0
    fechas_existentes = {
        fecha
        for (fecha,) in (
            db.session.query(SesionAsistencia.fecha)
            .filter(
                SesionAsistencia.ficha_id == ficha.id,
                SesionAsistencia.fecha.in_(fechas_unicas),
            )
            .all()
        )
    }
    sesiones_pendientes = [
        {
            'ficha_id': ficha.id,
            'fecha': fecha_sesion,
            'observaciones': 'Creada automáticamente al importar juicios.',
            'creada_en': utc_now(),
        }
        for fecha_sesion in fechas_unicas
        if fecha_sesion not in fechas_existentes
    ]
    if not sesiones_pendientes:
        return 0
    db.session.bulk_insert_mappings(SesionAsistencia, sesiones_pendientes)
    return len(sesiones_pendientes)
