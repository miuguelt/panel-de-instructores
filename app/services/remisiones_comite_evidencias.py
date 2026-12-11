"""Soportes de una remisión a comité: pantallazos, enlaces y su retiro.

Solo se editan mientras la remisión está en borrador; cada cambio queda en la
bitácora del expediente.
"""

from app.models.comite import RemisionEvidencia
from app.services.debido_proceso import ReglaDebidoProceso
from app.services.remisiones_comite_reglas import registrar_evento, validar_transicion

MAX_EVIDENCIAS = 20
MAX_BYTES_EVIDENCIA = 5 * 1024 * 1024


def agregar_imagen(remision, archivo, descripcion, actor_id):
    """Guarda un pantallazo (subido o pegado desde el portapapeles) como evidencia."""
    from app.services.actas_firmas import ErrorFirma, normalizar_imagen_anexo, validar_nombre_imagen
    from app.services.archivos import ArchivoService, TiposCarpeta

    validar_transicion(remision.estado, 'editar')
    descripcion = (descripcion or '').strip()
    if len(descripcion) < 5:
        raise ReglaDebidoProceso('Describa qué muestra el pantallazo (al menos 5 caracteres).')
    if len(remision.evidencias) >= MAX_EVIDENCIAS:
        raise ReglaDebidoProceso(f'La remisión admite máximo {MAX_EVIDENCIAS} soportes.')
    nombre = archivo.filename or 'pantallazo.png'
    try:
        validar_nombre_imagen(nombre)
        archivo.stream.seek(0)
        contenido = archivo.stream.read(MAX_BYTES_EVIDENCIA + 1)
        if len(contenido) > MAX_BYTES_EVIDENCIA:
            raise ReglaDebidoProceso('Cada pantallazo puede pesar máximo 5 MB.')
        contenido, extension = normalizar_imagen_anexo(contenido)
    except ErrorFirma as exc:
        raise ReglaDebidoProceso(str(exc)) from exc
    base = (nombre.rsplit('.', 1)[0].strip() or 'pantallazo')[:60]
    guardado = ArchivoService.guardar_bytes(
        contenido=contenido, nombre_archivo_original=f'{base}.{extension}',
        carpeta=TiposCarpeta.COMITE, subcarpeta=f'ficha_{remision.ficha_id}/remision_{remision.id}',
    )
    evidencia = RemisionEvidencia(
        tipo='imagen', ruta=guardado.url, nombre_original=nombre[:200], descripcion=descripcion,
        orden=len(remision.evidencias) + 1, subida_por=actor_id,
    )
    remision.evidencias.append(evidencia)
    registrar_evento(remision, 'evidencia', actor_id, nota=f'Pantallazo: {descripcion[:120]}')
    return evidencia


def agregar_enlace(remision, url, descripcion, actor_id):
    validar_transicion(remision.estado, 'editar')
    url = (url or '').strip()
    descripcion = (descripcion or '').strip()
    if not url.lower().startswith(('http://', 'https://')):
        raise ReglaDebidoProceso('El enlace debe empezar por http:// o https://.')
    if len(descripcion) < 5:
        raise ReglaDebidoProceso('Describa el soporte del enlace (al menos 5 caracteres).')
    if len(remision.evidencias) >= MAX_EVIDENCIAS:
        raise ReglaDebidoProceso(f'La remisión admite máximo {MAX_EVIDENCIAS} soportes.')
    evidencia = RemisionEvidencia(tipo='enlace', url=url[:500], descripcion=descripcion,
                                  orden=len(remision.evidencias) + 1, subida_por=actor_id)
    remision.evidencias.append(evidencia)
    registrar_evento(remision, 'evidencia', actor_id, nota=f'Enlace: {descripcion[:120]}')
    return evidencia


def eliminar_evidencia(remision, evidencia_id, actor_id):
    from app.services.archivos import ArchivoService

    validar_transicion(remision.estado, 'editar')
    evidencia = next((e for e in remision.evidencias if e.id == evidencia_id), None)
    if not evidencia:
        raise ReglaDebidoProceso('El soporte no existe en esta remisión.')
    if evidencia.ruta:
        ArchivoService.eliminar(evidencia.ruta)
    remision.evidencias.remove(evidencia)
    registrar_evento(remision, 'evidencia_retirada', actor_id, nota=evidencia.descripcion[:120])
