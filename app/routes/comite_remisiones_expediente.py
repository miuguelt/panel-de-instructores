"""Expediente de la remisión: causales por escenarios, borrador y soportes del instructor.

Las rutas se registran en ``comite_remision_bp``; ``comite_remisiones`` importa
este módulo al final para que el blueprint las incluya. ``abrir_expediente_comite``
lleva al expediente desde otros flujos del seguimiento.
"""

from app.helpers import fecha_hoy_colombia
from datetime import timedelta

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.models.comite import (
    CALIFICACIONES, ESTADO_BORRADOR, ESTADOS_REMISION, TIPOS_CIERRE, TIPOS_FALTA, RemisionEvidencia,
)
from app.routes.comite_remisiones import (
    _causales_detectadas, _ejecutar, _relato_sugerido, _remision, _volver, comite_remision_bp, servicio,
)
from app.services.causales_comite import calificacion_sugerida, resumen_riesgo, tipo_falta_combinado
from app.services.debido_proceso import ReglaDebidoProceso, plazos_comite
from app.services.seguimiento_casos import DECISIONES_COMITE


def abrir_expediente_comite(ficha, aprendiz, prefijo):
    """Redirige al expediente de comité del aprendiz (borrador nuevo o el que ya está en curso)."""
    from app.services.remisiones_comite_apertura import abrir_borrador_para

    try:
        remision, creada = abrir_borrador_para(ficha, aprendiz, current_user.id)
        db.session.commit()
    except ReglaDebidoProceso as error:
        db.session.rollback()
        flash(str(error), 'error')
        return redirect(url_for('seguimiento.casos_seguimiento', ficha_id=ficha.id))
    if creada:
        flash(f'{prefijo}. Se abrió el borrador del informe con las causales detectadas: revíselo y radíquelo.',
              'success')
    else:
        flash(f'{prefijo}. El aprendiz ya tenía una remisión en curso; se abre su expediente.', 'info')
    return redirect(url_for('comite_remision.remision', remision_id=remision.id))


# ---------------------------------------------------------------- expediente

@comite_remision_bp.route('/comite/remisiones/<int:remision_id>')
@login_required
def remision(remision_id):
    from app.services.causales_comite_datos import configuradas, llamados_por_aprendiz, planes_por_aprendiz
    from app.services.causales_escenarios import catalogo_completo
    from app.services.causales_sugerencias import aplica_en_fase, cronologia_caso
    from app.services.remisiones_comite_formulario import estado_guardado

    remision = _remision(remision_id)
    ficha = remision.ficha
    sugeridas, hechos = ([], {})
    if remision.estado == ESTADO_BORRADOR:
        sugeridas, hechos = _causales_detectadas(remision, ficha)
    claves_sugeridas = {c['clave'] for c in sugeridas}
    otras = [c for c in catalogo_completo()
             if c['clave'] not in claves_sugeridas and aplica_en_fase(c['clave'], hechos.get('fase'))]
    guardadas = list(remision.causales)
    llamados = llamados_por_aprendiz(ficha.id, [remision.aprendiz_id]).get(remision.aprendiz_id, [])
    planes = planes_por_aprendiz(ficha.id, [remision.aprendiz_id]).get(remision.aprendiz_id, [])
    return render_template(
        'comite/remision.html', remision=remision, ficha=ficha, sugeridas=sugeridas, otras=otras,
        escenarios_por_clave={c['clave']: c['escenarios'] for c in catalogo_completo()},
        riesgo=resumen_riesgo(configuradas(sugeridas)), seleccion={c.clave for c in guardadas},
        otras_abiertas=bool({c.clave for c in guardadas} - claves_sugeridas),
        guardado=estado_guardado(guardadas), tipos_falta=TIPOS_FALTA,
        calificaciones=CALIFICACIONES, decisiones=DECISIONES_COMITE, tipos_cierre=TIPOS_CIERRE,
        cierres_permitidos=servicio.cierres_permitidos(remision.decision),
        relato_sugerido=_relato_sugerido(remision.aprendiz, ficha, configuradas(sugeridas), hechos)
        if sugeridas else '',
        cronologia=cronologia_caso(hechos, maximo=30) if hechos else [],
        problemas=servicio.validar_para_radicar(remision) if remision.estado == ESTADO_BORRADOR else [],
        plazos=plazos_comite(remision.fecha_informe) if remision.fecha_informe else None,
        fundamentos=servicio.fundamentos_remision(remision), llamados=llamados, planes=planes,
        estados=ESTADOS_REMISION, vista_coordinacion=request.args.get('volver') == 'coordinacion',
        hoy=fecha_hoy_colombia(), plan_fecha_sugerida=(fecha_hoy_colombia() + timedelta(days=15)).isoformat(),
    )


