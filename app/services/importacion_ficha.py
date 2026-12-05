"""Importación de plantillas de aprendices y reportes oficiales de juicios SENA."""

from datetime import datetime, date, timedelta, timezone
from contextlib import closing
from difflib import SequenceMatcher
import hashlib
import io
import os
import pickle
import re
import shutil
import sqlite3
import tempfile
import uuid
import unicodedata
from itertools import chain, islice
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import openpyxl
from flask import current_app, has_app_context
from sqlalchemy import func, or_

from app import db
from app.helpers import strip_document_id, utc_now
from app.models.alertas import ConfiguracionAlertas
from app.models.aprendiz import Aprendiz, ESTADOS_LLAMADO_LISTA, ETIQUETAS_ESTADO
from app.models.aseo import ConfiguracionAseo
from app.models.asistencia import SesionAsistencia
from app.models.ficha import Ficha
from app.models.ficha_instructor import FichaInstructor
from app.models.instructor import Instructor
from app.models.juicio import JuicioEvaluativo, JuicioEvaluativoInstructor
from app.models.ranking import ConfiguracionRanking

_TECHNICAL_KEYWORDS = (
    'software', 'programac', 'desarrollo de software', 'desarrollar la solucion',
    'requisitos tecnic', 'propuesta tecnic', 'estandares tecnic',
    'calidad del servicio de software', 'base de datos', 'base datos',
    'proyectos de construcc', 'medir construcc', 'planos', 'dibujo', 'induccion'
)

_INGLES_KEYWORDS = (
    'ingl', 'english', 'lengua inglesa',
)

_TRANSVERSAL_KEYWORDS = (
    'comunicac', 'expres', 'redacci', 'ortograf',
    'trabajo en equipo', 'colaborativ',
    'herramientas informatic', 'utilizar herramientas',
    'razonar cuantitativ', 'matem', 'logica',
    'aprendizaje autonom', 'autogesti',
    'etic', 'valores', 'ciudadan', 'convivencia', 'derechos fundamental', 'cultura de paz', 'enrique low',
    'lectura critica', 'interpretaci',
    'emprend', 'innovaci',
    'seguridad y salud', 'salud ocupacional', 'bienestar', 'actividad fisica', 'habitos salud',
    'ciencias natural',
    'investigaci',
    'recursos financier',
    'atender client',
    'medio ambient', 'ambiental',
    'etapa practica'
)

_JUICIOS_PENDIENTES = {
    '', 'POR EVALUAR', 'PENDIENTE', 'SIN EVALUAR', 'EN FORMACIÓN', 'EN FORMACION',
}


class ErrorImportacion(ValueError):
    """Error legible para el usuario al validar un archivo de importación."""


def _texto(valor):
    if valor is None:
        return ''
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return re.sub(r'\s+', ' ', str(valor).strip())


def _clave(valor):
    texto = unicodedata.normalize('NFKD', _texto(valor))
    return ''.join(c for c in texto if not unicodedata.combining(c)).lower()


def _codigo_programa(valor):
    """Normaliza códigos con versión, por ejemplo ``228118 v 1.0``."""
    texto = _texto(valor)
    coincidencia = re.match(r'(\d+)', texto)
    return coincidencia.group(1) if coincidencia else _clave(texto)


def _nombres_programa_compatibles(nombre_a, nombre_b):
    primero = _clave(nombre_a)
    segundo = _clave(nombre_b)
    if not primero or not segundo:
        return True
    if primero in segundo or segundo in primero:
        return True
    return SequenceMatcher(None, primero, segundo).ratio() >= 0.55


def clasificar_competencia(nombre_competencia):
    if not nombre_competencia:
        return 'tecnica'
    texto = _clave(nombre_competencia)
    for kw in _TECHNICAL_KEYWORDS:
        if kw in texto:
            return 'tecnica'
    for kw in _INGLES_KEYWORDS:
        if kw in texto:
            return 'ingles'
    for kw in _TRANSVERSAL_KEYWORDS:
        if kw in texto:
            return 'transversal'
    return 'tecnica'


def _fecha(valor):
    if isinstance(valor, datetime):
        return valor
    if isinstance(valor, date):
        return datetime.combine(valor, datetime.min.time())
    texto = _texto(valor)
    if not texto:
        return None
    if isinstance(valor, (int, float)) and float(valor) > 20000:
        try:
            return datetime(1899, 12, 30) + timedelta(days=float(valor))
        except (OverflowError, ValueError):
            return None
    for formato in ('%d/%m/%Y %H:%M:%S', '%d/%m/%Y %H:%M', '%d/%m/%Y',
                    '%Y-%m-%d %H:%M:%S', '%Y-%m-%d'):
        try:
            return datetime.strptime(texto, formato)
        except ValueError:
            continue
    return None


