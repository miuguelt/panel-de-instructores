"""Remisión de aprendices a comité: botón por aprendiz, asistente, formato y salida del comité.

Instructores de la ficha y coordinación (todo el centro) operan las mismas
acciones; cada una queda en la bitácora de la remisión con su autor.
"""

import io
from datetime import date, datetime, timedelta

from flask import Blueprint, abort, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from app import db
from app.models.aprendiz import Aprendiz
from app.models.comite import (
    CALIFICACIONES, ESTADO_BORRADOR, ESTADOS_ACTIVOS, ESTADOS_REMISION, TIPOS_CIERRE, TIPOS_FALTA,
    LoteRemision, RemisionComite, RemisionEvidencia,
)
from app.models.ficha import Ficha
from app.services import remisiones_comite as servicio
from app.services.causales_comite import (
    calificacion_sugerida, resumen_riesgo, tipo_falta_combinado,
)
from app.services.debido_proceso import ReglaDebidoProceso, plazos_comite
from app.services.permisos import puede_gestionar_ficha
from app.services.seguimiento_casos import DECISIONES_COMITE

comite_remision_bp = Blueprint('comite_remision', __name__, template_folder='../templates')

MIME_DOCX = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'


# ---------------------------------------------------------------- utilidades

def _ficha_gestionable(ficha_id):
    ficha = db.session.get(Ficha, ficha_id)
    if not ficha or not (puede_gestionar_ficha(ficha) or current_user.es_coordinacion):
        abort(404)
    return ficha


def _remision(remision_id):
    remision = db.session.get(RemisionComite, remision_id)
    if not remision or not servicio.puede_ver_remision(current_user, remision):
        abort(404)
    return remision


def _fecha(nombre):
    valor = (request.form.get(nombre) or '').strip()
    if not valor:
        return None
    try:
        return datetime.strptime(valor, '%Y-%m-%d').date()
    except ValueError:
        raise ReglaDebidoProceso('La fecha indicada no es válida.')


def _volver(remision):
    destino = request.form.get('volver') or request.args.get('volver')
    if destino == 'coordinacion' and current_user.es_coordinacion:
        return redirect(url_for('coordinacion_comite.detalle', remision_id=remision.id))
    return redirect(url_for('comite_remision.remision', remision_id=remision.id))


def _ejecutar(remision, accion, mensaje_ok):
    try:
        accion()
        db.session.commit()
        flash(mensaje_ok, 'success')
    except ReglaDebidoProceso as exc:
        db.session.rollback()
        flash(str(exc), 'error')
    return _volver(remision)


def _causales_detectadas(remision_o_aprendiz, ficha):
    from app.services.causales_comite_datos import causales_de_ficha
    aprendiz = getattr(remision_o_aprendiz, 'aprendiz', remision_o_aprendiz)
    causales, hechos = causales_de_ficha(ficha, [aprendiz])
    return causales.get(aprendiz.id, []), hechos.get(aprendiz.id, {})


def _relato_sugerido(aprendiz, ficha, causales, hechos):
    from app.services.redaccion_queja import relato_sugerido
    return relato_sugerido(aprendiz.nombre_completo, causales, ficha.nombre_programa, ficha.codigo,
                           hechos.get('fase'))


# ---------------------------------------------------------------- pestaña comité

@comite_remision_bp.route('/fichas/<int:ficha_id>/comite')
@login_required
def ficha_comite(ficha_id):
    ficha = _ficha_gestionable(ficha_id)
    remisiones = servicio.remisiones_de_ficha(ficha.id)
    vista = request.args.get('vista', 'activas')
    grupos = {
        'borradores': [r for r in remisiones if r.estado == ESTADO_BORRADOR],
        'activas': [r for r in remisiones if r.estado in ESTADOS_ACTIVOS],
        'cerradas': [r for r in remisiones if r.estado not in ESTADOS_ACTIVOS + (ESTADO_BORRADOR,)],
    }
    if vista not in grupos:
        vista = 'activas'
    plazos = {r.id: plazos_comite(r.fecha_informe) for r in remisiones if r.fecha_informe}
    lotes = (LoteRemision.query.filter_by(ficha_id=ficha.id)
             .order_by(LoteRemision.creado_en.desc()).limit(10).all())
    return render_template(
        'comite/ficha_comite.html', ficha=ficha, grupos=grupos, vista=vista, plazos=plazos,
        lotes=lotes, decisiones=DECISIONES_COMITE, hoy=date.today(),
    )


