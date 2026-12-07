"""Actas GOR-F-084 V02 por ficha: borrador, edición, aprobación y descarga."""

from __future__ import annotations

from datetime import date
import io

from flask import abort, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from app import db
from app.models.acta import (
    ESTADO_ACTA_APROBADA,
    ESTADO_ACTA_BORRADOR,
    TIPOS_ACTA,
)
from app.routes.formatos import (
    _cargar_acta_autorizada,
    _cargar_ficha_autorizada,
    _rutas_imagenes_de_acta,
    formatos_bp,
)
from app.services.actas_bloques import planificar_bloques_desarrollo
from app.services.actas_ciclo import (
    ErrorCicloActa,
    actualizar_borrador_acta,
    aprobar_acta,
    asegurar_docx_aprobado_actualizado,
    crear_borrador_acta,
    crear_nueva_version_acta,
    eliminar_borrador_acta,
    nombre_descarga_acta,
    regenerar_borrador_acta,
    resolver_imagen_acta,
)
from app.services.actas_docx import generar_docx_acta
from app.services.archivos import ArchivoService, ErrorArchivo, resolver_archivo_subido


@formatos_bp.route('/fichas/<int:ficha_id>/formatos/actas/nueva/<tipo>', methods=['POST'])
@login_required
def crear_acta(ficha_id: int, tipo: str):
    """Crea un borrador prellenado de acta (inicio, avance o cierre) para la ficha."""
    ficha = _cargar_ficha_autorizada(ficha_id)
    if not ficha:
        flash('Ficha no encontrada.', 'error')
        return redirect(url_for('formatos.index'))

    corte_id = request.form.get('corte_id', type=int)
    fecha_raw = (request.form.get('fecha_reunion') or '').strip()
    fecha_reunion = None
    if fecha_raw:
        try:
            fecha_reunion = date.fromisoformat(fecha_raw)
        except ValueError:
            fecha_reunion = None
    datos_reunion = {
        'fecha_reunion': fecha_reunion,
        'hora_inicio': (request.form.get('hora_inicio') or '').strip(),
        'hora_fin': (request.form.get('hora_fin') or '').strip(),
        'lugar_enlace': (request.form.get('lugar_enlace') or '').strip(),
        'modalidad': (request.form.get('modalidad') or '').strip(),
    }
    try:
        acta = crear_borrador_acta(ficha, current_user, tipo, corte_id=corte_id, datos_reunion=datos_reunion)
        flash(f'Borrador de {acta.tipo_etiqueta.lower()} preparado con los datos actuales de la ficha.', 'success')
        return redirect(url_for('formatos.detalle_acta', ficha_id=ficha.id, acta_id=acta.id))
    except ErrorCicloActa as exc:
        flash(str(exc), 'error')
        return redirect(url_for('formatos.ficha_formatos', ficha_id=ficha.id))


@formatos_bp.route('/fichas/<int:ficha_id>/formatos/actas/<int:acta_id>', methods=['GET', 'POST'])
@login_required
def detalle_acta(ficha_id: int, acta_id: int):
    """Vista previa y edición completa de un acta en formato GOR-F-084 V02."""
    ficha, acta = _cargar_acta_autorizada(ficha_id, acta_id)
    if not ficha or not acta:
        flash('Acta o ficha no encontrada.', 'error')
        return redirect(url_for('formatos.ficha_formatos', ficha_id=ficha_id) if ficha else url_for('formatos.index'))

    if request.method == 'POST':
        accion = (request.form.get('accion') or 'guardar').strip()
        try:
            actualizar_borrador_acta(acta, request.form, request.files)
            if accion == 'aprobar':
                aprobar_acta(acta, current_user)
                flash(
                    f'{acta.tipo_etiqueta} No. {acta.numero_acta} aprobada y guardada para descarga.',
                    'success',
                )
            else:
                flash('Borrador guardado correctamente.', 'success')
        except (ErrorCicloActa, ErrorArchivo) as exc:
            db.session.rollback()
            flash(str(exc), 'error')
        return redirect(url_for('formatos.detalle_acta', ficha_id=ficha.id, acta_id=acta.id))

    regenerar_borrador_acta(acta, forzar=False)
    bloques_desarrollo = planificar_bloques_desarrollo(acta.tipo, acta.desarrollo, acta.datos_dict)

    return render_template(
        'formatos/acta_detalle.html',
        ficha=ficha,
        acta=acta,
        bloques_desarrollo=bloques_desarrollo,
        tipos_acta=TIPOS_ACTA,
        estado_borrador=ESTADO_ACTA_BORRADOR,
        estado_aprobada=ESTADO_ACTA_APROBADA,
    )


@formatos_bp.route('/fichas/<int:ficha_id>/formatos/actas/<int:acta_id>/aprobar', methods=['POST'])
@login_required
def aprobar(ficha_id: int, acta_id: int):
    """Aprueba directamente un acta en borrador y persiste el archivo DOCX oficial."""
    ficha, acta = _cargar_acta_autorizada(ficha_id, acta_id)
    if not ficha or not acta:
        flash('Acta no encontrada.', 'error')
        return redirect(url_for('formatos.ficha_formatos', ficha_id=ficha_id) if ficha else url_for('formatos.index'))

    try:
        aprobar_acta(acta, current_user)
        flash(
            f'{acta.tipo_etiqueta} No. {acta.numero_acta} aprobada y guardada para descarga.',
            'success',
        )
    except (ErrorCicloActa, ErrorArchivo) as exc:
        db.session.rollback()
        flash(str(exc), 'error')
    return redirect(url_for('formatos.detalle_acta', ficha_id=ficha.id, acta_id=acta.id))


