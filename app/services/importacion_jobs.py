"""Cola Redis para importaciones pesadas de reportes Excel."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import redis


class ColaImportacionesNoDisponible(RuntimeError):
    """Redis no está configurado o no acepta trabajos."""


def _cliente_redis(socket_timeout=3):
    """Crea y verifica un cliente Redis.

    Las publicaciones web usan un timeout corto. El worker pasa un timeout
    mayor que el BLPOP para que una cola vacía no se confunda con una caída de
    Redis.
    """
    redis_url = (os.getenv('REDIS_URL') or '').strip().strip('"').strip("'")
    if not redis_url or redis_url.startswith('memory://'):
        raise ColaImportacionesNoDisponible('REDIS_URL no está configurada para la cola.')
    cliente = None
    try:
        from app import _encode_redis_url
        redis_url = _encode_redis_url(redis_url)
        cliente = redis.Redis.from_url(
            redis_url,
            decode_responses=True,
            socket_connect_timeout=3,
            socket_timeout=socket_timeout,
            health_check_interval=30,
        )
        # Redis.from_url() solo construye el cliente. El ping es obligatorio
        # para que el worker no muera después, sin diagnóstico, al ejecutar
        # BLPOP contra un host/puerto equivocado o con una contraseña inválida.
        cliente.ping()
        return cliente
    except Exception as exc:
        if cliente is not None:
            try:
                cliente.close()
            except Exception:
                pass
        destino = _redis_destino(redis_url)
        raise ColaImportacionesNoDisponible(
            f'Redis no responde en {destino}: {type(exc).__name__}: {exc}'
        ) from exc


def _redis_destino(redis_url=None):
    """Resume el endpoint Redis sin imprimir sus credenciales."""
    from urllib.parse import urlsplit

    raw = (redis_url if redis_url is not None else os.getenv('REDIS_URL') or '')
    raw = raw.strip().strip('"').strip("'")
    if not raw:
        return 'NO_DEFINIDO'
    try:
        from app import _encode_redis_url
        raw = _encode_redis_url(raw)
    except Exception:
        pass
    try:
        parsed = urlsplit(raw)
        host = parsed.hostname or 'sin-host'
        port = parsed.port or (6379 if parsed.scheme in ('redis', 'rediss') else 'sin-puerto')
        return f'{parsed.scheme or "sin-scheme"}://{host}:{port}{parsed.path or ""}'
    except Exception as exc:
        return f'INVALIDO ({type(exc).__name__}: {exc})'


def encolar_importacion(job_id: int, queue_name: str) -> None:
    """Publica un ID de trabajo; el worker lo procesa de forma durable."""
    try:
        cliente = _cliente_redis()
        cliente.rpush(queue_name, str(job_id))
        cliente.close()
    except ColaImportacionesNoDisponible:
        raise
    except Exception as exc:
        raise ColaImportacionesNoDisponible(
            f'No se pudo publicar el trabajo en Redis: {exc}'
        ) from exc


def _encolar_trabajo_unico(
    ficha_id: int,
    instructor_id: int | None,
    tipo_trabajo: str,
    nombre_archivo: str,
    intervalo_minimo: timedelta | None = None,
):
    """Crea un trabajo coalescente si no hay uno encolado del mismo tipo para la ficha.

    Con ``intervalo_minimo`` tampoco se crea si ya se creó uno del mismo tipo
    dentro de esa ventana, sin importar su estado. Así una vista muy visitada
    no mantiene al worker recalculando la misma ficha sin pausa.
    """
    from flask import current_app

    from app import db
    from app.models import Ficha, ImportacionJob

    existente = ImportacionJob.query.filter_by(
        ficha_id=ficha_id,
        tipo_trabajo=tipo_trabajo,
        estado='encolado',
    ).first()
    if existente is not None:
        return existente
    if intervalo_minimo is not None:
        desde = datetime.now(timezone.utc).replace(tzinfo=None) - intervalo_minimo
        reciente = ImportacionJob.query.filter(
            ImportacionJob.ficha_id == ficha_id,
            ImportacionJob.tipo_trabajo == tipo_trabajo,
            ImportacionJob.creado_en >= desde,
        ).order_by(ImportacionJob.creado_en.desc()).first()
        if reciente is not None:
            return reciente

    inst_id = instructor_id
    if not inst_id and ficha_id:
        ficha = db.session.get(Ficha, ficha_id)
        inst_id = ficha.instructor_id if ficha else None
    if not inst_id:
        return None

    trabajo = ImportacionJob(
        ficha_id=ficha_id,
        instructor_id=inst_id,
        tipo_trabajo=tipo_trabajo,
        archivo_path='',
        nombre_archivo=nombre_archivo,
        estado='encolado',
    )
    db.session.add(trabajo)
    db.session.commit()
    try:
        encolar_importacion(trabajo.id, current_app.config['IMPORT_QUEUE_NAME'])
    except ColaImportacionesNoDisponible as exc:
        # Se conserva en estado 'encolado' para que el worker lo recupere desde BD.
        current_app.logger.warning(
            'No se pudo publicar %s de la ficha %s en Redis (permanece encolado en BD): %s',
            tipo_trabajo, ficha_id, exc,
        )
    return trabajo


def encolar_indicadores_ficha(
    ficha_id: int,
    instructor_id: int | None = None,
    intervalo_minimo: timedelta | None = None,
):
    """Encola el recálculo coalescente de alertas y ranking cuando el modo asíncrono está activo.

    Las escrituras (asistencia, entregas, tareas) encolan sin ventana. Las
    vistas de solo lectura pasan ``intervalo_minimo`` para recoger únicamente
    los cambios que dependen de la fecha.
    """
    from flask import current_app

    if not current_app.config.get('IMPORTACIONES_ASINCRONAS'):
        return None
    return _encolar_trabajo_unico(
        ficha_id,
        instructor_id,
        'indicadores_ficha',
        'indicadores de ficha',
        intervalo_minimo=intervalo_minimo,
    )


# Read-only views only need to pick up date-driven changes: every write
# (attendance, deliveries, tasks, evaluations) enqueues its own recalculation.
INTERVALO_REFRESCO_LECTURA = timedelta(minutes=10)


def refrescar_indicadores_en_lectura(ficha_id: int, instructor_id: int | None = None, calcular=None) -> bool:
    """Refresca alertas y ranking al abrir una vista de solo lectura.

    En modo asíncrono encola el recálculo (como máximo uno cada
    ``INTERVALO_REFRESCO_LECTURA``) y la vista muestra lo ya persistido, sin
    esperar el cálculo de toda la ficha. En modo síncrono ejecuta ``calcular``.
    Devuelve True si el cálculo se hizo dentro de la petición.
    """
    from flask import current_app

    from app import db

    if not current_app.config.get('IMPORTACIONES_ASINCRONAS'):
        if calcular is not None:
            calcular()
        return True
    try:
        encolar_indicadores_ficha(ficha_id, instructor_id, intervalo_minimo=INTERVALO_REFRESCO_LECTURA)
    except Exception:
        # Encolar es secundario: la vista se muestra igual con lo persistido.
        db.session.rollback()
        current_app.logger.warning(
            'No se pudo encolar el recálculo de indicadores de la ficha %s.', ficha_id, exc_info=True
        )
    return False


def encolar_recuperacion_fuentes(ficha_id: int, instructor_id: int | None = None):
    """Encola la recuperación automática de fuentes documentales de una ficha."""
    return _encolar_trabajo_unico(
        ficha_id,
        instructor_id,
        'recuperar_fuentes',
        'recuperación de fuentes',
    )


def encolar_recalculo_resumen(ficha_id: int, instructor_id: int):
    """Encola el snapshot de una ficha después de aceptar sus documentos."""
    from datetime import datetime

    from flask import current_app

    from app import db
    from app.models import ImportacionJob

    trabajo = ImportacionJob(
        ficha_id=ficha_id,
        instructor_id=instructor_id,
        tipo_trabajo='resumen_ficha',
        archivo_path='',
        nombre_archivo='resumen calculado',
        estado='encolado',
    )
    db.session.add(trabajo)
    db.session.commit()
    try:
        encolar_importacion(trabajo.id, current_app.config['IMPORT_QUEUE_NAME'])
    except ColaImportacionesNoDisponible as exc:
        trabajo.estado = 'error'
        trabajo.error = str(exc)
        trabajo.terminado_en = datetime.utcnow()
        db.session.commit()
        current_app.logger.warning(
            'No se pudo encolar el resumen de ficha %s: %s', ficha_id, exc,
        )
    return trabajo
