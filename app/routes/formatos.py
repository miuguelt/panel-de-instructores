"""Módulo de Informes y formatos institucionales (iniciando con actas por ficha)."""

from __future__ import annotations

import io
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from flask_login import current_user, login_required

from app import db
from app.models.acta import (
    ActaFicha,
    ESTADO_ACTA_APROBADA,
    ESTADO_ACTA_BORRADOR,
    ORDEN_TIPOS_ACTA,
    TIPO_ACTA_AVANCE,
    TIPOS_ACTA,
)
from app.models.aprendiz import Aprendiz
from app.models.corte import Corte
from app.models.ficha import Ficha
from app.services.actas_ciclo import (
    ErrorCicloActa,
    actualizar_borrador_acta,
    aprobar_acta,
    crear_borrador_acta,
    crear_nueva_version_acta,
    eliminar_borrador_acta,
    nombre_descarga_acta,
    resolver_imagen_acta,
)
from app.services.actas_docx import generar_docx_acta
from app.services.archivos import ArchivoService, ErrorArchivo, resolver_archivo_subido
from app.services.inventario_documental import (
    generar_inventario_documental,
    nombre_descarga_inventario,
)
from app.services.permisos import puede_gestionar_ficha

formatos_bp = Blueprint('formatos', __name__)

CATALOGO_FORMATOS = (
    {
        'id': 'actas_ficha',
        'titulo': 'Actas por ficha (GOR-F-084 V02)',
        'descripcion': (
            'Genera, edita, aprueba y descarga por separado el acta de inicio, '
            'las actas de avance y el acta de cierre de cada ficha.'
        ),
        'estado': 'disponible',
    },
    {
        'id': 'inventario_documental',
        'titulo': 'Inventario documental (GD-F-004 V06)',
        'descripcion': (
            'Diligencia el Formato Único de Inventario Documental por ficha: la serie '
            'Historias académicas-ejecución con una fila por cada aprendiz matriculado.'
        ),
        'estado': 'disponible',
    },
)


def _cargar_ficha_autorizada(ficha_id: int) -> Ficha | None:
    ficha = db.session.get(Ficha, ficha_id)
    if not puede_gestionar_ficha(ficha):
        return None
    return ficha


def _cargar_acta_autorizada(ficha_id: int, acta_id: int) -> tuple[Ficha, ActaFicha] | tuple[None, None]:
    ficha = _cargar_ficha_autorizada(ficha_id)
    if not ficha:
        return None, None
    acta = ActaFicha.query.filter_by(id=acta_id, ficha_id=ficha.id).first()
    if not acta:
        return ficha, None
    return ficha, acta


def _rutas_imagenes_de_acta(acta: ActaFicha) -> set[str]:
    rutas = set()
    for item in acta.compromisos:
        if item.get('firma_imagen_ruta'):
            rutas.add(item['firma_imagen_ruta'])
    for item in acta.asistentes:
        if item.get('firma_imagen_ruta'):
            rutas.add(item['firma_imagen_ruta'])
    for item in acta.anexos_imagenes:
        if item.get('ruta'):
            rutas.add(item['ruta'])
    return rutas


@formatos_bp.route('/formatos')
@login_required
def index():
    """Área general de Informes y formatos con selector de ficha."""
    from app.routes.instructor import obtener_fichas

    fichas = obtener_fichas()
    ficha_ids = [f.id for f in fichas]
    resumen_actas = {}
    if ficha_ids:
        actas = (
            ActaFicha.query
            .filter(ActaFicha.ficha_id.in_(ficha_ids), ActaFicha.es_vigente.is_(True))
            .order_by(ActaFicha.actualizada_en.desc())
            .all()
        )
        for acta in actas:
            info = resumen_actas.setdefault(
                acta.ficha_id,
                {'inicio': None, 'avance': [], 'cierre': None, 'aprobadas': 0},
            )
            if acta.estado == ESTADO_ACTA_APROBADA:
                info['aprobadas'] += 1
            if acta.tipo == TIPO_ACTA_AVANCE:
                info['avance'].append(acta)
            else:
                info[acta.tipo] = acta

    resumen_aprendices = {}
    if ficha_ids:
        conteos = (
            db.session.query(Aprendiz.ficha_id, db.func.count(Aprendiz.id))
            .filter(Aprendiz.ficha_id.in_(ficha_ids))
            .group_by(Aprendiz.ficha_id)
            .all()
        )
        resumen_aprendices = dict(conteos)

    return render_template(
        'formatos/index.html',
        fichas=fichas,
        resumen_actas=resumen_actas,
        resumen_aprendices=resumen_aprendices,
        catalogo_formatos=CATALOGO_FORMATOS,
    )


