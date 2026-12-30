"""First-access profile: the instructor declares a career and lands in an executing team."""

from __future__ import annotations

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user

from app import db
from app.domain.catalogo_formacion import normalizar
from app.models.catalogo_formacion import Carrera
from app.models.instructor import MODALIDADES_CONTRATISTA_HORAS, TIPOS_VINCULACION
from app.routes.admin import validar_y_aplicar_vinculacion
from app.services.catalogo_formacion import asegurar_catalogo

OPCION_OTRA = 'Otra'


def asignar_carrera(instructor, texto: str) -> str | None:
    """Apply the career to the instructor; return the assigned team name, if any.

    A catalogue career moves an instructor without team into its area team.
    Any other text is stored as 'other career' and left for coordination.
    """
    clave = normalizar(texto)
    carrera = next((c for c in Carrera.query.all() if normalizar(c.nombre) == clave), None)
    if carrera is None:
        instructor.carrera_id = None
        instructor.carrera_otra = texto
        return None
    instructor.carrera_id = carrera.id
    instructor.carrera_otra = None
    equipo = carrera.area.equipo if carrera.area else None
    if equipo is not None and equipo.activo and instructor.equipo_id is None:
        instructor.equipo_id = equipo.id
        return equipo.nombre
    return None


def registrar_rutas_perfil(bp):
    @bp.route('/perfil/completar', methods=['GET', 'POST'])
    def completar_perfil():
        if not current_user.is_authenticated:
            return redirect(url_for('auth.login'))
        if current_user.perfil_completo:
            from app.services.permisos import destino_inicio_usuario

            return redirect(destino_inicio_usuario(current_user))
        asegurar_catalogo()
        carreras = [c.nombre for c in Carrera.query.order_by(Carrera.nombre).all()]
        opciones_ctx = {
            'carreras': carreras,
            'opcion_otra': OPCION_OTRA,
            'tipos_vinculacion': TIPOS_VINCULACION,
            'modalidades_contratista': MODALIDADES_CONTRATISTA_HORAS,
        }
        if request.method == 'POST':
            nombre = (request.form.get('nombre') or '').strip()
            carrera = (request.form.get('carrera') or '').strip()
            otra = (request.form.get('carrera_otra') or '').strip()
            if carrera == OPCION_OTRA:
                carrera = otra
            errores = []
            if not nombre or len(nombre) > 150:
                errores.append('Escribe tu nombre completo (máximo 150 caracteres).')
            if not carrera or len(carrera) > 150:
                errores.append('Indica tu carrera o profesión (máximo 150 caracteres).')
            usuario = current_user._get_current_object()
            if (request.form.get('tipo_vinculacion') or '').strip():
                errores.extend(
                    validar_y_aplicar_vinculacion(
                        usuario,
                        request.form,
                        permitir_ajuste_excepcional=False,
                    )
                )
            if errores:
                db.session.rollback()
                for error in errores:
                    flash(error, 'error')
                return render_template('completar_perfil.html', **opciones_ctx,
                                       nombre=nombre, carrera=carrera), 400
            usuario.nombre = nombre
            equipo = asignar_carrera(usuario, carrera)
            usuario.perfil_completo = True
            db.session.commit()
            if equipo:
                flash(f'Perfil completo. Quedaste en el equipo ejecutor {equipo}; '
                      'coordinación puede moverte si corresponde.', 'success')
            else:
                flash('Perfil completo. Coordinación te asignará a tu equipo ejecutor.', 'success')
            from app.services.permisos import destino_inicio_usuario

            return redirect(destino_inicio_usuario(usuario))
        return render_template('completar_perfil.html', **opciones_ctx,
                               nombre=current_user.nombre, carrera='')