def _metadata_fila(label, value, metadata):
    clave = _clave(label).replace(':', '')
    if clave == 'ficha de caracterizacion':
        metadata['codigo_ficha'] = _texto(value)
        return True
    elif clave in ('codigo', 'codigo programa', 'cogigo'):
        metadata['codigo_programa'] = _texto(value)
        return True
    elif clave in ('version', 'version programa', 'version del programa'):
        metadata['version_programa'] = _texto(value)
        return True
    elif 'denominacion' in clave:
        metadata['nombre_programa'] = _texto(value)
        return True
    elif 'modalidad' in clave:
        metadata['modalidad_formacion'] = _texto(value)
        return True
    elif clave == 'regional':
        metadata['regional'] = _texto(value)
        return True
    elif 'centro de formacion' in clave:
        metadata['centro_formacion'] = _texto(value)
        return True
    elif 'fecha del reporte' in clave:
        metadata['fecha_reporte'] = _fecha(value).date() if _fecha(value) else None
        return True
    elif 'fecha inicio' in clave:
        metadata['fecha_inicio'] = _fecha(value).date() if _fecha(value) else None
        return True
    elif 'fecha fin' in clave:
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


def _estado_aprendiz(valor):
    estado = _clave(valor).upper().replace(' ', '_').replace('-', '_')
    return estado or 'EN_FORMACION'


def _juicio_evaluado(juicio):
    """Indica si un juicio contiene un resultado que se debe anunciar."""
    return _texto(juicio).upper() not in _JUICIOS_PENDIENTES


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


def _formatear_fecha_colombia(dt):
    """Formatea un datetime UTC naive en hora local de Colombia."""
    if not dt:
        return None
    utc_dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
    try:
        local_dt = utc_dt.astimezone(ZoneInfo('America/Bogota'))
    except ZoneInfoNotFoundError:
        local_dt = utc_dt.astimezone(timezone(timedelta(hours=-5)))
    return local_dt.strftime('%d/%m/%Y %H:%M')


def _acumular_rap_evaluado(acumulado, competencia, rap, funcionario, juicio_texto):
    comp = _texto(competencia) or 'Sin competencia'
    rap_txt = _texto(rap) or 'Resultado sin especificar'
    evaluador = strip_document_id(_texto(funcionario)) or 'Sin evaluador registrado'
    clave = (comp, rap_txt, evaluador)
    entrada = acumulado.setdefault(clave, {
        'competencia': comp,
        'rap': rap_txt,
        'evaluador': evaluador,
        'evaluados': 0,
        'aprobados': 0,
        'no_aprobados': 0,
    })
    entrada['evaluados'] += 1
    juicio_up = _texto(juicio_texto).upper()
    if 'NO' in juicio_up and 'APROB' in juicio_up:
        entrada['no_aprobados'] += 1
    elif 'APROB' in juicio_up:
        entrada['aprobados'] += 1


def _aprendices_pendientes_evaluacion(ficha_id):
    """Lista aprendices activos con juicios pendientes y su cantidad de RAPs por evaluar."""
    cond_pendiente = or_(
        JuicioEvaluativo.juicio.is_(None),
        func.upper(func.trim(JuicioEvaluativo.juicio)).in_(_JUICIOS_PENDIENTES),
    )
    filas = (
        db.session.query(
            Aprendiz.documento,
            Aprendiz.apellidos,
            Aprendiz.nombre,
            Aprendiz.estado,
            func.count(JuicioEvaluativo.id).label('pendientes'),
        )
        .join(JuicioEvaluativo, JuicioEvaluativo.aprendiz_id == Aprendiz.id)
        .filter(
            Aprendiz.ficha_id == ficha_id,
            Aprendiz.estado.in_(ESTADOS_LLAMADO_LISTA),
            cond_pendiente,
        )
        .group_by(Aprendiz.id, Aprendiz.documento, Aprendiz.apellidos, Aprendiz.nombre, Aprendiz.estado)
        .order_by(Aprendiz.apellidos, Aprendiz.nombre)
        .all()
    )
    return [
        {
            'documento': doc,
            'nombre': f'{apellidos} {nombre}'.strip(),
            'estado': ETIQUETAS_ESTADO.get(estado, estado),
            'pendientes': int(pendientes),
        }
        for doc, apellidos, nombre, estado, pendientes in filas
    ]


