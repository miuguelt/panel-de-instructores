"""Área de coordinación: remisiones a comité de todo el centro."""

from datetime import date

from flask import Blueprint, abort, render_template, request
from flask_login import login_required

from app import db
from app.models.comite import ESTADOS_REMISION, TIPOS_CIERRE, TIPOS_FALTA, RemisionComite
from app.models.instructor import Instructor
from app.services import comite_coordinacion as coordinacion
from app.services import remisiones_comite as servicio
from app.services.causales_comite import CATALOGO_CAUSALES
from app.services.debido_proceso import plazos_comite
from app.services.permisos import coordinacion_required
from app.services.seguimiento_casos import DECISIONES_COMITE

coordinacion_comite_bp = Blueprint('coordinacion_comite', __name__, template_folder='../templates')


@coordinacion_comite_bp.route('/comite')
@login_required
@coordinacion_required
def bandeja():
    filtros = {clave: (request.args.get(clave) or '').strip()
               for clave in ('estado', 'ficha', 'programa', 'instructor', 'causal', 'q', 'vencidas')}
    if filtros['instructor'] and not filtros['instructor'].isdigit():
        filtros['instructor'] = ''
    filtros['estado'] = filtros['estado'] or 'activas'
    instructores = (Instructor.query.join(RemisionComite, RemisionComite.creada_por == Instructor.id)
                    .distinct().order_by(Instructor.nombre).all())
    return render_template(
        'comite/coordinacion_bandeja.html', filas=coordinacion.bandeja(filtros), filtros=filtros,
        indicadores=coordinacion.indicadores(), instructores=instructores,
        causales={c: v['titulo'] for c, v in CATALOGO_CAUSALES.items()}, estados=ESTADOS_REMISION,
    )


@coordinacion_comite_bp.route('/comite/<int:remision_id>')
@login_required
@coordinacion_required
def detalle(remision_id):
    remision = db.session.get(RemisionComite, remision_id)
    if not remision or remision.estado == 'borrador':
        abort(404)
    return render_template(
        'comite/coordinacion_detalle.html', remision=remision, ficha=remision.ficha,
        fichas_aprendiz=coordinacion.estado_por_ficha(remision.aprendiz),
        fundamentos=servicio.fundamentos_remision(remision),
        plazos=plazos_comite(remision.fecha_informe) if remision.fecha_informe else None,
        semaforo=coordinacion.semaforo_plazo(remision), decisiones=DECISIONES_COMITE,
        tipos_cierre=TIPOS_CIERRE, tipos_falta=TIPOS_FALTA,
        cierres_permitidos=servicio.cierres_permitidos(remision.decision), hoy=date.today(),
    )
