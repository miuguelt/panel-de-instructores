"""Orquestación transaccional por lotes de la importación de fichas."""

from contextlib import closing
from itertools import islice
from pathlib import Path
import sqlite3
import sys
import tempfile
import uuid

from app import db
from app.models.ficha_instructor import FichaInstructor
from app.models.juicio import JuicioEvaluativo
from app.services.importacion_aprendices import (
    _crear_sesiones_lote,
    _sincronizar_aprendices_lote,
)
from app.services.importacion_formatos import _leer_archivo
from app.services.importacion_juicios import _procesar_juicios_lote
from app.services.importacion_lectura import _directorio_temporal
from app.services.importacion_metadata import (
    _resolver_ficha,
    aplicar_metadata_excel_a_ficha,
)
from app.services.importacion_resumen import _construir_resumen_modal


def _obtener_leer_archivo():
    facade = sys.modules.get('app.services.importacion_ficha')
    if facade is not None and hasattr(facade, '_leer_archivo'):
        return facade._leer_archivo
    return _leer_archivo


def _importar_lote(archivo, ficha_actual, instructor_id, crear_ficha, metadata, registros, vistos, raps_map=None):
    """Resuelve un lote acotado y conserva la identidad de juicios entre lotes."""
    ficha, ficha_creada = _resolver_ficha(
        ficha_actual, metadata, instructor_id, crear_ficha
    )
    carga_inicial_juicios = not JuicioEvaluativo.query.filter_by(ficha_id=ficha.id).first()
    solo_agregar = bool(metadata.get('_solo_agregar'))

    aplicar_metadata_excel_a_ficha(ficha, metadata)

    asociacion = FichaInstructor.query.filter_by(
        ficha_id=ficha.id, instructor_id=instructor_id
    ).first()
    if not asociacion:
        db.session.add(FichaInstructor(ficha_id=ficha.id, instructor_id=instructor_id))

    if raps_map is None:
        raps_map = {}

    (
        aprendices_db,
        registros_validos,
        nuevos,
        actualizados,
        cambios_estado_aprendices,
        errores,
    ) = _sincronizar_aprendices_lote(ficha, registros, solo_agregar)

    (
        juicios_nuevos,
        juicios_actualizados,
        juicios_repetidos,
        aprendices_juicios_modificados,
    ) = _procesar_juicios_lote(
        ficha,
        instructor_id,
        registros_validos,
        aprendices_db,
        solo_agregar,
        archivo.filename,
        vistos,
        raps_map,
    )

    sesiones_creadas = _crear_sesiones_lote(ficha, registros)

    db.session.flush()
    return {
        'ficha': ficha, 'ficha_creada': ficha_creada, 'solo_agregar': solo_agregar,
        'metadata': metadata, 'nuevos': nuevos,
        'actualizados': actualizados, 'juicios_nuevos': juicios_nuevos,
        'juicios_actualizados': juicios_actualizados,
        'juicios_repetidos': juicios_repetidos, 'errores': errores,
        'sesiones_creadas': sesiones_creadas,
        'carga_inicial_juicios': carga_inicial_juicios,
        'aprendices_juicios_modificados': aprendices_juicios_modificados,
        'cambios_estado_aprendices': cambios_estado_aprendices,
    }


def importar_archivo(archivo, ficha_actual, instructor_id, crear_ficha=False):
    """Importa por lotes, en la transacción del llamador y sin commits parciales."""
    metadata, registros = _obtener_leer_archivo()(archivo)
    resultado = None
    raps_map = {}
    try:
        with tempfile.TemporaryDirectory(prefix='adso-importacion-', dir=_directorio_temporal()) as carpeta:
            with closing(sqlite3.connect(str(Path(carpeta) / 'juicios.sqlite'))) as vistos:
                vistos.execute('CREATE TABLE nuevos (huella TEXT PRIMARY KEY)')
                iterador = iter(registros)
                while True:
                    lote = list(islice(iterador, 1000))
                    if not lote and resultado is not None:
                        break
                    parcial = _importar_lote(
                        archivo, ficha_actual, instructor_id, crear_ficha,
                        metadata, lote, vistos, raps_map,
                    )
                    if resultado is None:
                        resultado = parcial
                    else:
                        for contador in (
                            'nuevos', 'actualizados', 'juicios_nuevos',
                            'juicios_actualizados', 'juicios_repetidos', 'sesiones_creadas',
                        ):
                            resultado[contador] += parcial[contador]
                        resultado['errores'].extend(parcial['errores'])
                        resultado['aprendices_juicios_modificados'].update(
                            parcial['aprendices_juicios_modificados']
                        )
                        resultado['cambios_estado_aprendices'].extend(
                            parcial['cambios_estado_aprendices']
                        )
                    ficha_actual = resultado['ficha']
                    if not lote:
                        break
        from app.services.resultados_persistidos import invalidar_resultados_ficha
        invalidar_resultados_ficha(resultado['ficha'].id)
        resultado['importacion_id'] = uuid.uuid4().hex
        resultado['resumen_modal'] = _construir_resumen_modal(
            resultado, instructor_id, raps_map,
        )
        return resultado
    finally:
        registros.close()
