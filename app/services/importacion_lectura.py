"""Spool en disco y normalización tabular de filas de importación."""

from itertools import islice
from pathlib import Path
import pickle
import tempfile

from flask import current_app, has_app_context

from app.services.importacion_texto import (
    _clave,
    _estado_aprendiz,
    _fecha,
    _texto,
)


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
        if documento and any(k in ('nombre', 'nombres') for k in claves):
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
    p_nombre = pos('nombre', 'nombres')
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
        yield {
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


class _ErrorApertura(Exception):
    """Error al abrir el formato binario del libro (no imputable a metadatos ni filas)."""
