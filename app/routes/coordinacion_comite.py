"""Área de coordinación: remisiones a comité de todo el centro."""

from app.helpers import fecha_hoy_colombia
import io
from datetime import date

from flask import Blueprint, abort, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from app import db
from app.models.comite import ESTADOS_REMISION, TIPOS_CIERRE, TIPOS_FALTA, RemisionComite
from app.models.instructor import Instructor
from app.services import comite_coordinacion as coordinacion
from app.services import comite_coordinacion_acciones as acciones
from app.services import remisiones_comite as servicio
from app.services.causales_comite import CATALOGO_CAUSALES
from app.services.debido_proceso import ReglaDebidoProceso, plazos_comite
from app.services.permisos import coordinacion_required
from app.services.seguimiento_casos import DECISIONES_COMITE

coordinacion_comite_bp = Blueprint('coordinacion_comite', __name__, template_folder='../templates')


def _filtros():
    filtros = {clave: (request.args.get(clave) or '').strip()
               for clave in ('estado', 'ficha', 'programa', 'instructor', 'causal', 'q', 'vencidas')}
    if filtros['instructor'] and not filtros['instructor'].isdigit():
        filtros['instructor'] = ''
    filtros['estado'] = filtros['estado'] or 'activas'
    return filtros


@coordinacion_comite_bp.route('/comite')
@login_required
@coordinacion_required
def bandeja():
    filtros = _filtros()
    filas = coordinacion.bandeja(filtros)
    if acciones.avisar_cumplimientos_vencidos([f['remision'] for f in filas]):
        db.session.commit()
    instructores = (Instructor.query.join(RemisionComite, RemisionComite.creada_por == Instructor.id)
                    .distinct().order_by(Instructor.nombre).all())
    return render_template(
        'comite/coordinacion_bandeja.html', filas=filas, filtros=filtros,
        indicadores=coordinacion.indicadores(), instructores=instructores,
        causales={c: v['titulo'] for c, v in CATALOGO_CAUSALES.items()}, estados=ESTADOS_REMISION,
        hay_por_citar=any(f['remision'].estado == 'radicada' for f in filas), hoy=fecha_hoy_colombia(),
    )


@coordinacion_comite_bp.route('/comite/exportar.xlsx')
@login_required
@coordinacion_required
def exportar():
    contenido = acciones.exportar_bandeja(coordinacion.bandeja(_filtros()))
    return send_file(io.BytesIO(contenido), as_attachment=True,
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                     download_name=f'Remisiones_comite_{fecha_hoy_colombia():%Y%m%d}.xlsx')


@coordinacion_comite_bp.route('/comite/citar', methods=['POST'])
@login_required
@coordinacion_required
def citar_conjunta():
    ids = [int(v) for v in request.form.getlist('remision_id') if v.isdigit()]
    remisiones = RemisionComite.query.filter(RemisionComite.id.in_(ids)).all() if ids else []
    try:
        fecha = date.fromisoformat(request.form.get('fecha_citacion') or '')
    except ValueError:
        fecha = None
    try:
        acciones.citar_en_bloque(remisiones, fecha, request.form.get('lugar_hora', ''), current_user.id)
        db.session.commit()
        flash(f'{len(remisiones)} aprendices citados a la sesión del {fecha:%d/%m/%Y}.', 'success')
    except ReglaDebidoProceso as exc:
        db.session.rollback()
        flash(str(exc), 'error')
    return redirect(url_for('coordinacion_comite.bandeja', estado='por_citar'))


@coordinacion_comite_bp.route('/comite/<int:remision_id>')
@login_required
@coordinacion_required
def detalle(remision_id):
    from app.services.comite_acuerdo_002 import resumen_acuerdo_002
    from app.services.riesgo_unificado import evaluar_riesgo_aprendiz

    remision = db.session.get(RemisionComite, remision_id)
    if not remision or remision.estado == 'borrador':
        abort(404)
    fichas_ap = coordinacion.estado_por_ficha(remision.aprendiz)
    ind_actual = next((f for f in fichas_ap if f['es_actual']), {})
    riesgo = evaluar_riesgo_aprendiz(remision.aprendiz, remision.ficha, ind_actual)
    return render_template(
        'comite/coordinacion_detalle.html', remision=remision, ficha=remision.ficha,
        fichas_aprendiz=fichas_ap, riesgo_unificado=riesgo,
        acuerdo_002=resumen_acuerdo_002(remision),
        fundamentos=servicio.fundamentos_remision(remision),
        plazos=plazos_comite(remision.fecha_informe) if remision.fecha_informe else None,
        semaforo=coordinacion.semaforo_plazo(remision), decisiones=DECISIONES_COMITE,
        tipos_cierre=TIPOS_CIERRE, tipos_falta=TIPOS_FALTA,
        cierres_permitidos=servicio.cierres_permitidos(remision.decision), hoy=fecha_hoy_colombia(),
    )


@coordinacion_comite_bp.route('/comite/<int:remision_id>/quorum-acuerdo', methods=['POST'])
@login_required
@coordinacion_required
def registrar_quorum(remision_id):
    from app.services.comite_acuerdo_002 import registrar_quorum_y_descargos

    remision = db.session.get(RemisionComite, remision_id)
    if not remision or remision.estado == 'borrador':
        abort(404)
    registrar_quorum_y_descargos(
        remision,
        quorum=request.form.get('acta_comite_quorum') in ('1', 'on', 'true', 'si'),
        representante=request.form.get('representante_aprendices'),
        vocero=request.form.get('vocero_aprendices'),
        descargos_texto=request.form.get('descargos_texto'),
        origen_normativo=request.form.get('origen_normativo') or 'acuerdo_002_2026',
        actor_id=current_user.id,
    )
    flash('Constancia de quórum, participación estudiantil y descargos guardada.', 'success')
    return redirect(url_for('coordinacion_comite.detalle', remision_id=remision_id))


@coordinacion_comite_bp.route('/comite/<int:remision_id>/recurso', methods=['POST'])
@login_required
@coordinacion_required
def registrar_recurso(remision_id):
    from app.services.comite_acuerdo_002 import registrar_recurso_reposicion

    remision = db.session.get(RemisionComite, remision_id)
    if not remision or remision.estado == 'borrador':
        abort(404)
    raw_fecha = (request.form.get('fecha_recurso_reposicion') or '').strip()
    try:
        fecha_rec = date.fromisoformat(raw_fecha) if raw_fecha else None
    except ValueError:
        fecha_rec = None
    try:
        registrar_recurso_reposicion(
            remision, fecha_rec, request.form.get('recurso_reposicion_texto') or '',
            actor_id=current_user.id,
        )
        flash('Recurso de reposición registrado y fecha de firmeza actualizada.', 'success')
    except ReglaDebidoProceso as exc:
        db.session.rollback()
        flash(str(exc), 'error')
    return redirect(url_for('coordinacion_comite.detalle', remision_id=remision_id))