@formatos_bp.route('/fichas/<int:ficha_id>/formatos')
@login_required
def ficha_formatos(ficha_id: int):
    """Panel de informes y formatos de una ficha (Inicio, Avance y Cierre)."""
    ficha = _cargar_ficha_autorizada(ficha_id)
    if not ficha:
        flash('Ficha no encontrada.', 'error')
        return redirect(url_for('formatos.index'))

    todas = (
        ActaFicha.query
        .filter_by(ficha_id=ficha.id)
        .order_by(ActaFicha.fecha_reunion.desc(), ActaFicha.version.desc(), ActaFicha.id.desc())
        .all()
    )
    por_tipo = {tipo: [] for tipo in ORDEN_TIPOS_ACTA}
    for acta in todas:
        if acta.tipo in por_tipo:
            por_tipo[acta.tipo].append(acta)

    cortes = Corte.query.filter_by(ficha_id=ficha.id).order_by(Corte.fecha_inicio.asc()).all()
    total_aprendices = Aprendiz.query.filter_by(ficha_id=ficha.id).count()
    return render_template(
        'formatos/ficha.html',
        ficha=ficha,
        por_tipo=por_tipo,
        tipos_acta=TIPOS_ACTA,
        orden_tipos=ORDEN_TIPOS_ACTA,
        cortes=cortes,
        total_aprendices=total_aprendices,
        catalogo_formatos=CATALOGO_FORMATOS,
    )


@formatos_bp.route('/fichas/<int:ficha_id>/formatos/inventario/descargar')
@login_required
def descargar_inventario(ficha_id: int):
    """Descarga el inventario documental GD-F-004 diligenciado con la ficha."""
    ficha = _cargar_ficha_autorizada(ficha_id)
    if not ficha:
        abort(404)

    aprendices = Aprendiz.query.filter_by(ficha_id=ficha.id).all()
    try:
        contenido = generar_inventario_documental(ficha, aprendices)
    except FileNotFoundError:
        current_app.logger.exception(
            'No se encontró la plantilla GD-F-004 al generar el inventario de la ficha %s.', ficha.id
        )
        flash('No se encontró la plantilla del formato GD-F-004. Contacta al administrador.', 'error')
        return redirect(url_for('formatos.ficha_formatos', ficha_id=ficha.id))

    return send_file(
        io.BytesIO(contenido),
        as_attachment=True,
        download_name=nombre_descarga_inventario(ficha),
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )


@formatos_bp.route('/fichas/<int:ficha_id>/formatos/actas/nueva/<tipo>', methods=['POST'])
@login_required
def crear_acta(ficha_id: int, tipo: str):
    """Crea un borrador prellenado de acta (inicio, avance o cierre) para la ficha."""
    ficha = _cargar_ficha_autorizada(ficha_id)
    if not ficha:
        flash('Ficha no encontrada.', 'error')
        return redirect(url_for('formatos.index'))

    corte_id = request.form.get('corte_id', type=int)
    try:
        acta = crear_borrador_acta(ficha, current_user, tipo, corte_id=corte_id)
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

    return render_template(
        'formatos/acta_detalle.html',
        ficha=ficha,
        acta=acta,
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


@formatos_bp.route('/fichas/<int:ficha_id>/formatos/actas/<int:acta_id>/descargar')
@login_required
def descargar_acta(ficha_id: int, acta_id: int):
    """Descarga el documento GOR-F-084 V02 oficial guardado (o borrador de revisión)."""
    ficha, acta = _cargar_acta_autorizada(ficha_id, acta_id)
    if not ficha or not acta:
        abort(404)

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
