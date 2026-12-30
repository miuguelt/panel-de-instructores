"""Sign-up and sign-in with Google (OAuth 2.0 + PKCE), DevBrain standard.

Resolution order in the callback: google_sub -> verified e-mail (links a local
account) -> new account with the base role. Flask-Login issues the session.
"""

from __future__ import annotations

import secrets
import time

from flask import abort, current_app, redirect, request, session, url_for
from flask_login import current_user, login_user
from sqlalchemy.exc import IntegrityError

from app import db, limiter
from app.domain.catalogo_formacion import correos_lista, dominio_permitido
from app.helpers import utc_now
from app.models.instructor import Instructor
from app.services.auth_recuperacion import destino_interno
from app.services.google_oauth import (
    AdaptadorGoogleOAuth,
    ErrorAutenticacion,
    IdentidadGoogle,
    ProveedorOAuthGoogle,
    generar_pkce,
)

CLAVE_SESION = 'google_oauth'
TTL_ESTADO_SEG = 600

MENSAJES_ERROR = {
    'google_cancelado': 'Cancelaste el ingreso con Google. Puedes intentarlo de nuevo cuando quieras.',
    'google_error': 'No fue posible completar el ingreso con Google. Intenta de nuevo en unos minutos.',
    'cuenta_conflicto': 'Ese correo ya está vinculado a otra cuenta de Google. Contacta al administrador.',
    'dominio_no_permitido': 'Tu cuenta de Google no pertenece a un dominio autorizado para este panel.',
    'cuenta_inactiva': 'Tu cuenta está desactivada. Contacta al administrador.',
    'google_no_configurado': 'El ingreso con Google no está habilitado en este servidor.',
}


class ConflictoCuenta(Exception):
    """The verified e-mail already belongs to a different Google identity."""


def google_habilitado() -> bool:
    cfg = current_app.config
    return bool(cfg.get('GOOGLE_CLIENT_ID') and cfg.get('GOOGLE_CLIENT_SECRET'))


def proveedor_google() -> ProveedorOAuthGoogle:
    """Tests register a typed fake in app.extensions['google_oauth']."""
    proveedor = current_app.extensions.get('google_oauth')
    if proveedor is not None:
        return proveedor
    return AdaptadorGoogleOAuth(client_id=current_app.config.get('GOOGLE_CLIENT_ID', ''),
                                client_secret=current_app.config.get('GOOGLE_CLIENT_SECRET', ''))


def url_callback() -> str:
    cfg = current_app.config
    if cfg.get('GOOGLE_REDIRECT_URI'):
        return cfg['GOOGLE_REDIRECT_URI']
    if cfg.get('PUBLIC_BASE_URL'):
        return f"{cfg['PUBLIC_BASE_URL']}{url_for('auth.google_callback')}"
    return url_for('auth.google_callback', _external=True)


def _volver_con_error(codigo: str):
    session.pop(CLAVE_SESION, None)
    return redirect(url_for('auth.login', auth_error=codigo))


def es_correo_admin(correo: str) -> bool:
    return correo.lower() in correos_lista(current_app.config.get('ADMIN_EMAIL'))


def resolver_instructor(identidad: IdentidadGoogle) -> tuple[Instructor, str]:
    """Return (instructor, action) where action is 'ingreso', 'vinculacion' or 'registro'."""
    instructor = Instructor.query.filter_by(google_sub=identidad.sub).first()
    accion = 'ingreso'
    if instructor is None:
        instructor = Instructor.query.filter(db.func.lower(Instructor.correo) == identidad.correo).first()
        if instructor is not None:
            if instructor.google_sub and instructor.google_sub != identidad.sub:
                raise ConflictoCuenta(identidad.correo)
            instructor.google_sub = identidad.sub
            instructor.origen = 'google'
            accion = 'vinculacion'
        else:
            instructor = Instructor(nombre=identidad.nombre, correo=identidad.correo, rol='colaborador',
                                    google_sub=identidad.sub, origen='google', perfil_completo=False)
            # Unusable random password: the account signs in with Google or a recovery link.
            instructor.set_password(secrets.token_urlsafe(32))
            db.session.add(instructor)
            accion = 'registro'
    if es_correo_admin(instructor.correo) and instructor.rol != 'admin':
        instructor.rol = 'admin'
    return instructor, accion


def registrar_rutas_google(bp):
    @bp.context_processor
    def contexto_google():
        codigo = request.args.get('auth_error') or ''
        return {'google_habilitado': google_habilitado(), 'error_google': MENSAJES_ERROR.get(codigo, '')}

    @bp.route('/auth/google/iniciar')
    @limiter.limit('20 per minute')
    def google_iniciar():
        if not google_habilitado():
            return _volver_con_error('google_no_configurado')
        if current_user.is_authenticated:
            from app.services.permisos import destino_inicio_usuario

            return redirect(destino_inicio_usuario(current_user))
        estado = secrets.token_urlsafe(32)
        verificador, desafio = generar_pkce()
        session[CLAVE_SESION] = {
            'estado': estado,
            'verificador': verificador,
            'expira': int(time.time()) + TTL_ESTADO_SEG,
            'siguiente': destino_interno(request.args.get('next')) or '',
        }
        try:
            url = proveedor_google().construir_url_autorizacion(
                state=estado, code_challenge=desafio, redirect_uri=url_callback())
        except ErrorAutenticacion:
            return _volver_con_error('google_error')
        return redirect(url)

    @bp.route('/auth/google/callback')
    @limiter.limit('20 per minute')
    def google_callback():
        if request.args.get('error'):
            codigo = 'google_cancelado' if request.args.get('error') == 'access_denied' else 'google_error'
            return _volver_con_error(codigo)
        guardado = session.pop(CLAVE_SESION, None) or {}
        estado = request.args.get('state') or ''
        if (not guardado or int(guardado.get('expira') or 0) < int(time.time())
                or not secrets.compare_digest(estado, str(guardado.get('estado') or ''))):
            abort(400, description='Estado OAuth inválido o vencido.')
        codigo = request.args.get('code') or ''
        if not codigo:
            abort(400, description='Falta el código de autorización de Google.')
        try:
            identidad = proveedor_google().intercambiar_codigo(
                code=codigo, code_verifier=guardado['verificador'], redirect_uri=url_callback())
        except ErrorAutenticacion:
            current_app.logger.warning('Ingreso con Google rechazado durante el intercambio del código.')
            return _volver_con_error('google_error')
        if not dominio_permitido(identidad.correo,
                                 correos_lista(current_app.config.get('GOOGLE_DOMINIOS_PERMITIDOS'))):
            return _volver_con_error('dominio_no_permitido')
        try:
            instructor, accion = resolver_instructor(identidad)
            if instructor.activo is False:
                db.session.rollback()
                return _volver_con_error('cuenta_inactiva')
            instructor.ultima_conexion = utc_now()
            db.session.commit()
        except ConflictoCuenta:
            db.session.rollback()
            return _volver_con_error('cuenta_conflicto')
        except IntegrityError:
            db.session.rollback()
            return _volver_con_error('cuenta_conflicto')
        current_app.logger.info('Google %s: instructor %s', accion, instructor.id)
        login_user(instructor, remember=True)
        session.permanent = True
        from app.services.permisos import destino_inicio_usuario

        return redirect(guardado.get('siguiente') or destino_inicio_usuario(instructor))