def _agrupar_raps_evaluados(raps_map):
    por_comp = {}
    for item in raps_map.values():
        comp = item['competencia']
        por_comp.setdefault(comp, []).append({
            'rap': item['rap'],
            'evaluador': item['evaluador'],
            'evaluados': item['evaluados'],
            'aprobados': item['aprobados'],
            'no_aprobados': item['no_aprobados'],
        })
    resultado = []
    for comp in sorted(por_comp):
        raps = sorted(por_comp[comp], key=lambda x: (x['rap'], x['evaluador']))
        resultado.append({'competencia': comp, 'raps': raps})
    return resultado


def _construir_resumen_modal(resultado, instructor_id, raps_map):
    ficha = resultado['ficha']
    instructor = db.session.get(Instructor, instructor_id) if instructor_id else None
    nombre_instructor = (
        (instructor.nombre or '').strip()
        if instructor else 'Instructor'
    ) or 'Instructor'
    return {
        'ficha_id': ficha.id,
        'ficha_codigo': ficha.codigo,
        'nombre_programa': ficha.nombre_programa,
        'ficha_creada': bool(resultado.get('ficha_creada')),
        'fecha_carga_texto': _formatear_fecha_colombia(utc_now()),
        'instructor_carga': nombre_instructor,
        'nuevos': resultado.get('nuevos', 0),
        'actualizados': resultado.get('actualizados', 0),
        'juicios_nuevos': resultado.get('juicios_nuevos', 0),
        'juicios_actualizados': resultado.get('juicios_actualizados', 0),
        'juicios_repetidos': resultado.get('juicios_repetidos', 0),
        'sesiones_creadas': resultado.get('sesiones_creadas', 0),
        'cambios_estado_aprendices': resultado.get('cambios_estado_aprendices', []),
        'raps_evaluados': _agrupar_raps_evaluados(raps_map),
        'aprendices_pendientes': _aprendices_pendientes_evaluacion(ficha.id),
    }


def _directorio_temporal():
    """Conserva los temporales del worker en el volumen privado persistente."""
    if not has_app_context():
        return None
    carpeta = Path(current_app.config['UPLOAD_FOLDER']) / '.cargas' / 'lecturas'
    carpeta.mkdir(parents=True, exist_ok=True)
    return str(carpeta)


class _RegistrosDisco:
    """Secuencia re-iterable que conserva las filas en un temporal privado."""

    def __init__(self, registros):
        self.archivo = tempfile.TemporaryFile(mode='w+b', dir=_directorio_temporal())
        self.cantidad = 0
        try:
            for registro in registros:
                pickle.dump(registro, self.archivo, protocol=pickle.HIGHEST_PROTOCOL)
                self.cantidad += 1
        except BaseException:
            self.archivo.close()
            raise

    def __len__(self):
        return self.cantidad

    def __iter__(self):
        self.archivo.seek(0)
        for _ in range(self.cantidad):
            yield pickle.load(self.archivo)

    def __getitem__(self, indice):
        if indice < 0:
            indice += self.cantidad
        if indice < 0 or indice >= self.cantidad:
            raise IndexError(indice)
        return next(islice(iter(self), indice, indice + 1))

    def close(self):
        self.archivo.close()


def _parse_rows(rows):
    """Interpreta las filas sin retener el libro ni todos sus registros en RAM."""
    filas = _RegistrosDisco(list(row) for row in rows)
    try:
        return _RegistrosDisco(_iterar_registros(filas))
    finally:
        filas.close()


