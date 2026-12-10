"""Bloqueos de archivos entre procesos, compatibles con Windows y Linux."""

import os
import time
from contextlib import contextmanager
from pathlib import Path

from flask import current_app

from app.services.cargas_errores import ErrorCarga


def directorio_privado():
    ruta = Path(current_app.config['UPLOAD_FOLDER']) / '.cargas'
    ruta.mkdir(parents=True, exist_ok=True)
    return ruta


@contextmanager
def bloquear(nombre, espera_segundos=0.0):
    ruta = directorio_privado() / (nombre + '.lock')
    plazo = time.monotonic() + max(0.0, float(espera_segundos or 0.0))
    with open(ruta, 'a+b') as archivo:
        if os.fstat(archivo.fileno()).st_size == 0:
            archivo.write(b'0')
            archivo.flush()
        while True:
            try:
                archivo.seek(0)
                if os.name == 'nt':
                    import msvcrt
                    msvcrt.locking(archivo.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(archivo, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as exc:
                restante = plazo - time.monotonic()
                if restante <= 0:
                    raise ErrorCarga('carga_ocupada', 'La carga está atendiendo otra solicitud. Espere y vuelva a consultar.', 409) from exc
                time.sleep(min(0.05, max(0.005, restante)))
        try:
            yield
        finally:
            archivo.seek(0)
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(archivo.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(archivo, fcntl.LOCK_UN)
