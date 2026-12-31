"""Rutas de Fase 3: bitácoras GFPI-F-147, bienestar/voceros, encuesta anónima, ENI y EPC."""

from __future__ import annotations

from datetime import date

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required

from app import db
from app.helpers import fecha_hoy_colombia
from app.models import Aprendiz, EtapaProductiva, Ficha, Instructor
from app.models.fase3_institucional import (
    BienestarRegistro,
    ESTADOS_BITACORA,
    ESTADOS_ENI,
    ESTADOS_EPC,
    EpcRegistro,
    PlanEni,
    ROLES_VOCERO,
    VoceroFicha,
)
from app.services.fase3_bienestar import (
    descifrar_texto_bienestar,
    registrar_caso_bienestar,
    registrar_vocero_ficha,
)
from app.services.fase3_institucional import (
    registrar_epc,
    registrar_plan_eni,
    registrar_respuesta_encuesta_docente,
    resumen_encuesta_docente,
)
from app.services.fase3_productiva import (
    registrar_bitacora_gfpi_f147,
    resumen_etapa_productiva_ficha,
    resumen_sla_revision_tareas,
)
from app.services.permisos import aprendiz_de_sesion, coordinacion_required

fase3_bp = Blueprint('fase3', __name__, template_folder='../templates')


@fase3_bp.route('/coordinacion/bienestar-y-voceros', methods=['GET', 'POST'])
@login_required
@coordinacion_required
def bienestar_y_voceros():
    """Bóveda cifrada de Bienestar al Aprendiz y directorio de voceros por ficha."""
    if request.method == 'POST':
        accion = (request.form.get('accion') or '').strip()
        try:
            ficha_id = int(request.form.get('ficha_id') or 0)
            if accion == 'bienestar':
                aprendiz_raw = (request.form.get('aprendiz_id') or '').strip()
                registrar_caso_bienestar(
                    ficha_id=ficha_id,
                    aprendiz_id=int(aprendiz_raw) if aprendiz_raw.isdigit() else None,
                    categoria=request.form.get('categoria') or '',
                    resumen_plano=request.form.get('resumen') or '',
                    creado_por=current_user.id,
                )
                flash('Registro guardado en bóveda cifrada.', 'success')
            elif accion == 'vocero':
                fecha_raw = (request.form.get('fecha_eleccion') or '').strip()
                fecha_el = date.fromisoformat(fecha_raw) if fecha_raw else None
                registrar_vocero_ficha(
                    ficha_id=ficha_id,
                    aprendiz_id=int(request.form.get('aprendiz_id') or 0),
                    rol=request.form.get('rol') or '',
                    fecha_eleccion=fecha_el,
                )
                flash('Vocero actualizado.', 'success')
        except (TypeError, ValueError) as exc:
            flash(str(exc), 'danger')
        return redirect(url_for('fase3.bienestar_y_voceros'))

    fichas = Ficha.query.order_by(Ficha.codigo.asc()).all()
    registros_raw = BienestarRegistro.query.order_by(BienestarRegistro.creado_en.desc()).limit(50).all()
    registros = [
        {'item': r, 'resumen': descifrar_texto_bienestar(r.resumen_cifrado)}
        for r in registros_raw
    ]
    voceros = VoceroFicha.query.filter_by(activo=True).order_by(VoceroFicha.ficha_id.asc()).all()
    aprendices = Aprendiz.query.order_by(Aprendiz.nombre.asc()).limit(200).all()
    return render_template(
        'coordinacion/bienestar_voceros.html',
        fichas=fichas,
        aprendices=aprendices,
        registros=registros,
        voceros=voceros,
        roles_vocero=ROLES_VOCERO,
    )


@fase3_bp.route('/coordinacion/plan-eni', methods=['GET', 'POST'])
@login_required
@coordinacion_required
def plan_eni():
    """Seguimiento del Plan ENI (Res. 309 de 2026, GOR-F-012)."""
    if request.method == 'POST':
        try:
            registrar_plan_eni(
                instructor_id=int(request.form.get('instructor_id') or 0),
                vigencia=int(request.form.get('vigencia') or fecha_hoy_colombia().year),
                curso_titulo=request.form.get('curso_titulo') or '',
                horas_meta=int(request.form.get('horas_meta') or 40),
                horas_cumplidas=int(request.form.get('horas_cumplidas') or 0),
                estado=request.form.get('estado') or 'planeado',
                evidencia_url=request.form.get('evidencia_url'),
            )
            flash('Meta ENI registrada.', 'success')
        except (TypeError, ValueError) as exc:
            flash(str(exc), 'danger')
        return redirect(url_for('fase3.plan_eni'))

    planes = PlanEni.query.order_by(PlanEni.vigencia.desc(), PlanEni.id.desc()).all()
    instructores = Instructor.query.order_by(Instructor.nombre.asc()).all()
    return render_template(
        'coordinacion/plan_eni.html',
        planes=planes,
        instructores=instructores,
        estados_eni=ESTADOS_ENI,
        anio_actual=fecha_hoy_colombia().year,
    )