def _iterar_registros(filas):
    """Convierte filas tabulares en registros; soporta encabezados con tildes."""
    encabezado_idx = None
    indices = {}
    for i, fila in enumerate(filas):
        claves = {_clave(c): pos for pos, c in enumerate(fila) if _texto(c)}
        documento = next((k for k in claves if 'numero de documento' in k or k == 'documento'), None)
        if documento and any('nombre' == k for k in claves):
            encabezado_idx = i
            indices = claves
            break
    if encabezado_idx is None:
        # Plantilla simple: el encabezado es la primera fila.
        fila = filas[0] if filas else []
        indices = {_clave(c): pos for pos, c in enumerate(fila) if _texto(c)}
        encabezado_idx = 0

    def pos(*nombres):
        for nombre in nombres:
            if nombre in indices:
                return indices[nombre]
        for clave, valor in indices.items():
            if any(nombre in clave for nombre in nombres):
                return valor
        return None

    p_documento = pos('numero de documento', 'documento')
    p_nombre = pos('nombre')
    p_apellidos = pos('apellidos', 'apellido')
    p_tipo = pos('tipo de documento', 'tipo')
    p_estado = pos('estado')
    p_competencia = pos('competencia')
    p_resultado = pos('resultado de aprendizaje', 'resultado')
    p_juicio = pos('juicio de evaluacion', 'juicio evaluativo', 'juicio')
    p_fecha = pos('fecha y hora del juicio evaluativo', 'fecha juicio', 'fecha')
    p_funcionario = pos('funcionario que registro el juicio evaluativo', 'funcionario')

    for numero_fila, fila in enumerate(islice(filas, encabezado_idx + 1, None), start=encabezado_idx + 2):
        def get(posicion):
            return fila[posicion] if posicion is not None and posicion < len(fila) else ''

        documento = _texto(get(p_documento))
        if not documento or documento.lower() in ('none', 'nan'):
            continue
        registro = {
            'fila': numero_fila,
            'documento': documento,
            'nombre': _texto(get(p_nombre)),
            'apellidos': _texto(get(p_apellidos)),
            'tipo_documento': _texto(get(p_tipo)) or 'CC',
            'estado': _estado_aprendiz(get(p_estado)),
            'competencia': _texto(get(p_competencia)),
            'resultado_aprendizaje': _texto(get(p_resultado)),
            'juicio': _texto(get(p_juicio)),
            'fecha_fuente_texto': _texto(get(p_fecha)),
            'fecha_juicio': _fecha(get(p_fecha)),
            'funcionario_registro': _texto(get(p_funcionario)),
        }
        yield registro


class _ErrorApertura(Exception):
    """Error al abrir el formato binario del libro (no imputable a metadatos ni filas)."""
    pass


def _leer_con_xlrd(contenido, solo_metadata=False):
    import xlrd
    stream = io.BytesIO(contenido) if isinstance(contenido, bytes) else contenido
    ruta = getattr(stream, 'name', None)
    temporal = None
    try:
        if not isinstance(ruta, (str, os.PathLike)) or not Path(ruta).is_file():
            temporal = tempfile.NamedTemporaryFile(suffix='.xls', delete=False, dir=_directorio_temporal())
            ruta = temporal.name
            stream.seek(0)
            with temporal:
                shutil.copyfileobj(stream, temporal, length=1024 * 1024)
        try:
            libro = xlrd.open_workbook(filename=str(ruta), on_demand=True, use_mmap=True)
        except Exception as exc:
            raise _ErrorApertura('No se pudo abrir como formato .xls (BIFF)') from exc
        try:
            hoja = libro.sheet_by_index(0)
            limite = min(hoja.nrows, 20) if solo_metadata else hoja.nrows
            filas = (hoja.row_values(i) for i in range(limite))
            primeras = list(islice(filas, 20))
            metadata = _extraer_metadata(primeras)
            return metadata, [] if solo_metadata else _parse_rows(chain(primeras, filas))
        finally:
            libro.release_resources()
    finally:
        if temporal is not None:
            Path(temporal.name).unlink(missing_ok=True)


def _leer_con_openpyxl(contenido, solo_metadata=False):
    stream = io.BytesIO(contenido) if isinstance(contenido, bytes) else contenido
    stream.seek(0)
    try:
        libro = openpyxl.load_workbook(stream, read_only=True, data_only=True)
    except Exception as exc:
        raise _ErrorApertura('No se pudo abrir como formato .xlsx (OpenXML)') from exc

    try:
        hoja = libro.active
        filas = iter(hoja.iter_rows(max_row=20 if solo_metadata else None, values_only=True))
        primeras = list(islice(filas, 20))
        metadata = _extraer_metadata(primeras)
        return metadata, [] if solo_metadata else _parse_rows(chain(primeras, filas))
    finally:
        libro.close()


