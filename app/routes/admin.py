"""Rutas del módulo administrativo de SENA Control."""

import secrets
import string

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from app import db
from app.models.archivo_ficha import ETIQUETAS_TIPO, ArchivoFichaVersion
from app.models.ficha import Ficha
from app.models.ficha_instructor import FichaInstructor
from app.models.instructor import ROLES, Instructor
from app.services.permisos import admin_required, coordinacion_required, puede_gestionar_ficha

admin_bp = Blueprint('admin', __name__)


def generar_clave_temporal(longitud=8):
    """Genera una contraseña temporal segura y legible de caracteres alfanuméricos."""
    caracteres = string.ascii_letters + string.digits
    return ''.join(secrets.choice(caracteres) for _ in range(longitud))


@admin_bp.route('/instructores', methods=['GET'], endpoint='instructores')
@admin_bp.route('/instructores', methods=['GET'], endpoint='listar_instructores')
@coordinacion_required
def listar_instructores():
    """Listado institucional de instructores y su estado de acceso."""
    q = (request.args.get('q') or '').strip()
    consulta = Instructor.query
    if q:
        termino = f'%{q}%'
        consulta = consulta.filter(
            (Instructor.nombre.ilike(termino)) | (Instructor.correo.ilike(termino))
        )
    instructores = consulta.order_by(Instructor.nombre.asc()).all()
    return render_template(
        'admin/instructores.html',
        instructores=instructores,
        q=q,
        roles=ROLES,
    )


@admin_bp.route('/instructores/<int:instructor_id>', methods=['GET'])
@coordinacion_required
def perfil_instructor(instructor_id):
    """Perfil detallado del usuario con su última conexión y las fichas que ha cargado."""
    instructor = db.session.get(Instructor, instructor_id)
    if not instructor:
        abort(404)

    fichas_propias = (
        Ficha.query
        .filter_by(instructor_id=instructor.id)
        .order_by(Ficha.creada_en.desc())
        .all()
    )
    archivos_cargados = (
        ArchivoFichaVersion.query
        .filter_by(instructor_id=instructor.id)
        .order_by(ArchivoFichaVersion.creado_en.desc())
        .all()
    )
    vinculos_colaborador = (
        FichaInstructor.query
        .filter_by(instructor_id=instructor.id)
        .all()
    )

    ids_colaborador = {v.ficha_id for v in vinculos_colaborador}
    archivos_por_ficha = {}
    for archivo in archivos_cargados:
        archivos_por_ficha.setdefault(archivo.ficha_id, []).append(archivo)

    fichas_por_id = {f.id: f for f in fichas_propias}
    for archivo in archivos_cargados:
        if archivo.ficha_id not in fichas_por_id and archivo.ficha:
            fichas_por_id[archivo.ficha_id] = archivo.ficha

    fichas_cargadas = []
    for fid, ficha in fichas_por_id.items():
        archivos_ficha = archivos_por_ficha.get(fid, [])
        ultima_carga = archivos_ficha[0].creado_en if archivos_ficha else ficha.creada_en
        fichas_cargadas.append({
            'ficha': ficha,
            'es_responsable': ficha.instructor_id == instructor.id,
            'es_colaborador': fid in ids_colaborador,
            'archivos': archivos_ficha,
            'ultima_carga': ultima_carga,
            'puede_abrir': puede_gestionar_ficha(ficha),
        })

    fichas_cargadas.sort(
        key=lambda item: (item['ultima_carga'] is not None, item['ultima_carga']),
        reverse=True,
    )

    fichas_colaborador = [
        {
            'ficha': v.ficha,
            'fecha_asignacion': v.fecha_asignacion,
            'puede_abrir': puede_gestionar_ficha(v.ficha),
        }
        for v in vinculos_colaborador
        if v.ficha and v.ficha_id not in fichas_por_id
    ]

    return render_template(
        'admin/perfil_instructor.html',
        instructor=instructor,
        roles=ROLES,
        etiquetas_tipo=ETIQUETAS_TIPO,
        fichas_cargadas=fichas_cargadas,
        fichas_colaborador=fichas_colaborador,
        archivos_cargados=archivos_cargados,
    )


@admin_bp.route('/instructores/<int:instructor_id>/restablecer-clave', methods=['POST'])
@admin_required
def restablecer_clave_instructor(instructor_id):
    """Restablece la contraseña de un instructor asignando clave temporal y forzando cambio."""
    instructor = db.session.get(Instructor, instructor_id)
    if not instructor:
        abort(404)

    if not instructor.activo:
        flash('No se puede restablecer la contraseña de una cuenta inactiva.', 'error')
        return redirect(url_for('admin.listar_instructores'))

    clave_manual = (request.form.get('clave_temporal') or '').strip()
    if clave_manual:
        if len(clave_manual) < 6:
            flash('La contraseña temporal debe tener al menos 6 caracteres.', 'error')
            return redirect(url_for('admin.listar_instructores'))
        if len(clave_manual) > 128:
            flash('La contraseña temporal no puede superar 128 caracteres.', 'error')
            return redirect(url_for('admin.listar_instructores'))
        clave_temporal = clave_manual
    else:
        clave_temporal = generar_clave_temporal(8)

    instructor.set_password(clave_temporal)
    instructor.debe_cambiar_password = True
    instructor.auth_version = (instructor.auth_version or 1) + 1
    instructor.password_reset_token_hash = None
    instructor.password_reset_expires_at = None
    db.session.commit()

    flash(
        f'Se asignó la contraseña temporal al instructor {instructor.nombre}: {clave_temporal}. '
        'El instructor deberá cambiarla obligatoriamente en su próximo inicio de sesión.',
        'success',
    )
    return redirect(url_for('admin.listar_instructores'))


@admin_bp.route('/instructores/<int:instructor_id>/rol', methods=['POST'])
@admin_required
def cambiar_rol_instructor(instructor_id):
    """Asigna el perfil: instructor, coordinación o administración."""
    from flask_login import current_user

    instructor = db.session.get(Instructor, instructor_id)
    if not instructor:
        abort(404)
    rol = request.form.get('rol') or ''
    if rol not in ROLES:
        flash('Elige un perfil válido.', 'error')
        return redirect(url_for('admin.listar_instructores'))
    if instructor.id == current_user.id and rol != 'admin':
        flash('No puedes quitarte tu propio perfil de administración.', 'error')
        return redirect(url_for('admin.listar_instructores'))
    instructor.rol = rol
    db.session.commit()
    flash(f'{instructor.nombre} ahora tiene el perfil {ROLES[rol]}.', 'success')
    return redirect(url_for('admin.listar_instructores'))