@fase3_bp.route('/coordinacion/epc', methods=['GET', 'POST'])
@login_required
@coordinacion_required
def epc():
    """Control de elementos de protección y calidad (Res. 184 de 2013)."""
    if request.method == 'POST':
        try:
            fecha_raw = (request.form.get('fecha_verificacion') or '').strip()
            registrar_epc(
                ficha_id=int(request.form.get('ficha_id') or 0),
                elemento=request.form.get('elemento') or '',
                cantidad=int(request.form.get('cantidad') or 1),
                estado=request.form.get('estado') or 'operativo',
                responsable=request.form.get('responsable'),
                fecha_verificacion=date.fromisoformat(fecha_raw) if fecha_raw else None,
                observacion=request.form.get('observacion'),
            )
            flash('Registro EPC guardado.', 'success')
        except (TypeError, ValueError) as exc:
            flash(str(exc), 'danger')
        return redirect(url_for('fase3.epc'))

    registros = EpcRegistro.query.order_by(EpcRegistro.creado_en.desc()).all()
    fichas = Ficha.query.order_by(Ficha.codigo.asc()).all()
    return render_template(
        'coordinacion/epc.html',
        registros=registros,
        fichas=fichas,
        estados_epc=ESTADOS_EPC,
    )


@fase3_bp.route('/coordinacion/encuesta-docente')
@login_required
@coordinacion_required
def encuesta_docente_resultados():
    """Resultados agregados y anónimos de la encuesta de satisfacción docente."""
    periodo = (request.args.get('periodo') or '').strip() or None
    filas = resumen_encuesta_docente(periodo=periodo)
    instructores = {i.id: i.nombre for i in Instructor.query.all()}
    return render_template(
        'coordinacion/encuesta_docente.html',
        filas=filas,
        instructores=instructores,
        periodo=periodo or '',
    )


@fase3_bp.route('/aprendiz/encuesta-docente', methods=['GET', 'POST'])
def encuesta_docente_aprendiz():
    """Formulario anónimo para que el aprendiz evalúe el acompañamiento docente."""
    ficha_id = session.get('aprendiz_ficha_id')
    aprendiz = aprendiz_de_sesion(ficha_id) if ficha_id else None
    if not aprendiz:
        flash('Inicia sesión como aprendiz para responder la encuesta.', 'warning')
        return redirect(url_for('aprendiz.vista_aprendiz', ficha_id=ficha_id) if ficha_id else '/')

    instructores = Instructor.query.order_by(Instructor.nombre.asc()).all()
    periodo_defecto = f'{fecha_hoy_colombia().year}-1'
    if request.method == 'POST':
        try:
            _, es_nueva = registrar_respuesta_encuesta_docente(
                ficha_id=aprendiz.ficha_id,
                instructor_id=int(request.form.get('instructor_id') or 0),
                periodo=request.form.get('periodo') or periodo_defecto,
                documento_aprendiz=str(aprendiz.documento),
                claridad=int(request.form.get('claridad') or 0),
                puntualidad=int(request.form.get('puntualidad') or 0),
                acompanamiento=int(request.form.get('acompanamiento') or 0),
                comentario=request.form.get('comentario'),
            )
            if es_nueva:
                flash('Gracias. Tu respuesta anónima fue registrada.', 'success')
            else:
                flash('Ya enviaste tu respuesta anónima para este instructor y periodo.', 'info')
        except (TypeError, ValueError) as exc:
            flash(str(exc), 'danger')
        return redirect(url_for('fase3.encuesta_docente_aprendiz'))

    return render_template(
        'aprendiz/encuesta_docente.html',
        instructores=instructores,
        periodo_defecto=periodo_defecto,
        ficha_id=aprendiz.ficha_id,
    )


@fase3_bp.route('/instructor/etapa-productiva/<int:ficha_id>/bitacoras', methods=['GET', 'POST'])
@login_required
def bitacoras_productiva(ficha_id: int):
    """Seguimiento de bitácoras GFPI-F-147 (1–12) y alertas de 18/24 meses."""
    ficha = db.get_or_404(Ficha, ficha_id)
    if request.method == 'POST':
        try:
            etapa_id = int(request.form.get('etapa_id') or 0)
            etapa = EtapaProductiva.query.filter_by(id=etapa_id, ficha_id=ficha.id).first()
            if not etapa:
                raise ValueError('Etapa productiva no encontrada en esta ficha.')
            fecha_raw = (request.form.get('fecha_entrega') or '').strip()
            registrar_bitacora_gfpi_f147(
                etapa_id=etapa.id,
                numero=int(request.form.get('numero') or 0),
                estado=request.form.get('estado') or 'entregada',
                fecha_entrega=date.fromisoformat(fecha_raw) if fecha_raw else None,
                observacion=request.form.get('observacion'),
                soporte_url=request.form.get('soporte_url'),
            )
            flash('Bitácora GFPI-F-147 actualizada.', 'success')
        except (TypeError, ValueError) as exc:
            flash(str(exc), 'danger')
        return redirect(url_for('fase3.bitacoras_productiva', ficha_id=ficha.id))

    resumen = resumen_etapa_productiva_ficha(ficha.id)
    sla = resumen_sla_revision_tareas(ficha.id)
    return render_template(
        'instructor/bitacoras_productiva.html',
        ficha=ficha,
        resumen=resumen,
        sla=sla,
        estados_bitacora=ESTADOS_BITACORA,
    )