def _leer_archivo(archivo, solo_metadata=False):
    contenido = archivo.stream
    contenido.seek(0)
    extension = (archivo.filename or '').lower().rsplit('.', 1)[-1]
    if extension == 'xls':
        try:
            import xlrd
        except ImportError as exc:
            raise RuntimeError('Para cargar reportes .xls instala la dependencia xlrd==2.0.1.') from exc
        try:
            return _leer_con_xlrd(contenido, solo_metadata=solo_metadata)
        except _ErrorApertura as exc_apertura:
            try:
                return _leer_con_openpyxl(contenido, solo_metadata=solo_metadata)
            except _ErrorApertura:
                raise ErrorImportacion(
                    'El archivo .xls no es válido o está dañado.'
                ) from exc_apertura
    else:
        try:
            return _leer_con_openpyxl(contenido, solo_metadata=solo_metadata)
        except _ErrorApertura as exc_apertura:
            try:
                return _leer_con_xlrd(contenido, solo_metadata=solo_metadata)
            except _ErrorApertura:
                raise ErrorImportacion(
                    'El archivo no es un Excel válido o está dañado.'
                ) from exc_apertura


def leer_metadata_archivo(archivo):
    """Lee solo los metadatos oficiales y deja el archivo en su posición original."""
    stream = archivo.stream
    posicion = stream.tell()
    try:
        metadata, _registros = _leer_archivo(archivo, solo_metadata=True)
        return metadata
    finally:
        stream.seek(posicion)


def validar_reporte_ficha(ficha, metadata):
    """Evita mezclar un reporte con otra ficha o programa de formación."""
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
    codigo_ficha_programa = _codigo_programa(ficha.codigo_programa)
    if not codigo_reporte_programa:
        motivos.append('El reporte no contiene el código del programa.')
    if not codigo_ficha_programa:
        motivos.append(
            'La ficha no tiene registrado el código del programa; completa ese dato antes de cargar el reporte.'
        )
    if codigo_reporte_programa and codigo_ficha_programa and (
        codigo_reporte_programa != codigo_ficha_programa
    ):
        motivos.append(
            'El código del programa no coincide: '
            f'reporte {codigo_reporte_programa} y ficha {codigo_ficha_programa}.'
        )

    if not metadata.get('nombre_programa'):
        motivos.append('El reporte no contiene la denominación del programa.')
    elif not _nombres_programa_compatibles(
        metadata.get('nombre_programa'), ficha.nombre_programa
    ):
        motivos.append('La denominación del programa no coincide con la ficha.')

    if motivos:
        raise ErrorImportacion(
            'Carga bloqueada para proteger los datos. '
            'Debes subir el Reporte de Juicios Evaluativos y la planeación '
            'de la misma ficha y programa. '
            + ' '.join(motivos)
        )

    return metadata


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


def importar_archivo(archivo, ficha_actual, instructor_id, crear_ficha=False):
    """Importa por lotes, en la transacción del llamador y sin commits parciales."""
    metadata, registros = _leer_archivo(archivo)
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
                        for contador in ('nuevos', 'actualizados', 'juicios_nuevos',
                                         'juicios_actualizados', 'juicios_repetidos', 'sesiones_creadas'):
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


