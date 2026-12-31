"""Servicios de carga y empaquetado ZIP para vistas de planeación."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from flask import current_app
from werkzeug.utils import secure_filename

from app import db
from app.models import TIPO_PLANEACION, TIPO_PROGRAMA, TIPO_REPORTE_JUICIOS
from app.services.archivos import ArchivoService, ErrorArchivo, resolver_archivo_subido
from app.services.importacion_ficha import ErrorImportacion
from app.services.importacion_jobs import encolar_recalculo_resumen
from app.services.planeacion import comparar_fuentes, parsear_planeacion
from app.services.programa_formacion import parsear_programa
from app.services.respuestas_planeacion import metadata_ficha
from app.services.resultados_persistidos import guardar_contenido_documento
from app.services.versiones_archivos import actualizar_estado, crear_version, ultima_version


def procesar_subida_documento_planeacion(ficha, usuario_id, archivo, tipo, encolar_recalculo_fn=None):
    """Procesa la carga individual de planeación (.xlsx) o programa (.pdf)."""
    es_planeacion = tipo == TIPO_PLANEACION
    etiqueta = 'planeación' if es_planeacion else 'programa de formación'
    version = None
    guardado_confirmado = False
    try:
        version = crear_version(archivo, ficha.id, usuario_id, tipo)
        ruta = Path(current_app.config['UPLOAD_FOLDER']) / version.ruta_archivo
        if es_planeacion:
            contenido = parsear_planeacion(ruta)
            alineacion = comparar_fuentes(contenido['metadata'], metadata_ficha(ficha))
            motivos = list(alineacion['motivos'])
            if not alineacion['codigo_planeacion']:
                motivos.append('La planeación no contiene el código del programa.')
            if not alineacion['codigo_ficha']:
                motivos.append(
                    f'La ficha {ficha.codigo} no tiene registrado el código del programa; '
                    'complétalo antes de cargar la planeación.'
                )
            if motivos:
                raise ErrorImportacion(
                    f'Carga bloqueada para proteger los datos. La planeación pedagógica no '
                    f'corresponde a la ficha {ficha.codigo}: ' + ' '.join(motivos)
                )
            guardar_contenido_documento(version, contenido, 'planeacion-v1')
            mensaje = (
                f'Planeación cargada como versión {version.version}. '
                f'Se identificaron {contenido["resumen"]["resultados"]} resultados y '
                f'{contenido["resumen"]["horas_total"]:g} horas planificadas.'
            )
        else:
            contenido = parsear_programa(ruta)
            alineacion = comparar_fuentes(contenido['metadata'], metadata_ficha(ficha))
            if not alineacion['alineado']:
                raise ErrorImportacion(
                    'Carga bloqueada para proteger los datos. El programa cargado no '
                    'corresponde al de la ficha: ' + ' '.join(alineacion['motivos'])
                )
            guardar_contenido_documento(version, contenido, 'programa-v1')
            mensaje = (
                f'Programa de formación cargado como versión {version.version}. '
                f'Se leyeron {contenido["resumen"]["competencias"]} competencias, '
                f'{contenido["resumen"]["resultados"]} resultados y '
                f'{contenido["resumen"]["horas_lectivas_declaradas"]:g} horas lectivas.'
            )

        actualizar_estado(version, 'procesado', metadata=contenido['metadata'])
        db.session.commit()
        guardado_confirmado = True
        trabajo_resumen = (encolar_recalculo_fn or encolar_recalculo_resumen)(ficha.id, usuario_id)
        resumen_pendiente = trabajo_resumen is not None and (
            trabajo_resumen.estado == 'error' or bool(trabajo_resumen.error)
        )
        if resumen_pendiente:
            mensaje += (
                ' El archivo quedó guardado, pero los indicadores están pendientes porque '
                'no se pudo iniciar su actualización. Recargue la página más tarde o informe al administrador.'
            )
        return True, ('warning' if resumen_pendiente else 'success'), mensaje, 200
    except (ErrorArchivo, ErrorImportacion, ValueError, OSError) as exc:
        db.session.rollback()
        if guardado_confirmado:
            msg = (
                f'{"La planeación quedó guardada" if es_planeacion else "El programa de formación quedó guardado"} '
                'en el historial, pero no fue posible actualizar los indicadores. Recargue la página más tarde.'
            )
            return True, 'warning', msg, 200
        if version:
            ArchivoService.eliminar(version.ruta_archivo)
        return False, 'error', f'No fue posible cargar {"la planeación" if es_planeacion else "el programa de formación"}: {exc}', 422
    except Exception:
        db.session.rollback()
        if guardado_confirmado:
            msg = (
                f'{"La planeación quedó guardada" if es_planeacion else "El programa de formación quedó guardado"} '
                'en el historial, pero no fue posible actualizar los indicadores. Recargue la página más tarde.'
            )
            return True, 'warning', msg, 200
        if version:
            ArchivoService.eliminar(version.ruta_archivo)
        current_app.logger.exception('Error inesperado al cargar %s', etiqueta)
        msg = (
            f'No fue posible cargar {"la planeación" if es_planeacion else "el programa"} porque el servidor encontró un error. '
            'El archivo no se agregó al historial; revisa el log y vuelve a intentarlo.'
        )
        return False, 'error', msg, 500


def construir_zip_fuentes(ficha):
    """Empaqueta las fuentes vigentes de una ficha en un buffer ZIP en memoria."""
    docs = [
        v for v in (
            ultima_version(ficha.id, TIPO_PLANEACION),
            ultima_version(ficha.id, TIPO_REPORTE_JUICIOS),
            ultima_version(ficha.id, TIPO_PROGRAMA),
        )
        if v
    ]
    if not docs:
        return None, 'sin_docs'

    buffer = io.BytesIO()
    incluidos = 0
    faltantes = []
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
        for ver in docs:
            try:
                raiz, relativa, _ = resolver_archivo_subido(ver.ruta_archivo)
                ruta_fisica = raiz / relativa
                nombre_en_zip = secure_filename(ver.nombre_archivo) or ver.nombre_archivo
                zf.write(ruta_fisica, arcname=nombre_en_zip)
                incluidos += 1
            except OSError:
                faltantes.append(ver.nombre_archivo or f'Versión {ver.id}')
                current_app.logger.warning('No se pudo incluir en ZIP la versión %s de la ficha %s', ver.id, ficha.id)
        if incluidos and faltantes:
            zf.writestr(
                'AVISO_ARCHIVOS_FALTANTES.txt',
                'Este paquete está incompleto. No fue posible recuperar estos archivos del almacenamiento:\n'
                + '\n'.join(faltantes)
                + '\n\nSolicite al administrador que revise el almacenamiento o vuelva a cargar los originales.\n',
            )
    if not incluidos:
        return None, 'sin_recuperar'
    buffer.seek(0)
    return buffer, f'fuentes_ficha_{secure_filename(ficha.codigo or str(ficha.id))}.zip'
