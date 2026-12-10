"""Gestión de fichas, importación del reporte y visión general."""
from uuid import uuid4

from flask import (
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import current_user, login_required
from werkzeug.utils import secure_filename

import app.routes.instructor as _pkg
from app import db
from app.helpers import utc_now
from app.models.archivo_ficha import (
    TIPO_REPORTE_JUICIOS,
)
from app.models.ficha import Ficha
from app.models.importacion import ImportacionJob
from app.services.archivos import ArchivoDuplicado, ArchivoService, ErrorArchivo
from app.services.asistencia import serie_asistencia
from app.services.cortes import corte_actual, corte_visible, cortes_visibles
from app.services.importacion_ficha import (
    ErrorImportacion,
    leer_metadata_archivo,
    resumen_importacion_texto,
)
from app.services.importacion_jobs import (
    ColaImportacionesNoDisponible,
    encolar_importacion,
)
from app.services.permisos import puede_gestionar_ficha
from app.services.resumen_ficha import obtener_resumen_ficha_360
from app.services.versiones_archivos import (
    actualizar_estado,
)

from . import _actualizar_indicadores_carga, instructor_bp


@instructor_bp.route('/fichas', methods=['GET'])
@login_required
def fichas():
    # «Fichas» y «Mis fichas» eran dos listas de lo mismo. Las fichas se importan
    # únicamente desde el reporte Excel oficial en «Mis fichas»; la dirección
    # antigua lleva allí (302, no 301, para no romper marcadores).
    return redirect(url_for('instructor.dashboard'))


def _resumen_importacion(resultado):
    return resumen_importacion_texto(resultado)


@instructor_bp.route('/fichas/importar-reporte', methods=['POST'])
@login_required
def importar_reporte_ficha():
    archivo = request.files.get('archivo')
    if not archivo or not archivo.filename.lower().endswith(('.xlsx', '.xls')):
        flash('Selecciona el Reporte de Juicios Evaluativos en formato .xls o .xlsx.', 'error')
        return redirect(url_for('instructor.fichas'))

    try:
        if current_app.config.get('IMPORTACIONES_ASINCRONAS'):
            metadata = leer_metadata_archivo(archivo)
            if not metadata.get('codigo_ficha'):
                raise ErrorImportacion('No se encontró “Ficha de Caracterización” en el reporte.')
            if not metadata.get('nombre_programa'):
                raise ErrorImportacion('No se encontró “Denominación” en el reporte.')

            nombre_archivo = secure_filename(archivo.filename) or 'reporte.xls'
            ruta = ArchivoService.guardar_crudo(
                archivo,
                carpeta='importaciones_nuevas',
                nombre_archivo=f'{uuid4().hex}_{nombre_archivo}',
            )
            job = ImportacionJob(
                ficha_id=None,
                instructor_id=current_user.id,
                tipo_trabajo='nueva_ficha',
                archivo_path=ruta,
                nombre_archivo=nombre_archivo,
                estado='encolado',
            )
            db.session.add(job)
            db.session.commit()
            try:
                encolar_importacion(job.id, current_app.config['IMPORT_QUEUE_NAME'])
            except ColaImportacionesNoDisponible as exc:
                db.session.rollback()
                job = db.session.get(ImportacionJob, job.id)
                if job:
                    job.estado = 'error'
                    job.error = 'No fue posible conectar con la cola de procesamiento.'
                    job.terminado_en = utc_now()
                    db.session.commit()
                raise RuntimeError(
                    'No fue posible poner la importación en cola. '
                    'Revisa REDIS_URL y que el worker esté activo.'
                ) from exc

            flash(
                f'Solicitud recibida correctamente (trabajo #{job.id}). '
                'La ficha y sus juicios se están importando en segundo plano; '
                'puedes seguir usando el panel.',
                'success',
            )
            return redirect(url_for('instructor.dashboard', importacion_id=job.id))

        resultado = _pkg.importar_archivo(
            archivo,
            ficha_actual=None,
            instructor_id=current_user.id,
            crear_ficha=True,
        )
        ficha = resultado['ficha']
        db.session.commit()
        archivos_respaldo = []
        try:
            archivo.stream.seek(0)
            version = _pkg.crear_version(
                archivo,
                ficha.id,
                current_user.id,
                TIPO_REPORTE_JUICIOS,
                metadata=resultado.get('metadata'),
                permitir_existente=True,
                archivos_creados=archivos_respaldo,
            )
            actualizar_estado(version, 'procesado', detalle=_resumen_importacion(resultado))
            db.session.commit()
        except ArchivoDuplicado as exc:
            db.session.rollback()
            flash(str(exc), 'warning')
        except Exception:
            db.session.rollback()
            for ruta_nueva in archivos_respaldo:
                ArchivoService.eliminar(ruta_nueva)
            current_app.logger.exception('La ficha se importó, pero no se pudo guardar la versión del reporte.')
            flash(
                'Los datos de la ficha se importaron, pero no fue posible guardar el reporte original. '
                'Vuelva a cargar el reporte para conservar su respaldo descargable.',
                'warning',
            )
        _actualizar_indicadores_carga(ficha.id)
        if resultado.get('resumen_modal'):
            session['resumen_importacion_modal'] = resultado['resumen_modal']

        accion = 'creada' if resultado['ficha_creada'] else 'actualizada'
        mensaje = (
            f"Ficha {ficha.codigo} {accion} automáticamente. "
            f"{_resumen_importacion(resultado)}"
        )
        if resultado['errores']:
            flash(mensaje + f" {len(resultado['errores'])} filas no se pudieron importar.", 'warning')
            for error in resultado['errores'][:10]:
                flash(error, 'error')
        else:
            flash(mensaje, 'success')
        return redirect(url_for('instructor.aprendices', ficha_id=ficha.id))
    except (ErrorArchivo, ErrorImportacion, RuntimeError) as exc:
        db.session.rollback()
        flash(str(exc), 'error')
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Error inesperado al crear una ficha desde el reporte')
        flash('No fue posible procesar el reporte. Verifica el archivo e inténtalo de nuevo.', 'error')
    return redirect(url_for('instructor.fichas'))


@instructor_bp.route('/fichas/<int:ficha_id>')
@instructor_bp.route('/fichas/<int:ficha_id>/resumen')
@login_required
def vision_general(ficha_id):
    ficha = db.session.get(Ficha, ficha_id)
    if not ficha or not puede_gestionar_ficha(ficha):
        flash('Ficha no encontrada o sin permisos de acceso.', 'error')
        return redirect(url_for('instructor.fichas'))

    # Sin parámetro: corte activo. Parámetro vacío: el instructor eligió
    # "Todo el periodo lectivo", que no debe volver al corte activo.
    corte_id = request.args.get('corte_id', type=int)
    if corte_id:
        corte_sel = corte_visible(ficha.id, corte_id)
    elif 'corte_id' in request.args:
        corte_sel = None
    else:
        corte_sel = corte_actual(ficha.id)

    resumen = obtener_resumen_ficha_360(
        ficha,
        instructor_id=current_user.id,
        corte_id=corte_sel.id if corte_sel else None,
    )
    cortes = cortes_visibles(ficha.id)
    tendencia_asistencia = [
        punto['pct'] for punto in serie_asistencia(ficha.id, limite=10,
                                                   corte_id=corte_sel.id if corte_sel else None)
    ]

    return render_template(
        'vision_general.html',
        tendencia_asistencia=tendencia_asistencia,
        ficha=ficha,
        resumen=resumen,
        fases_data=resumen.get('fases_data') if resumen else None,
        cortes=cortes,
        corte_actual=corte_sel,
    )