def _causales_del_formulario(remision, sugeridas, hechos):
    from app.services.remisiones_comite_formulario import ErrorCausal, causales_seleccionadas

    if request.form.get('formulario') != 'escenarios':
        seleccion = set(request.form.getlist('causal_auto'))
        precisiones = {c['clave']: request.form.get(f"precision_{c['clave']}", '') for c in sugeridas}
        manuales = list(zip(request.form.getlist('manual_clave'), request.form.getlist('manual_descripcion')))
        return servicio.causales_desde_formulario(sugeridas, seleccion, manuales, precisiones)
    try:
        return causales_seleccionadas(
            sugeridas, request.form.getlist('causal'), request.form.get, request.form.getlist,
            hechos.get('llamados', ()), hechos.get('planes', ()))
    except ErrorCausal as exc:
        raise ReglaDebidoProceso(str(exc)) from exc


@comite_remision_bp.route('/comite/remisiones/<int:remision_id>/guardar', methods=['POST'])
@login_required
def guardar(remision_id):
    remision = _remision(remision_id)

    def accion():
        sugeridas, hechos = _causales_detectadas(remision, remision.ficha)
        try:
            causales = _causales_del_formulario(remision, sugeridas, hechos)
        except ValueError as exc:
            raise ReglaDebidoProceso(str(exc)) from exc
        servicio.actualizar_borrador(
            remision, current_user.id, causales=causales,
            relato=request.form.get('relato_hechos', ''), soportes=request.form.get('soportes_texto', ''),
            lugar=request.form.get('lugar', ''),
            tipo_falta=request.form.get('tipo_falta') or tipo_falta_combinado(causales),
            calificacion=request.form.get('calificacion') or calificacion_sugerida(causales),
        )
    return _ejecutar(remision, accion, 'Borrador guardado.')


@comite_remision_bp.route('/comite/remisiones/<int:remision_id>/evidencias', methods=['POST'])
@login_required
def subir_evidencia(remision_id):
    remision = _remision(remision_id)
    archivo = request.files.get('imagen')
    if not archivo or not archivo.filename:
        flash('Seleccione o pegue un pantallazo antes de agregarlo.', 'warning')
        return _volver(remision)
    return _ejecutar(remision, lambda: servicio.agregar_imagen(
        remision, archivo, request.form.get('descripcion'), current_user.id), 'Pantallazo agregado al expediente.')


@comite_remision_bp.route('/comite/remisiones/<int:remision_id>/enlaces', methods=['POST'])
@login_required
def agregar_enlace(remision_id):
    remision = _remision(remision_id)
    return _ejecutar(remision, lambda: servicio.agregar_enlace(
        remision, request.form.get('url'), request.form.get('descripcion'), current_user.id),
        'Enlace agregado como soporte.')


@comite_remision_bp.route('/comite/remisiones/<int:remision_id>/evidencias/<int:evidencia_id>/eliminar',
                          methods=['POST'])
@login_required
def eliminar_evidencia(remision_id, evidencia_id):
    remision = _remision(remision_id)
    return _ejecutar(remision, lambda: servicio.eliminar_evidencia(remision, evidencia_id, current_user.id),
                     'Soporte retirado.')


@comite_remision_bp.route('/comite/remisiones/<int:remision_id>/evidencias/<int:evidencia_id>')
@login_required
def ver_evidencia(remision_id, evidencia_id):
    from app.services.archivos import ArchivoService
    from app.services.archivos_envio import resolver_archivo_subido

    remision = _remision(remision_id)
    evidencia = db.session.get(RemisionEvidencia, evidencia_id)
    if not evidencia or evidencia.remision_id != remision.id or not evidencia.ruta:
        abort(404)
    try:
        raiz, relativa, _ = resolver_archivo_subido(evidencia.ruta)
    except FileNotFoundError:
        abort(404)
    return ArchivoService.enviar(raiz=raiz, relativa=relativa, nombre_descarga=evidencia.nombre_original or '',
                                 inline=True)