@formatos_bp.route('/fichas/<int:ficha_id>/formatos/actas/<int:acta_id>/nueva-version', methods=['POST'])
@login_required
def nueva_version(ficha_id: int, acta_id: int):
    """Genera un borrador versionado a partir de un acta ya aprobada."""
    ficha, acta = _cargar_acta_autorizada(ficha_id, acta_id)
    if not ficha or not acta:
        flash('Acta no encontrada.', 'error')
        return redirect(url_for('formatos.ficha_formatos', ficha_id=ficha_id) if ficha else url_for('formatos.index'))

    try:
        nueva = crear_nueva_version_acta(acta, current_user)
        flash(f'Se creó la versión {nueva.version} en borrador para ajustes.', 'success')
        return redirect(url_for('formatos.detalle_acta', ficha_id=ficha.id, acta_id=nueva.id))
    except ErrorCicloActa as exc:
        flash(str(exc), 'error')
        return redirect(url_for('formatos.detalle_acta', ficha_id=ficha.id, acta_id=acta.id))


@formatos_bp.route('/fichas/<int:ficha_id>/formatos/actas/<int:acta_id>/eliminar', methods=['POST'])
@login_required
def eliminar_borrador(ficha_id: int, acta_id: int):
    """Elimina un borrador de acta no aprobado."""
    ficha, acta = _cargar_acta_autorizada(ficha_id, acta_id)
    if not ficha or not acta:
        flash('Acta no encontrada.', 'error')
        return redirect(url_for('formatos.ficha_formatos', ficha_id=ficha_id) if ficha else url_for('formatos.index'))

    try:
        eliminar_borrador_acta(acta)
        flash('Borrador eliminado.', 'success')
    except ErrorCicloActa as exc:
        flash(str(exc), 'error')
        return redirect(url_for('formatos.detalle_acta', ficha_id=ficha.id, acta_id=acta.id))
    return redirect(url_for('formatos.ficha_formatos', ficha_id=ficha.id))


@formatos_bp.route('/fichas/<int:ficha_id>/formatos/actas/<int:acta_id>/regenerar', methods=['POST'])
@login_required
def regenerar_borrador(ficha_id: int, acta_id: int):
    """Regenera un borrador con el modelo actualizado y los datos vigentes de la ficha."""
    ficha, acta = _cargar_acta_autorizada(ficha_id, acta_id)
    if not ficha or not acta:
        flash('Acta no encontrada.', 'error')
        return redirect(url_for('formatos.ficha_formatos', ficha_id=ficha_id) if ficha else url_for('formatos.index'))

    if acta.esta_aprobada:
        flash('No es posible regenerar un acta ya aprobada.', 'error')
    else:
        regenerar_borrador_acta(acta, forzar=True)
        flash('Borrador actualizado con el modelo predefinido y los datos vigentes de la ficha.', 'success')
    return redirect(url_for('formatos.detalle_acta', ficha_id=ficha.id, acta_id=acta.id))


@formatos_bp.route('/fichas/<int:ficha_id>/formatos/actas/<int:acta_id>/descargar')
@login_required
def descargar_acta(ficha_id: int, acta_id: int):
    """Descarga el documento GOR-F-084 V02 oficial guardado (o borrador de revisión)."""
    ficha, acta = _cargar_acta_autorizada(ficha_id, acta_id)
    if not ficha or not acta:
        abort(404)

    if acta.esta_aprobada:
        asegurar_docx_aprobado_actualizado(acta)

    if acta.esta_aprobada and acta.archivo_docx_ruta:
        try:
            raiz, relativa, _ = resolver_archivo_subido(acta.archivo_docx_ruta)
            return ArchivoService.enviar(
                raiz,
                relativa,
                nombre_descarga=acta.archivo_docx_nombre or nombre_descarga_acta(acta),
                inline=False,
            )
        except FileNotFoundError:
            # Respaldo determinista si el volumen fue limpiado: reconstruir desde el registro aprobado.
            pass

    if not acta.esta_aprobada:
        regenerar_borrador_acta(acta, forzar=False)

    contenido, _ = generar_docx_acta(acta, resolver_ruta_imagen=resolver_imagen_acta)
    prefijo = '' if acta.esta_aprobada else 'BORRADOR_'
    nombre = f'{prefijo}{nombre_descarga_acta(acta)}'
    return send_file(
        io.BytesIO(contenido),
        as_attachment=True,
        download_name=nombre,
        mimetype='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    )


@formatos_bp.route('/fichas/<int:ficha_id>/formatos/actas/<int:acta_id>/imagen')
@login_required
def ver_imagen_acta(ficha_id: int, acta_id: int):
    """Sirve de forma segura las imágenes de firmas y anexos vinculadas al acta."""
    ficha, acta = _cargar_acta_autorizada(ficha_id, acta_id)
    if not ficha or not acta:
        abort(404)

    ruta = (request.args.get('ruta') or '').strip()
    if not ruta or ruta not in _rutas_imagenes_de_acta(acta):
        abort(404)

    try:
        raiz, relativa, _ = resolver_archivo_subido(ruta)
    except FileNotFoundError:
        abort(404)

    return ArchivoService.enviar(raiz, relativa, inline=True)