@comite_remision_bp.route('/fichas/<int:ficha_id>/comite/remitir', methods=['POST'])
@login_required
def remitir(ficha_id):
    """Crea el borrador (uno o varios aprendices) con las causales detectadas ya marcadas."""
    from app.services.causales_comite_datos import causales_de_ficha, configuradas
    from app.services.redaccion_queja import relato_comun_sugerido

    ficha = _ficha_gestionable(ficha_id)
    ids = [int(valor) for valor in request.form.getlist('aprendiz_id') if valor.isdigit()]
    aprendices = Aprendiz.query.filter(Aprendiz.ficha_id == ficha.id, Aprendiz.id.in_(ids)).all() if ids else []
    if not aprendices:
        flash('Seleccione al menos un aprendiz para enviar a comité.', 'warning')
        return redirect(url_for('instructor.alertas', ficha_id=ficha.id))

    existentes = {a.id: servicio.remision_activa_de(a.id) for a in aprendices}
    nuevos = [a for a in aprendices if not existentes[a.id]]
    if len(aprendices) == 1 and existentes[aprendices[0].id]:
        flash('El aprendiz ya tiene una remisión en curso; se abre su expediente.', 'info')
        return redirect(url_for('comite_remision.remision', remision_id=existentes[aprendices[0].id].id))
    if not nuevos:
        flash('Todos los aprendices seleccionados ya tienen una remisión en curso.', 'info')
        return redirect(url_for('comite_remision.ficha_comite', ficha_id=ficha.id))

    causales, hechos = causales_de_ficha(ficha, nuevos)
    lote = None
    if len(nuevos) > 1:
        lote = servicio.crear_lote(ficha, current_user.id, relato_comun_sugerido(
            ficha.nombre_programa, [f'ficha {ficha.codigo}'], len(nuevos),
            [configuradas(causales.get(a.id, [])) for a in nuevos]))
    creadas = []
    try:
        for aprendiz in nuevos:
            propias = configuradas(causales.get(aprendiz.id, []))
            creadas.append(servicio.crear_borrador(
                ficha, aprendiz, current_user.id, propias, lote=lote,
                relato=_relato_sugerido(aprendiz, ficha, propias, hechos.get(aprendiz.id, {})),
            ))
        db.session.commit()
    except ReglaDebidoProceso as exc:
        db.session.rollback()
        flash(str(exc), 'error')
        return redirect(url_for('instructor.alertas', ficha_id=ficha.id))
    omitidos = len(aprendices) - len(nuevos)
    if omitidos:
        flash(f'{omitidos} aprendiz(ces) ya tenían remisión en curso y no se duplicaron.', 'info')
    if lote:
        flash(f'Se prepararon {len(creadas)} borradores para el informe masivo.', 'success')
        return redirect(url_for('comite_remision.lote', lote_id=lote.id))
    flash('Borrador creado con las causales detectadas. Revise, complete y radique.', 'success')
    return redirect(url_for('comite_remision.remision', remision_id=creadas[0].id))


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
        hoy=date.today(), plan_fecha_sugerida=(date.today() + timedelta(days=15)).isoformat(),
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


