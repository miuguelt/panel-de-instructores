import smtplib

from flask import (
    Blueprint,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy.exc import IntegrityError, OperationalError

from app import db, limiter
from app.helpers import utc_now
from app.models.instructor import Instructor
from app.routes.auth_google import registrar_rutas_google
from app.routes.auth_recuperacion import registrar_rutas_recuperacion
from app.routes.perfil import registrar_rutas_perfil
from app.services.auth_recuperacion import (
    TOKEN_URLSAFE as _TOKEN_URLSAFE,  # noqa: F401
    clave_limite_por_correo as _clave_limite_por_correo,  # noqa: F401
    destino_interno as _destino_interno,
    enviar_correo_recuperacion,
    url_publica_configurada as _url_publica_configurada,  # noqa: F401
)
from app.services.permisos import destino_inicio_usuario

auth_bp = Blueprint('auth', __name__, template_folder='../templates/auth')


def _enviar_correo_recuperacion(instructor, enlace):
    return enviar_correo_recuperacion(instructor, enlace, smtp_module=smtplib)


@auth_bp.route('/login', methods=['GET', 'POST'])
@limiter.limit('15 per minute', methods=['POST'])
def login():
    if current_user.is_authenticated:
        if getattr(current_user, 'debe_cambiar_password', False):
            return redirect(url_for('auth.cambiar_password_obligatorio'))
        return redirect(destino_inicio_usuario(current_user))

    if request.method == 'POST':
        correo = request.form.get('correo', '').strip().lower()
        password = request.form.get('password', '')

        try:
            instructor = Instructor.query.filter_by(correo=correo).first()
        except OperationalError:
            current_app.logger.exception('Error de conexión con la base de datos durante login.')
            flash('Servicio temporalmente no disponible. Intenta nuevamente en unos momentos.', 'error')
            return render_template('login.html')
        if instructor and instructor.check_password(password):
            if not instructor.activo:
                flash('Tu cuenta está desactivada. Contacta al administrador.', 'error')
                return render_template('login.html')
            login_user(instructor, remember=True)
            session.permanent = True
            instructor.ultima_conexion = utc_now()
            db.session.commit()
            if getattr(instructor, 'debe_cambiar_password', False):
                return redirect(url_for('auth.cambiar_password_obligatorio'))
            next_page = _destino_interno(request.args.get('next'))
            return redirect(next_page or destino_inicio_usuario(instructor))
        flash('Correo o contraseña incorrectos.', 'error')

    return render_template('login.html')


@auth_bp.route('/cambiar-password-obligatorio', methods=['GET', 'POST'])
def cambiar_password_obligatorio():
    """Obliga al instructor con clave temporal a definir una nueva contraseña."""
    if not current_user.is_authenticated:
        return redirect(url_for('auth.login'))

    if not getattr(current_user, 'debe_cambiar_password', False):
        return redirect(destino_inicio_usuario(current_user))

    if request.method == 'POST':
        nueva_password = (
            request.form.get('nueva_password')
            or request.form.get('password')
            or ''
        )
        confirmacion = request.form.get('confirmacion', '')

        if len(nueva_password) < 6:
            flash('La nueva contraseña debe tener al menos 6 caracteres.', 'error')
            return render_template('cambiar_password_obligatorio.html')

        if len(nueva_password) > 128:
            flash('La contraseña no puede superar 128 caracteres.', 'error')
            return render_template('cambiar_password_obligatorio.html')

        if nueva_password != confirmacion:
            flash('Las contraseñas no coinciden.', 'error')
            return render_template('cambiar_password_obligatorio.html')

        usuario = current_user._get_current_object()
        usuario.set_password(nueva_password)
        usuario.debe_cambiar_password = False
        usuario.auth_version = (usuario.auth_version or 1) + 1
        usuario.password_reset_token_hash = None
        usuario.password_reset_expires_at = None
        db.session.commit()

        login_user(usuario, remember=True)
        session.permanent = True
        flash('Contraseña actualizada correctamente. Bienvenido al panel.', 'success')
        return redirect(destino_inicio_usuario(usuario))

    return render_template('cambiar_password_obligatorio.html')


@auth_bp.route('/registro', methods=['GET', 'POST'])
@limiter.limit('10 per hour', methods=['POST'])
def registro():
    if current_user.is_authenticated:
        return redirect(url_for('instructor.dashboard'))

    if request.method == 'POST':
        nombre = request.form.get('nombre', '').strip()
        correo = request.form.get('correo', '').strip().lower()
        password = request.form.get('password', '')

        if not nombre or not correo or not password:
            flash('Todos los campos son obligatorios.', 'error')
            return render_template('registro.html')

        if not correo.endswith('@sena.edu.co'):
            flash('Debes usar tu correo institucional SENA (@sena.edu.co).', 'error')
            return render_template('registro.html')

        if Instructor.query.filter_by(correo=correo).first():
            flash('Ya existe una cuenta con ese correo.', 'error')
            return render_template('registro.html')

        if len(password) < 6:
            flash('La contraseña debe tener mínimo 6 caracteres.', 'error')
            return render_template('registro.html')

        if len(password) > 128:
            flash('La contraseña no puede superar 128 caracteres.', 'error')
            return render_template('registro.html')

        instructor = Instructor(nombre=nombre, correo=correo, rol='colaborador', perfil_completo=False)
        instructor.set_password(password)
        db.session.add(instructor)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash('Ya existe una cuenta con ese correo.', 'error')
            return render_template('registro.html')

        flash('Registro exitoso. Ya puedes iniciar sesión.', 'success')
        return redirect(url_for('auth.login'))

    return render_template('registro.html')


@auth_bp.route('/logout', methods=['POST'])
@login_required
def logout():
    logout_user()
    session.clear()
    session['_remember'] = 'clear'
    flash('Sesión cerrada correctamente.', 'success')
    resp = redirect(url_for('auth.login'))
    nombre_remember = current_app.config.get('REMEMBER_COOKIE_NAME', 'remember_token')
    resp.delete_cookie(
        nombre_remember,
        path=current_app.config.get('REMEMBER_COOKIE_PATH', '/'),
        domain=current_app.config.get('REMEMBER_COOKIE_DOMAIN'),
    )
    return resp


registrar_rutas_recuperacion(auth_bp)
registrar_rutas_google(auth_bp)
registrar_rutas_perfil(auth_bp)