def _importar_lote(archivo, ficha_actual, instructor_id, crear_ficha, metadata, registros, vistos, raps_map=None):
    """Resuelve un lote acotado y conserva la identidad de juicios entre lotes."""
    ficha, ficha_creada = _resolver_ficha(
        ficha_actual, metadata, instructor_id, crear_ficha
    )
    carga_inicial_juicios = not JuicioEvaluativo.query.filter_by(ficha_id=ficha.id).first()
    solo_agregar = bool(metadata.get('_solo_agregar'))

    if metadata.get('codigo_ficha') and not solo_agregar:
        ficha.codigo = metadata['codigo_ficha']
        ficha.codigo_ficha = metadata['codigo_ficha']
    if metadata.get('codigo_programa') and not solo_agregar:
        ficha.codigo_programa = metadata['codigo_programa']
    for campo in ('nombre_programa', 'fecha_inicio', 'fecha_fin'):
        if metadata.get(campo) and not solo_agregar:
            setattr(ficha, campo, metadata[campo])

    asociacion = FichaInstructor.query.filter_by(
        ficha_id=ficha.id, instructor_id=instructor_id
    ).first()
    if not asociacion:
        db.session.add(FichaInstructor(ficha_id=ficha.id, instructor_id=instructor_id))

    nuevos = actualizados = 0
    juicios_nuevos = juicios_actualizados = juicios_repetidos = 0
    aprendices_juicios_modificados = set()
    cambios_estado_aprendices = []
    errores = []
    if raps_map is None:
        raps_map = {}

    # Precarga en memoria para que cada fila se resuelva con O(1) lookups.
    # La importación oficial suele traer miles de filas; no conviene hacer un
    # round-trip a PostgreSQL por cada aprendiz o juicio.
    aprendices_db = {
        a.documento: a
        for a in Aprendiz.query.filter(
            Aprendiz.ficha_id == ficha.id,
            Aprendiz.documento.in_({r['documento'] for r in registros}),
        ).all()
    }

    # Primera pasada: preparar aprendices nuevos y actualizar los existentes.
    # Los nuevos se insertan con bulk_insert_mappings más abajo; crear objetos
    # ORM y hacer flush por fila vuelve la importación sensible a la latencia.
    aprendices_pendientes = {}
    registros_validos = []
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

    # La huella anterior incluía el juicio, la fecha y el funcionario. Todos
    # son datos que pueden cambiar en el siguiente reporte, así que ese diseño
    # convertía una actualización de estado en un registro nuevo. La consulta
    # por aprendiz permite encontrar también registros creados con la huella
    # anterior y migrarlos de forma transparente al nuevo comportamiento.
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
            ficha.id,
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
                JuicioEvaluativo.ficha_id == ficha.id,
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

    # Segunda pasada: preparar todos los juicios para una inserción masiva.
    # Los duplicados dentro del mismo archivo se resuelven en memoria.
    juicios_pendientes = {}
    juicios_modificados = set()
    for registro, documento in registros_validos:
        if 'clave_juicio' not in registro:
            continue
        clave = registro['clave_juicio']
        if clave in juicios_pendientes:
            # Si el reporte trae el mismo resultado más de una vez, conserva
            # la última versión en memoria y no crea otra fila.
            pendiente = juicios_pendientes[clave]
            pendiente.update({
                'tipo_competencia': clasificar_competencia(registro['competencia']),
                'juicio': registro['juicio'],
                'fecha_juicio': registro['fecha_juicio'],
                'fecha_fuente_texto': registro['fecha_fuente_texto'],
                'funcionario_registro': registro['funcionario_registro'],
                'fuente_archivo': _texto(archivo.filename)[:255],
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
                'fuente_archivo': _texto(archivo.filename)[:255],
                'huella': registro['huella_calc'],
                'importado_en': utc_now(),
            }
            juicios_nuevos += 1
            vistos.execute('INSERT OR IGNORE INTO nuevos (huella) VALUES (?)', (registro['huella_calc'],))
        elif solo_agregar:
            juicios_repetidos += 1
        else:
            if _actualizar_datos_juicio(
                juicios_db[clave],
                registro,
                archivo.filename,
            ):
                if vistos.execute('SELECT 1 FROM nuevos WHERE huella = ?',
                                  (registro['huella_calc'],)).fetchone():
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
                raps_map,
                juicio.competencia,
                juicio.resultado_aprendizaje,
                juicio.funcionario_registro,
                juicio.juicio,
            )
    for datos in juicios_pendientes.values():
        if _juicio_evaluado(datos['juicio']):
            aprendices_juicios_modificados.add(datos['aprendiz_id'])
            _acumular_rap_evaluado(
                raps_map,
                datos['competencia'],
                datos['resultado_aprendizaje'],
                datos['funcionario_registro'],
                datos['juicio'],
            )

    if juicios_pendientes:
        db.session.bulk_insert_mappings(
            JuicioEvaluativo,
            list(juicios_pendientes.values()),
        )
        db.session.flush()
        # Recuperar una sola vez los IDs de los juicios nuevos y conservar la
        # misma forma de lookup para los ya existentes.
        huellas_consulta = [
            datos['huella'] for datos in juicios_pendientes.values()
        ]
        juicios_nuevos_db = JuicioEvaluativo.query.filter(
            JuicioEvaluativo.huella.in_(huellas_consulta)
        ).all()
        juicios_db.update({
            _clave_juicio(
                juicio.ficha_id,
                juicio.aprendiz_id,
                juicio.competencia,
                juicio.resultado_aprendizaje,
            ): juicio
            for juicio in juicios_nuevos_db
        })

    # Consultar únicamente los vínculos relevantes. Antes se cargaba todo el
    # historial de juicios del instructor en cada importación.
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

    # Resolver las sesiones en una consulta, en lugar de ejecutar un SELECT
    # por cada fecha distinta del reporte.
    sesiones_creadas = 0
    fechas_unicas = sorted({
        registro['fecha_juicio'].date()
        for registro in registros
        if registro['fecha_juicio'] is not None
    })
    if fechas_unicas:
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
        if sesiones_pendientes:
            db.session.bulk_insert_mappings(
                SesionAsistencia,
                sesiones_pendientes,
            )
            sesiones_creadas = len(sesiones_pendientes)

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
