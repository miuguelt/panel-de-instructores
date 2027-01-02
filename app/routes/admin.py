"""Rutas del módulo administrativo de SENA Control."""

from app.helpers import fecha_hoy_colombia
import secrets
import string

from datetime import timedelta

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from sqlalchemy import or_

from app import db
from app.models.archivo_ficha import ETIQUETAS_TIPO, ArchivoFichaVersion
from app.models.ficha import Ficha
from app.models.ficha_instructor import FichaInstructor
from app.models.instructor import (
    HORAS_PLANTA_JORNADA_SEMANA,
    MODALIDADES_CONTRATISTA_HORAS,
    ROLES,
    TIPOS_VINCULACION,
    VINCULACION_CONTRATISTA,
    VINCULACION_PLANTA,
    Instructor,
)
from app.services.permisos import admin_required, coordinacion_required, puede_gestionar_ficha
from app.services.programacion_base import lunes_de, parsear_fecha
from app.services.programacion_consultas import asignaciones_en_rango
from app.services.programacion_horas import evaluar_balance_instructor, rango_consulta_horas

admin_bp = Blueprint('admin', __name__)


def generar_clave_temporal(longitud=8):
    """Genera una contraseña temporal segura y legible de caracteres alfanuméricos."""
    caracteres = string.ascii_letters + string.digits
    return ''.join(secrets.choice(caracteres) for _ in range(longitud))


def _parsear_horas_objetivo(valor: str, *, maximo: float, etiqueta: str) -> tuple[float | None, str | None]:
    texto = (valor or '').strip().replace(',', '.')
    if not texto:
        return None, None
    try:
        numero = float(texto)
    except ValueError:
        return None, f'Indica un número válido para {etiqueta}.'
    if numero <= 0 or numero > maximo:
        return None, f'{etiqueta.capitalize()} debe ser mayor que 0 y hasta {int(maximo)}.'
    return round(numero, 2), None


def _resolver_vinculacion_contratista(form, permitir_ajuste_excepcional: bool) -> tuple[dict, list[str]]:
    errores: list[str] = []
    modalidad = (form.get('modalidad_horas') or '').strip()
    horas_raw = (form.get('horas_objetivo') or '').strip()
    if modalidad in {'160', '120', '80'}:
        horas_objetivo = float(modalidad)
    elif modalidad == 'personalizada' or horas_raw:
        horas_objetivo, err_h = _parsear_horas_objetivo(horas_raw, maximo=300.0, etiqueta='las horas mensuales')
        if err_h:
            errores.append(err_h)
        elif horas_objetivo is None:
            errores.append('Indica las horas mensuales pactadas para la modalidad personalizada.')
    else:
        horas_objetivo = 160.0

    inicio_raw = (form.get('contrato_inicio') or '').strip()
    fin_raw = (form.get('contrato_fin') or '').strip()
    c_inicio = parsear_fecha(inicio_raw) if inicio_raw else None
    c_fin = parsear_fecha(fin_raw) if fin_raw else None
    if inicio_raw and c_inicio is None:
        errores.append('Indica una fecha válida de inicio de contrato.')
    if fin_raw and c_fin is None:
        errores.append('Indica una fecha válida de finalización de contrato.')
    if c_inicio and c_fin and c_fin < c_inicio:
        errores.append('La fecha de fin de contrato no puede ser anterior a la de inicio.')

    obs = ' '.join((form.get('observacion_horas') or '').split())[:300] or None if permitir_ajuste_excepcional else None
    return {
        'tipo_vinculacion': VINCULACION_CONTRATISTA,
        'horas_objetivo': horas_objetivo,
        'contrato_inicio': c_inicio,
        'contrato_fin': c_fin,
        'observacion_horas': obs,
    }, errores


