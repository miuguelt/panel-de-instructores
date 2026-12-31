"""Worker de importaciones Excel para ejecutar como servicio de Compose."""

from __future__ import annotations

import logging
import os
import time

from redis import Redis
from redis.exceptions import RedisError

from app import db
from app.services.alertas import actualizar_alertas_ficha
from app.services.importacion_jobs import _cliente_redis, _redis_destino
from app.services.ranking import actualizar_participacion_ficha
from app.services.worker_jobs import (
    procesar_indicadores as _procesar_indicadores,
    procesar_job,
    procesar_recuperacion_fuentes as _procesar_recuperacion_fuentes,
    procesar_resumen as _procesar_resumen,
    resultado_resumido as _resultado_resumido,
)
from app.services.worker_precargas import (
    encolar_precargas_diarias,
    programar_precargas_si_nuevo_dia,
    recuperar_importaciones_pendientes,
)
from wsgi import app

log = logging.getLogger(__name__)
WORKER_READY_FILE = '/tmp/adso-worker-ready'


def _entero_positivo_entorno(nombre, defecto):
    raw = os.getenv(nombre)
    if raw is None or not raw.strip():
        return defecto
    try:
        valor = int(raw)
        if valor > 0:
            return valor
    except (TypeError, ValueError):
        pass
    log.warning('%s=%r no es válido; se usará %s.', nombre, raw, defecto)
    return defecto


WORKER_BLPOP_TIMEOUT = _entero_positivo_entorno('WORKER_BLPOP_TIMEOUT', 30)
WORKER_SOCKET_TIMEOUT = _entero_positivo_entorno('WORKER_SOCKET_TIMEOUT', 35)
if WORKER_SOCKET_TIMEOUT <= WORKER_BLPOP_TIMEOUT:
    WORKER_SOCKET_TIMEOUT = WORKER_BLPOP_TIMEOUT + 5
    log.warning(
        'WORKER_SOCKET_TIMEOUT debe superar WORKER_BLPOP_TIMEOUT; se ajustó a %s segundos.',
        WORKER_SOCKET_TIMEOUT,
    )


def _encolar_precargas_diarias(hoy=None):
    return encolar_precargas_diarias(app, hoy=hoy)


def _programar_precargas_si_nuevo_dia(ultima_fecha):
    nueva = programar_precargas_si_nuevo_dia(
        app, ultima_fecha, encolar_fn=_encolar_precargas_diarias,
    )
    if nueva != ultima_fecha:
        try:
            from app.services.worker_barridos import ejecutar_barrido_si_nuevo_dia

            ejecutar_barrido_si_nuevo_dia(app, hoy=nueva)
        except Exception:
            log.exception('No se pudo ejecutar el barrido normativo diario.')
    return nueva


def _procesar(job_id):
    return procesar_job(
        app,
        job_id,
        alertas_fn=actualizar_alertas_ficha,
        ranking_fn=actualizar_participacion_ficha,
    )


def _recuperar_importaciones_pendientes(antiguedad_encolado_seg=30, timeout_procesando_min=10):
    return recuperar_importaciones_pendientes(
        app,
        _procesar,
        antiguedad_encolado_seg=antiguedad_encolado_seg,
        timeout_procesando_min=timeout_procesando_min,
    )


def _conectar_redis():
    """Espera Redis al arrancar y deja el error completo en los logs."""
    max_intentos = int(os.getenv('WORKER_REDIS_RETRIES', '12'))
    espera = float(os.getenv('WORKER_REDIS_RETRY_DELAY', '5'))
    for intento in range(1, max_intentos + 1):
        try:
            cliente = _cliente_redis(socket_timeout=WORKER_SOCKET_TIMEOUT)
            log.info(
                'WORKER_REDIS_OK intento=%s cola=%s socket_timeout=%ss',
                intento, app.config['IMPORT_QUEUE_NAME'],
                WORKER_SOCKET_TIMEOUT,
            )
            with open(WORKER_READY_FILE, 'w', encoding='utf-8') as marker:
                marker.write(f'pid={os.getpid()}\n')
            return cliente
        except Exception as exc:
            log.error(
                'WORKER_REDIS_ERROR intento=%s/%s detalle=%s',
                intento, max_intentos, exc,
                exc_info=True,
            )
            if intento < max_intentos:
                time.sleep(espera)
    raise RuntimeError(
        f'El worker no pudo conectar con Redis después de {max_intentos} intentos. '
        f'Destino: {_redis_destino()}'
    )


