"""Rutas de recuperación y restablecimiento de contraseña."""

from __future__ import annotations

import hashlib
import secrets

from flask import current_app, flash, redirect, render_template, request, url_for
from flask_login import logout_user
from sqlalchemy import func

from app import db, limiter
from app.helpers import utc_now
from app.models.instructor import Instructor
from app.services.auth_recuperacion import (
    RESET_EXPIRACION,
    TOKEN_URLSAFE,
    clave_limite_por_correo,
    url_publica_configurada,
)


def registrar_rutas_recuperacion(auth_bp):
    @auth_bp.after_request
    def _proteger_respuestas_de_recuperacion(response):
        if request.endpoint in ('auth.solicitar_recuperacion', 'auth.restablecer_contrasena'):
            response.headers['Cache-Control'] = 'no-store, max-age=0'
            response.headers['Pragma'] = 'no-cache'
            # same-origin y no no-referrer: sobre HTTPS, Flask-WTF rechaza todo POST
            # sin cabecera Referer. El token del enlace sigue sin salir a terceros.
            response.headers['Referrer-Policy'] = 'same-origin'
            response.headers['X-Content-Type-Options'] = 'nosniff'
            response.headers['X-Frame-Options'] = 'DENY'
            response.headers['Content-Security-Policy'] = (
                "default-src 'none'; style-src 'self'; script-src 'self'; "
                "form-action 'self'; base-uri 'none'; frame-ancestors 'none'; "
                "img-src 'self' data:"
            )
        return response

    @auth_bp.route('/recuperar-contrasena', methods=['GET', 'POST'])
    @limiter.limit('10 per hour', methods=['POST'])
    @limiter.limit('3 per hour', key_func=clave_limite_por_correo, methods=['POST'])
    def solicitar_recuperacion():
        from app.routes import auth as auth_mod

        if request.method == 'POST':
            correo = request.form.get('correo', '').strip().lower()
            base_url = url_publica_configurada()
            usuario_smtp = current_app.config.get('SMTP_USER')
            clave_smtp = current_app.config.get('SMTP_PASSWORD')
            smtp_configurado = bool(
                current_app.config.get('SMTP_HOST')
                and (current_app.config.get('SMTP_FROM') or current_app.config.get('SMTP_USER'))
                and base_url
                and (bool(usuario_smtp) == bool(clave_smtp))
            )

            if correo and len(correo) <= 150 and smtp_configurado:
                instructor = Instructor.query.filter(
                    func.lower(Instructor.correo) == correo
                ).first()
                if instructor and instructor.activo:
                    token = secrets.token_urlsafe(32)
                    instructor.password_reset_token_hash = hashlib.sha256(
                        token.encode('ascii')
                    ).hexdigest()
                    instructor.password_reset_expires_at = utc_now() + RESET_EXPIRACION
                    db.session.commit()

                    enlace = f'{base_url}{url_for("auth.restablecer_contrasena")}?token={token}'
                    if not auth_mod._enviar_correo_recuperacion(instructor, enlace):
                        instructor.password_reset_token_hash = None
                        instructor.password_reset_expires_at = None
                        db.session.commit()
            elif not smtp_configurado:
                current_app.logger.warning(
                    'Recuperación no disponible: configure SMTP y PUBLIC_BASE_URL HTTPS.'
                )

            # El mismo mensaje para cuentas existentes, inactivas, inexistentes y
            # cuando el correo no se puede entregar, evitando revelar la identidad.
            flash(
                'Si existe una cuenta activa con ese correo, recibirás un enlace para cambiar la contraseña.',
                'success',
            )

        return render_template('recuperar_contrasena.html')

    @auth_bp.route('/restablecer-contrasena', methods=['GET', 'POST'])
    @limiter.limit('10 per minute', methods=['POST'])
    def restablecer_contrasena():
        token = (request.form.get('token') or request.args.get('token') or '').strip()

        if request.method == 'POST':
            password = request.form.get('password', '')
            confirmacion = request.form.get('confirmacion', '')
            if len(password) < 6:
                flash('La nueva contraseña debe tener al menos 6 caracteres.', 'error')
                return render_template('restablecer_contrasena.html', token=token)
            if len(password) > 128:
                flash('La contraseña no puede superar 128 caracteres.', 'error')
                return render_template('restablecer_contrasena.html', token=token)
            if password != confirmacion:
                flash('Las contraseñas no coinciden.', 'error')
                return render_template('restablecer_contrasena.html', token=token)

            token_valido = (
                20 <= len(token) <= 128 and all(caracter in TOKEN_URLSAFE for caracter in token)
            )
            if token_valido:
                huella = hashlib.sha256(token.encode('ascii')).hexdigest()
                instructor = (
                    Instructor.query.filter_by(password_reset_token_hash=huella)
                    .with_for_update()
                    .first()
                )
            else:
                instructor = None

            ahora = utc_now()
            if (
                not instructor
                or not instructor.activo
                or not instructor.password_reset_expires_at
                or instructor.password_reset_expires_at <= ahora
            ):
                flash('El enlace no es válido o venció. Solicita uno nuevo.', 'error')
                return render_template('restablecer_contrasena.html', token='')

            instructor.set_password(password)
            instructor.auth_version += 1
            instructor.password_reset_token_hash = None
            instructor.password_reset_expires_at = None
            db.session.commit()
            logout_user()
            flash('Contraseña actualizada. Ya puedes iniciar sesión.', 'success')
            return redirect(url_for('auth.login'))

        token_get = token if (20 <= len(token) <= 128 and all(c in TOKEN_URLSAFE for c in token)) else ''
        return render_template('restablecer_contrasena.html', token=token_get)