def validar_y_aplicar_vinculacion(
    instructor: Instructor,
    form,
    *,
    permitir_ajuste_excepcional: bool,
) -> list[str]:
    """Valida y actualiza vinculación, horas pactadas y vigencia de contrato en memoria."""
    tipo = (form.get('tipo_vinculacion') or '').strip()
    if not tipo:
        instructor.tipo_vinculacion = None
        instructor.horas_objetivo = None
        instructor.contrato_inicio = None
        instructor.contrato_fin = None
        if permitir_ajuste_excepcional:
            instructor.observacion_horas = None
        return []
    if tipo not in TIPOS_VINCULACION:
        return ['Elige un tipo de vinculación válido: planta o contratista (OPS).']

    if tipo == VINCULACION_PLANTA:
        errores: list[str] = []
        horas_obj = None
        obs = None
        if permitir_ajuste_excepcional:
            horas_obj, err_h = _parsear_horas_objetivo(
                form.get('horas_objetivo') or '',
                maximo=HORAS_PLANTA_JORNADA_SEMANA,
                etiqueta='las horas semanales de excepción (máx. 42,5 h por Decreto 249/2004 y Res. 0642/2004)',
            )
            if err_h:
                errores.append(err_h)
            obs = ' '.join((form.get('observacion_horas') or '').split())[:300] or None
        if not errores:
            instructor.tipo_vinculacion = VINCULACION_PLANTA
            instructor.horas_objetivo = horas_obj
            instructor.contrato_inicio = None
            instructor.contrato_fin = None
            if permitir_ajuste_excepcional:
                instructor.observacion_horas = obs
        return errores

    datos, errores = _resolver_vinculacion_contratista(form, permitir_ajuste_excepcional)
    if not errores:
        for campo, valor in datos.items():
            if campo == 'observacion_horas' and not permitir_ajuste_excepcional:
                continue
            setattr(instructor, campo, valor)
    return errores


@admin_bp.route('/instructores', methods=['GET'], endpoint='instructores')
@admin_bp.route('/instructores', methods=['GET'], endpoint='listar_instructores')
@coordinacion_required
def listar_instructores():
    """Listado institucional de instructores, vinculación laboral y estado de acceso."""
    q = (request.args.get('q') or '').strip()
    vinculacion_filtro = (request.args.get('vinculacion') or '').strip()
    consulta = Instructor.query
    if q:
        termino = f'%{q}%'
        consulta = consulta.filter(
            (Instructor.nombre.ilike(termino)) | (Instructor.correo.ilike(termino))
        )
    if vinculacion_filtro == 'sin_definir':
        consulta = consulta.filter(
            or_(
                Instructor.tipo_vinculacion.is_(None),
                ~Instructor.tipo_vinculacion.in_(tuple(TIPOS_VINCULACION)),
            )
        )
    elif vinculacion_filtro in TIPOS_VINCULACION:
        consulta = consulta.filter(Instructor.tipo_vinculacion == vinculacion_filtro)

    instructores = consulta.order_by(Instructor.nombre.asc()).all()
    sin_vinculacion_count = Instructor.query.filter(
        Instructor.activo.is_(True),
        Instructor.rol != 'coordinacion',
        or_(
            Instructor.tipo_vinculacion.is_(None),
            ~Instructor.tipo_vinculacion.in_(tuple(TIPOS_VINCULACION)),
        ),
    ).count()
    return render_template(
        'admin/instructores.html',
        instructores=instructores,
        q=q,
        vinculacion_filtro=vinculacion_filtro,
        sin_vinculacion_count=sin_vinculacion_count,
        tipos_vinculacion=TIPOS_VINCULACION,
        modalidades_contratista=MODALIDADES_CONTRATISTA_HORAS,
        roles=ROLES,
    )


