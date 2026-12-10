"""Extracción, validación y aplicación de metadatos oficiales de fichas."""

from itertools import islice

from sqlalchemy import or_

from app import db
from app.models.alertas import ConfiguracionAlertas
from app.models.aseo import ConfiguracionAseo
from app.models.ficha import Ficha
from app.models.ranking import ConfiguracionRanking
from app.services.importacion_texto import (
    ErrorImportacion,
    _clave,
    _codigo_programa,
    _fecha,
    _texto,
)


def _metadata_fila(label, value, metadata):
    clave = _clave(label).replace(':', '')
    if clave == 'ficha de caracterizacion':
        metadata['codigo_ficha'] = _texto(value)
        return True
    if clave in ('codigo', 'codigo programa', 'cogigo'):
        metadata['codigo_programa'] = _texto(value)
        return True
    if clave in ('version', 'version programa', 'version del programa'):
        metadata['version_programa'] = _texto(value)
        return True
    if 'denominacion' in clave:
        metadata['nombre_programa'] = _texto(value)
        return True
    if 'modalidad' in clave:
        metadata['modalidad_formacion'] = _texto(value)
        return True
    if clave == 'regional':
        metadata['regional'] = _texto(value)
        return True
    if 'centro de formacion' in clave:
        metadata['centro_formacion'] = _texto(value)
        return True
    if 'fecha del reporte' in clave:
        metadata['fecha_reporte'] = _fecha(value).date() if _fecha(value) else None
        return True
    if 'fecha inicio' in clave:
        metadata['fecha_inicio'] = _fecha(value).date() if _fecha(value) else None
        return True
    if 'fecha fin' in clave:
        metadata['fecha_fin'] = _fecha(value).date() if _fecha(value) else None
        return True
    return False


def _extraer_metadata(filas):
    """Lee las parejas etiqueta/valor aunque el formato cambie de columnas."""
    metadata = {}
    for fila in islice(filas, 20):
        for posicion, celda in enumerate(fila):
            if not _texto(celda):
                continue
            clave = _clave(celda).replace(':', '')
            if not (
                clave == 'ficha de caracterizacion'
                or clave in ('codigo', 'codigo programa', 'cogigo', 'version', 'version programa', 'version del programa')
                or 'denominacion' in clave
                or 'modalidad' in clave
                or clave == 'regional'
                or 'centro de formacion' in clave
                or 'fecha del reporte' in clave
                or 'fecha inicio' in clave
                or 'fecha fin' in clave
            ):
                continue

            valor = next(
                (candidato for candidato in fila[posicion + 1:] if _texto(candidato)),
                '',
            )
            _metadata_fila(celda, valor, metadata)
            break
    return metadata


def validar_reporte_ficha(ficha, metadata):
    """Evita mezclar un reporte con otra ficha y exige metadatos oficiales del Excel."""
    motivos = []
    codigo_reporte = _texto(metadata.get('codigo_ficha'))
    codigos_ficha = {
        _texto(ficha.codigo),
        _texto(ficha.codigo_ficha),
    }
    codigos_ficha.discard('')
    if not codigo_reporte:
        motivos.append('El reporte no contiene la Ficha de Caracterización.')
    elif codigos_ficha and codigo_reporte not in codigos_ficha:
        motivos.append(
            f'El archivo corresponde a la ficha {codigo_reporte}, '
            f'pero la pantalla está ubicada en la ficha {ficha.codigo}.'
        )

    codigo_reporte_programa = _codigo_programa(metadata.get('codigo_programa'))
    if not codigo_reporte_programa:
        motivos.append('El reporte no contiene el código del programa.')

    if not metadata.get('nombre_programa'):
        motivos.append('El reporte no contiene la denominación del programa.')

    if motivos:
        raise ErrorImportacion(
            'Carga bloqueada para proteger los datos. '
            'Debes subir el Reporte de Juicios Evaluativos oficial '
            'correspondiente a la misma ficha. '
            + ' '.join(motivos)
        )

    return metadata