def _despachar_tareas_periodicas(ultima_fecha_precarga, ultima_revision_tyt, ultima_revision_importaciones):
    try:
        ultima_fecha_precarga = _programar_precargas_si_nuevo_dia(ultima_fecha_precarga)
    except Exception:
        db.session.rollback()
        log.exception('No se pudieron programar las precargas diarias.')

    if time.monotonic() - ultima_revision_tyt >= 300:
        from app.tyt.revision import revisar_hitos
        with app.app_context():
            try:
                revisar_hitos()
            except Exception:
                db.session.rollback()
                log.exception('No se pudo ejecutar la revisión periódica TyT.')
        ultima_revision_tyt = time.monotonic()
    if time.monotonic() - ultima_revision_importaciones >= 30:
        try:
            _recuperar_importaciones_pendientes()
        except Exception:
            log.exception('No se pudieron recuperar todas las importaciones pendientes.')
        ultima_revision_importaciones = time.monotonic()
    return ultima_fecha_precarga, ultima_revision_tyt, ultima_revision_importaciones


def main():
    try:
        redis_client: Redis = _conectar_redis()
    except RuntimeError:
        redis_client = None
        log.warning('La cola no está disponible; se recuperarán las cargas pendientes desde la base de datos.')
    queue_name = app.config['IMPORT_QUEUE_NAME']
    log.info(
        'WORKER_START pid=%s cola=%s blpop_timeout=%ss socket_timeout=%ss',
        os.getpid(), queue_name,
        WORKER_BLPOP_TIMEOUT, WORKER_SOCKET_TIMEOUT,
    )
    ultima_revision_tyt = -300
    ultima_revision_importaciones = -30
    ultima_fecha_precarga = None
    while True:
        with app.app_context():
            try:
                from app.services.notificaciones_push import procesar_push_pendientes
                from app.services.notificaciones_panel_push import procesar_push_instructores_pendientes
                procesar_push_pendientes()
                procesar_push_instructores_pendientes()
            except Exception:
                db.session.rollback()
                log.exception('No se pudieron despachar todos los avisos Web Push pendientes.')
            try:
                from app.services.correos import procesar_correos_pendientes
                procesar_correos_pendientes()
            except Exception:
                db.session.rollback()
                log.exception('No se pudieron despachar todos los correos SMTP pendientes.')
            finally:
                db.session.remove()
        if app.config.get('CARGAS_REANUDABLES_ENABLED'):
            from app.services.cargas_trabajos import procesar_pendientes
            from app.services.cargas_limpieza import limpiar_cargas
            with app.app_context():
                try:
                    procesar_pendientes()
                    limpiar_cargas()
                except Exception:
                    db.session.rollback()
                    log.exception('No se pudieron recuperar todas las cargas pendientes.')
        if redis_client is None:
            try:
                redis_client = _cliente_redis(socket_timeout=WORKER_SOCKET_TIMEOUT)
            except Exception:
                time.sleep(5)
                continue
        ultima_fecha_precarga, ultima_revision_tyt, ultima_revision_importaciones = (
            _despachar_tareas_periodicas(
                ultima_fecha_precarga, ultima_revision_tyt, ultima_revision_importaciones,
            )
        )
        try:
            _nombre, job_id = (
                redis_client.blpop(queue_name, timeout=WORKER_BLPOP_TIMEOUT)
                or (None, None)
            )
        except RedisError as exc:
            log.error('WORKER_REDIS_RUNTIME_ERROR detalle=%s. Se reconectará.', exc, exc_info=True)
            try:
                os.remove(WORKER_READY_FILE)
            except FileNotFoundError:
                pass
            try:
                redis_client.close()
            except RedisError:
                pass
            try:
                redis_client = _conectar_redis()
            except RuntimeError:
                redis_client = None
            continue
        if job_id:
            _procesar(job_id)


if __name__ == '__main__':
    main()