@admin_bp.route('/instructores/<int:instructor_id>', methods=['GET'])
@coordinacion_required
def perfil_instructor(instructor_id):
    """Perfil detallado del usuario con su vinculación, balance horario y fichas cargadas."""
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

    lunes = lunes_de(fecha_hoy_colombia())
    sabado = lunes + timedelta(days=5)
    q_desde, q_hasta = rango_consulta_horas([instructor], lunes, sabado)
    asigs = asignaciones_en_rango([instructor.id], q_desde, q_hasta)
    balance_horas = evaluar_balance_instructor(instructor, asigs, lunes, sabado)

    from app.models.ambiente import Ambiente
    from app.models.coordinacion_alcance import CoordinadorAlcance
    from app.models.equipo import EquipoEjecutor

    equipos_catalogo = EquipoEjecutor.query.filter_by(activo=True).order_by(EquipoEjecutor.nombre.asc()).all()
    sedes_catalogo = sorted({
        a.sede.strip() for a in Ambiente.query.all() if a.sede and a.sede.strip()
    })
    alcances = CoordinadorAlcance.query.filter_by(instructor_id=instructor.id).all()
    alcance_equipos_ids = {int(a.equipo_id) for a in alcances if a.equipo_id is not None}
    alcance_sedes = {a.sede.strip() for a in alcances if a.sede and a.sede.strip()}

    return render_template(
        'admin/perfil_instructor.html',
        instructor=instructor,
        roles=ROLES,
        etiquetas_tipo=ETIQUETAS_TIPO,
        fichas_cargadas=fichas_cargadas,
        fichas_colaborador=fichas_colaborador,
        archivos_cargados=archivos_cargados,
        balance_horas=balance_horas,
        tipos_vinculacion=TIPOS_VINCULACION,
        modalidades_contratista=MODALIDADES_CONTRATISTA_HORAS,
        equipos_catalogo=equipos_catalogo,
        sedes_catalogo=sedes_catalogo,
        alcance_equipos_ids=alcance_equipos_ids,
        alcance_sedes=alcance_sedes,
    )


@admin_bp.route('/instructores/<int:instructor_id>/vinculacion', methods=['POST'])
@coordinacion_required
def actualizar_vinculacion_instructor(instructor_id):
    """Actualiza vinculación (planta/contratista), horas pactadas y fechas de contrato."""
    instructor = db.session.get(Instructor, instructor_id)
    if not instructor:
        abort(404)
    errores = validar_y_aplicar_vinculacion(
        instructor,
        request.form,
        permitir_ajuste_excepcional=True,
    )
    destino = (
        url_for('admin.perfil_instructor', instructor_id=instructor.id)
        if request.form.get('volver') == 'perfil'
        else url_for('admin.listar_instructores', vinculacion=request.form.get('vinculacion_filtro') or None)
    )
    if errores:
        for err in errores:
            flash(err, 'error')
        return redirect(destino)
    db.session.commit()
    flash(
        f'Actualizaste la vinculación de {instructor.nombre}: {instructor.vinculacion_etiqueta}.',
        'success',
    )
    return redirect(destino)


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


@admin_bp.route('/instructores/<int:instructor_id>/alcance', methods=['POST'])
@coordinacion_required
def actualizar_alcance_coordinador(instructor_id):
    """Reemplaza el alcance N:M (equipos y sedes) de una cuenta de coordinación."""
    from flask_login import current_user
    from app.models.coordinacion_alcance import CoordinadorAlcance
    from app.models.equipo import EquipoEjecutor

    if not getattr(current_user, 'puede_autorizar_excepciones_horas', False):
        abort(403)
    instructor = db.session.get(Instructor, instructor_id)
    if not instructor:
        abort(404)

    equipo_ids_raw = request.form.getlist('equipo_ids')
    equipo_ids = sorted({int(v) for v in equipo_ids_raw if str(v).strip().isdigit()})
    validos = {e.id for e in EquipoEjecutor.query.filter(EquipoEjecutor.id.in_(equipo_ids)).all()} if equipo_ids else set()
    sedes = sorted({s.strip()[:120] for s in request.form.getlist('sedes') if s and s.strip()})

    CoordinadorAlcance.query.filter_by(instructor_id=instructor.id).delete(synchronize_session=False)
    for eq_id in sorted(validos):
        db.session.add(CoordinadorAlcance(instructor_id=instructor.id, equipo_id=eq_id))
    for sede in sedes:
        db.session.add(CoordinadorAlcance(instructor_id=instructor.id, sede=sede))
    db.session.commit()
    if hasattr(db.session, 'expire_all'):
        db.session.expire_all()
    if validos or sedes:
        flash(f'Actualizaste el alcance de {instructor.nombre} ({len(validos)} equipo(s), {len(sedes)} sede(s)).', 'success')
    else:
        flash(f'{instructor.nombre} ahora ve todo el centro por defecto.', 'success')
    return redirect(url_for('admin.perfil_instructor', instructor_id=instructor.id))