def _guardar_documento(remisiones):
    from app.services.archivos import ArchivoService, TiposCarpeta
    from app.services.formato_queja_datos import generar_formato, nombre_descarga

    contenido, sha = generar_formato(remisiones, current_user.nombre)
    guardado = ArchivoService.guardar_bytes(
        contenido=contenido, nombre_archivo_original=nombre_descarga(remisiones),
        carpeta=TiposCarpeta.COMITE, subcarpeta=f'ficha_{remisiones[0].ficha_id}/radicados',
    )
    return guardado.url, sha


@comite_remision_bp.route('/comite/remisiones/<int:remision_id>/radicar', methods=['POST'])
@login_required
def radicar(remision_id):
    remision = _remision(remision_id)

    def accion():
        problemas = servicio.validar_para_radicar(remision)
        if problemas:
            raise ReglaDebidoProceso(' '.join(problemas))
        servicio.radicar(remision, current_user.id)
        remision.documento_ruta, remision.documento_sha256 = _guardar_documento([remision])
    return _ejecutar(remision, accion, 'Informe radicado. Coordinación académica fue notificada para citar al comité.')


@comite_remision_bp.route('/comite/remisiones/<int:remision_id>/citar', methods=['POST'])
@login_required
def citar(remision_id):
    remision = _remision(remision_id)
    return _ejecutar(remision, lambda: servicio.registrar_citacion(
        remision, _fecha('fecha_citacion'), request.form.get('lugar_hora'), current_user.id),
        'Citación al comité registrada.')


@comite_remision_bp.route('/comite/remisiones/<int:remision_id>/decidir', methods=['POST'])
@login_required
def decidir(remision_id):
    remision = _remision(remision_id)
    return _ejecutar(remision, lambda: servicio.registrar_decision(
        remision, request.form.get('decision'), request.form.get('acta'), request.form.get('detalle'),
        request.form.get('condiciones'), _fecha('fecha_limite'), current_user.id,
        fecha_decision=_fecha('fecha_decision')), 'Decisión del comité registrada.')


@comite_remision_bp.route('/comite/remisiones/<int:remision_id>/cerrar', methods=['POST'])
@login_required
def cerrar(remision_id):
    remision = _remision(remision_id)
    return _ejecutar(remision, lambda: servicio.sacar_del_comite(
        remision, request.form.get('tipo_cierre'), request.form.get('motivo'), current_user.id),
        'El aprendiz salió del comité. El caso quedó documentado.')


@comite_remision_bp.route('/comite/remisiones/<int:remision_id>/anular', methods=['POST'])
@login_required
def anular(remision_id):
    remision = _remision(remision_id)
    return _ejecutar(remision, lambda: servicio.anular(remision, request.form.get('motivo'), current_user.id),
                     'Remisión anulada.')


@comite_remision_bp.route('/comite/remisiones/<int:remision_id>/formato.docx')
@login_required
def descargar(remision_id):
    from app.services.archivos import ArchivoService
    from app.services.archivos_envio import resolver_archivo_subido
    from app.services.formato_queja_datos import generar_formato, nombre_descarga

    remision = _remision(remision_id)
    if remision.estado != ESTADO_BORRADOR and remision.documento_ruta:
        try:
            raiz, relativa, _ = resolver_archivo_subido(remision.documento_ruta)
            return ArchivoService.enviar(raiz=raiz, relativa=relativa, nombre_descarga=nombre_descarga([remision]))
        except FileNotFoundError:
            pass
    autor = remision.autor.nombre if remision.autor else current_user.nombre
    contenido, _sha = generar_formato([remision], autor)
    return send_file(io.BytesIO(contenido), as_attachment=True, mimetype=MIME_DOCX,
                     download_name=nombre_descarga([remision], borrador=remision.estado == ESTADO_BORRADOR))


# ---------------------------------------------------------------- utilidades de plantilla

@comite_remision_bp.app_template_global('fundamento_normativo')
def _fundamento_normativo(clave):
    from app.services.normativa_sena import obtener_fundamento
    return obtener_fundamento(clave)


# Lot routes live in their own module and attach to this blueprint on import.
from app.routes import comite_remisiones_lotes  # noqa: E402,F401
