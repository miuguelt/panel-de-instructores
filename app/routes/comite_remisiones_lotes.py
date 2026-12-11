"""Remisión masiva a comité: un informe común para varios aprendices de la ficha.

Las rutas se registran en ``comite_remision_bp``; ``comite_remisiones`` importa
este módulo al final para que el blueprint las incluya.
"""

import io
import zipfile

from flask import abort, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from app import db
from app.models.comite import ESTADO_BORRADOR, LoteRemision
from app.routes.comite_remisiones import (
    MIME_DOCX, _ficha_gestionable, _guardar_documento, comite_remision_bp, servicio,
)
from app.services.debido_proceso import ReglaDebidoProceso


def _lote(lote_id):
    lote = db.session.get(LoteRemision, lote_id)
    if not lote:
        abort(404)
    _ficha_gestionable(lote.ficha_id)
    return lote


@comite_remision_bp.route('/comite/lotes/<int:lote_id>')
@login_required
def lote(lote_id):
    lote = _lote(lote_id)
    remisiones = sorted(lote.remisiones, key=lambda r: (r.aprendiz.apellidos.lower(), r.aprendiz.nombre.lower()))
    return render_template('comite/lote.html', lote=lote, ficha=lote.ficha, remisiones=remisiones,
                           problemas={r.id: servicio.validar_para_radicar(r) for r in remisiones
                                      if r.estado == ESTADO_BORRADOR})


@comite_remision_bp.route('/comite/lotes/<int:lote_id>/guardar', methods=['POST'])
@login_required
def guardar_lote(lote_id):
    lote = _lote(lote_id)
    lote.relato_comun = (request.form.get('relato_comun') or '').strip() or None
    db.session.commit()
    flash('Relato común guardado.', 'success')
    return redirect(url_for('comite_remision.lote', lote_id=lote.id))


@comite_remision_bp.route('/comite/lotes/<int:lote_id>/radicar', methods=['POST'])
@login_required
def radicar_lote(lote_id):
    lote = _lote(lote_id)
    borradores = [r for r in lote.remisiones if r.estado == ESTADO_BORRADOR]
    con_problemas = [r for r in borradores if servicio.validar_para_radicar(r)]
    if not borradores:
        flash('No hay borradores por radicar en este informe.', 'info')
    elif con_problemas:
        nombres = ', '.join(r.aprendiz.nombre_completo for r in con_problemas)
        flash(f'Complete las causales y el relato de: {nombres}.', 'error')
    else:
        try:
            for remision in borradores:
                servicio.radicar(remision, current_user.id)
            ruta, sha = _guardar_documento(borradores)
            for remision in borradores:
                remision.documento_ruta, remision.documento_sha256 = ruta, sha
            db.session.commit()
            flash(f'Informe masivo radicado para {len(borradores)} aprendices.', 'success')
        except ReglaDebidoProceso as exc:
            db.session.rollback()
            flash(str(exc), 'error')
    return redirect(url_for('comite_remision.lote', lote_id=lote.id))


@comite_remision_bp.route('/comite/lotes/<int:lote_id>/formato.docx')
@login_required
def descargar_lote(lote_id):
    from app.services.formato_queja_datos import generar_formato, nombre_descarga

    lote = _lote(lote_id)
    vigentes = [r for r in lote.remisiones if r.estado != 'anulada']
    if not vigentes:
        abort(404)
    from app.models.instructor import Instructor
    autor = db.session.get(Instructor, lote.creado_por) if lote.creado_por else None
    contenido, _sha = generar_formato(vigentes, autor.nombre if autor else current_user.nombre)
    borrador = any(r.estado == ESTADO_BORRADOR for r in vigentes)
    return send_file(io.BytesIO(contenido), as_attachment=True, mimetype=MIME_DOCX,
                     download_name=nombre_descarga(vigentes, borrador=borrador))


@comite_remision_bp.route('/comite/lotes/<int:lote_id>/individuales.zip')
@login_required
def descargar_lote_zip(lote_id):
    from app.services.formato_queja_datos import generar_formato, nombre_descarga

    lote = _lote(lote_id)
    vigentes = [r for r in lote.remisiones if r.estado != 'anulada']
    if not vigentes:
        abort(404)
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, 'w', compression=zipfile.ZIP_STORED) as paquete:
        for remision in vigentes:
            autor = remision.autor.nombre if remision.autor else current_user.nombre
            contenido, _sha = generar_formato([remision], autor)
            paquete.writestr(nombre_descarga([remision], borrador=remision.estado == ESTADO_BORRADOR), contenido)
    salida.seek(0)
    return send_file(salida, as_attachment=True, mimetype='application/zip',
                     download_name=f'Quejas_comite_ficha_{lote.ficha.codigo}.zip')