def aplicar_metadata_excel_a_ficha(ficha, metadata):
    """Aplica los metadatos del Excel oficial como fuente de verdad de la ficha."""
    if not ficha or not metadata or metadata.get('_solo_agregar'):
        return
    if metadata.get('codigo_ficha'):
        ficha.codigo = metadata['codigo_ficha']
        ficha.codigo_ficha = metadata['codigo_ficha']
    if metadata.get('codigo_programa'):
        ficha.codigo_programa = metadata['codigo_programa']
    for campo in ('nombre_programa', 'fecha_inicio', 'fecha_fin'):
        if metadata.get(campo):
            setattr(ficha, campo, metadata[campo])


def es_reporte_oficial(metadata):
    """Indica si el archivo contiene metadatos de un reporte oficial de SOFIA Plus."""
    if not metadata or not isinstance(metadata, dict):
        return False
    return bool(
        metadata.get('codigo_ficha')
        or metadata.get('codigo_programa')
        or metadata.get('nombre_programa')
    )


def _buscar_ficha(ficha_actual, metadata):
    codigo_ficha = metadata.get('codigo_ficha')
    codigo_programa = metadata.get('codigo_programa')
    # La ficha de caracterización es la identidad principal; el código del
    # programa solo se usa como respaldo para reportes incompletos.
    if codigo_ficha:
        encontrada = Ficha.query.filter(or_(
            Ficha.codigo == codigo_ficha, Ficha.codigo_ficha == codigo_ficha
        )).order_by(Ficha.id).first()
        if encontrada:
            return encontrada
        return ficha_actual
    if codigo_programa:
        encontrada = Ficha.query.filter(or_(
            Ficha.codigo == codigo_programa, Ficha.codigo_ficha == codigo_programa,
            Ficha.codigo_programa == codigo_programa
        )).order_by(Ficha.id).first()
        if encontrada:
            return encontrada
    return ficha_actual


def _asegurar_configuraciones(ficha):
    if not ConfiguracionAlertas.query.filter_by(ficha_id=ficha.id).first():
        db.session.add(ConfiguracionAlertas(ficha_id=ficha.id))
    if not ConfiguracionRanking.query.filter_by(ficha_id=ficha.id).first():
        db.session.add(ConfiguracionRanking(ficha_id=ficha.id))
    if not ConfiguracionAseo.query.filter_by(ficha_id=ficha.id).first():
        db.session.add(ConfiguracionAseo(ficha_id=ficha.id))


def _resolver_ficha(ficha_actual, metadata, instructor_id, crear_ficha):
    codigo_reporte = metadata.get('codigo_ficha')

    if ficha_actual is not None:
        if es_reporte_oficial(metadata):
            validar_reporte_ficha(ficha_actual, metadata)
        _asegurar_configuraciones(ficha_actual)
        return ficha_actual, False

    if not crear_ficha:
        raise ErrorImportacion('No se indicó la ficha que recibirá la importación.')
    if not codigo_reporte:
        raise ErrorImportacion(
            'No se encontró “Ficha de Caracterización” en el reporte.'
        )
    if not metadata.get('nombre_programa'):
        raise ErrorImportacion('No se encontró “Denominación” en el reporte.')

    ficha = _buscar_ficha(None, metadata)
    if ficha:
        validar_reporte_ficha(ficha, metadata)
        _asegurar_configuraciones(ficha)
        return ficha, False

    ficha = Ficha(
        codigo=codigo_reporte,
        codigo_ficha=codigo_reporte,
        codigo_programa=metadata.get('codigo_programa'),
        nombre_programa=metadata['nombre_programa'],
        instructor_id=instructor_id,
        fecha_inicio=metadata.get('fecha_inicio'),
        fecha_fin=metadata.get('fecha_fin'),
        duracion_productiva_meses=6,
    )
    db.session.add(ficha)
    db.session.flush()
    _asegurar_configuraciones(ficha)
    return ficha, True
