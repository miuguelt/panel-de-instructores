"""Procesamiento e idempotencia por lotes de juicios evaluativos."""

import hashlib

from app import db
from app.helpers import utc_now
from app.models.juicio import JuicioEvaluativo, JuicioEvaluativoInstructor
from app.services.importacion_resumen import _acumular_rap_evaluado
from app.services.importacion_texto import (
    _juicio_evaluado,
    _texto,
    clasificar_competencia,
)


def _clave_juicio(ficha_id, aprendiz_id, competencia, resultado_aprendizaje):
    """Identidad estable de un resultado, independiente de su estado."""
    return (
        ficha_id,
        aprendiz_id,
        _texto(competencia),
        _texto(resultado_aprendizaje),
    )


def _huella_juicio(clave):
    """Genera la huella idempotente usada por los juicios nuevos."""
    return hashlib.sha256(
        '|'.join(_texto(parte) for parte in clave).encode('utf-8')
    ).hexdigest()


def _actualizar_datos_juicio(juicio, registro, nombre_archivo):
    """Actualiza los datos variables sin cambiar la identidad del resultado."""
    valores = {
        'tipo_competencia': clasificar_competencia(registro['competencia']),
        'juicio': registro['juicio'],
        'fecha_juicio': registro['fecha_juicio'],
        'fecha_fuente_texto': registro['fecha_fuente_texto'],
        'funcionario_registro': registro['funcionario_registro'],
    }
    cambios = False
    for campo, valor in valores.items():
        if getattr(juicio, campo) != valor:
            setattr(juicio, campo, valor)
            cambios = True
    if cambios:
        juicio.fuente_archivo = _texto(nombre_archivo)[:255]
        juicio.importado_en = utc_now()
    return cambios


def _cargar_juicios_existentes(ficha_id, registros_validos, aprendices_db):
    claves_excel = set()
    aprendices_con_juicios = set()
    for registro, documento in registros_validos:
        if not (
            registro['competencia']
            or registro['resultado_aprendizaje']
            or registro['juicio']
        ):
            continue
        aprendiz = aprendices_db[documento]
        clave = _clave_juicio(
            ficha_id,
            aprendiz.id,
            registro['competencia'],
            registro['resultado_aprendizaje'],
        )
        registro['clave_juicio'] = clave
        registro['huella_calc'] = _huella_juicio(clave)
        claves_excel.add(clave)
        aprendices_con_juicios.add(aprendiz.id)

    juicios_db = {}
    if aprendices_con_juicios:
        juicios_existentes = (
            JuicioEvaluativo.query
            .filter(
                JuicioEvaluativo.ficha_id == ficha_id,
                JuicioEvaluativo.aprendiz_id.in_(aprendices_con_juicios),
            )
            .order_by(JuicioEvaluativo.id)
            .yield_per(500)
        )
        for juicio in juicios_existentes:
            clave = _clave_juicio(
                juicio.ficha_id,
                juicio.aprendiz_id,
                juicio.competencia,
                juicio.resultado_aprendizaje,
            )
            if clave in claves_excel and clave not in juicios_db:
                juicios_db[clave] = juicio
    return juicios_db


def _vincular_juicios_instructor(juicios_db, instructor_id):
    juicio_ids = {juicio.id for juicio in juicios_db.values() if juicio.id}
    vinculos_existentes = set()
    if juicio_ids:
        vinculos_existentes = {
            juicio_id
            for (juicio_id,) in (
                db.session.query(JuicioEvaluativoInstructor.juicio_id)
                .filter(
                    JuicioEvaluativoInstructor.instructor_id == instructor_id,
                    JuicioEvaluativoInstructor.juicio_id.in_(juicio_ids),
                )
                .all()
            )
        }
    vinculos_pendientes = [
        {
            'juicio_id': juicio.id,
            'instructor_id': instructor_id,
            'fecha_importacion': utc_now(),
        }
        for juicio in juicios_db.values()
        if juicio.id not in vinculos_existentes
    ]
    if vinculos_pendientes:
        db.session.bulk_insert_mappings(
            JuicioEvaluativoInstructor,
            vinculos_pendientes,
        )


def _procesar_juicios_lote(
    ficha, instructor_id, registros_validos, aprendices_db,
    solo_agregar, nombre_archivo, vistos, raps_map,
):
    """Inserta, actualiza y vincula al instructor los juicios evaluativos del lote."""
    juicios_db = _cargar_juicios_existentes(ficha.id, registros_validos, aprendices_db)
    juicios_nuevos = juicios_actualizados = juicios_repetidos = 0
    juicios_pendientes = {}
    juicios_modificados = set()
    aprendices_juicios_modificados = set()

    for registro, documento in registros_validos:
        if 'clave_juicio' not in registro:
            continue
        clave = registro['clave_juicio']
        if clave in juicios_pendientes:
            juicios_pendientes[clave].update({
                'tipo_competencia': clasificar_competencia(registro['competencia']),
                'juicio': registro['juicio'],
                'fecha_juicio': registro['fecha_juicio'],
                'fecha_fuente_texto': registro['fecha_fuente_texto'],
                'funcionario_registro': registro['funcionario_registro'],
                'fuente_archivo': _texto(nombre_archivo)[:255],
            })
            juicios_repetidos += 1
        elif clave not in juicios_db:
            aprendiz = aprendices_db[documento]
            juicios_pendientes[clave] = {
                'ficha_id': ficha.id,
                'aprendiz_id': aprendiz.id,
                'competencia': registro['competencia'],
                'tipo_competencia': clasificar_competencia(registro['competencia']),
                'resultado_aprendizaje': registro['resultado_aprendizaje'],
                'juicio': registro['juicio'],
                'fecha_juicio': registro['fecha_juicio'],
                'fecha_fuente_texto': registro['fecha_fuente_texto'],
                'funcionario_registro': registro['funcionario_registro'],
                'fuente_archivo': _texto(nombre_archivo)[:255],
                'huella': registro['huella_calc'],
                'importado_en': utc_now(),
            }
            juicios_nuevos += 1
            vistos.execute('INSERT OR IGNORE INTO nuevos (huella) VALUES (?)', (registro['huella_calc'],))
        elif solo_agregar:
            juicios_repetidos += 1
        elif _actualizar_datos_juicio(juicios_db[clave], registro, nombre_archivo):
            if vistos.execute('SELECT 1 FROM nuevos WHERE huella = ?', (registro['huella_calc'],)).fetchone():
                juicios_repetidos += 1
            else:
                juicios_actualizados += 1
                juicios_modificados.add(clave)
        else:
            juicios_repetidos += 1

    for clave in juicios_modificados:
        juicio = juicios_db[clave]
        if _juicio_evaluado(juicio.juicio):
            aprendices_juicios_modificados.add(juicio.aprendiz_id)
            _acumular_rap_evaluado(
                raps_map, juicio.competencia, juicio.resultado_aprendizaje,
                juicio.funcionario_registro, juicio.juicio,
            )
    for datos in juicios_pendientes.values():
        if _juicio_evaluado(datos['juicio']):
            aprendices_juicios_modificados.add(datos['aprendiz_id'])
            _acumular_rap_evaluado(
                raps_map, datos['competencia'], datos['resultado_aprendizaje'],
                datos['funcionario_registro'], datos['juicio'],
            )

    if juicios_pendientes:
        db.session.bulk_insert_mappings(JuicioEvaluativo, list(juicios_pendientes.values()))
        db.session.flush()
        huellas_consulta = [datos['huella'] for datos in juicios_pendientes.values()]
        juicios_nuevos_db = JuicioEvaluativo.query.filter(
            JuicioEvaluativo.huella.in_(huellas_consulta)
        ).all()
        juicios_db.update({
            _clave_juicio(
                juicio.ficha_id, juicio.aprendiz_id,
                juicio.competencia, juicio.resultado_aprendizaje,
            ): juicio
            for juicio in juicios_nuevos_db
        })

    _vincular_juicios_instructor(juicios_db, instructor_id)
    return (
        juicios_nuevos,
        juicios_actualizados,
        juicios_repetidos,
        aprendices_juicios_modificados,
    )
