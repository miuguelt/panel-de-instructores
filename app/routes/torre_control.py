"""Rutas de Torre Panorámica v2 (4 capas + pestañas temáticas) y «Mi jornada hoy»."""

from __future__ import annotations

from flask import Blueprint, abort, render_template, request
from flask_login import current_user, login_required

from app.services.mi_jornada import construir_mi_jornada
from app.services.permisos import alcance_coordinador, fichas_en_alcance, torre_control_required
from app.services.torre_control import construir_torre_control
from app.services.torre_panoramica import (
    construir_cumplimiento_documental,
    construir_opciones_filtros,
    construir_panorama_productiva_tyt,
    construir_salud_academica,
    parsear_filtros_torre,
)

torre_control_bp = Blueprint('torre_control', __name__, template_folder='../templates')


def armar_contexto_panoramico(usuario, args, *, permitir_privados: bool = True) -> dict:
    """Construye el contexto compartido de filtros y pestañas para la Torre Panorámica v2."""
    filtros = parsear_filtros_torre(args)
    alcance = alcance_coordinador(usuario)
    ver_todo = bool(filtros['ver_todo'] and not alcance['es_lider_solo'])
    tab = filtros['tab']
    if not permitir_privados and tab == 'docentes':
        tab = 'operacion'
    filtros['tab'] = tab

    fichas_base = fichas_en_alcance(usuario, ver_todo=ver_todo)
    fichas = fichas_en_alcance(usuario, ver_todo=ver_todo, filtros=filtros)
    opciones = construir_opciones_filtros(fichas_base)

    ctx: dict = {
        'filtros': filtros,
        'opciones': opciones,
        'alcance': alcance,
        'ver_todo': ver_todo,
        'tab_activa': tab,
        'solo_lectura_centro': bool(alcance['restringido'] and ver_todo),
        'permitir_privados': bool(permitir_privados and not alcance['es_lider_solo']),
        'salud': None,
        'productiva': None,
        'documental': None,
        'docentes': None,
        'metas_panel': None,
    }
    if tab == 'academica':
        ctx['salud'] = construir_salud_academica(fichas, semaforo_filtro=filtros['semaforo'])
    elif tab == 'productiva':
        ctx['productiva'] = construir_panorama_productiva_tyt(fichas)
    elif tab == 'documental':
        ctx['documental'] = construir_cumplimiento_documental(fichas)
    elif tab == 'docentes' and ctx['permitir_privados']:
        from app.models.instructor import Instructor
        from app.services.desempeno_docente import construir_reporte_docente_integral

        if alcance['restringido'] and not ver_todo:
            eq_ids = alcance['equipos_ids']
            instructores = (
                Instructor.query.filter(Instructor.activo.is_(True), Instructor.equipo_id.in_(eq_ids))
                .order_by(Instructor.nombre.asc()).all()
                if eq_ids else []
            )
        else:
            instructores = None
        ctx['docentes'] = construir_reporte_docente_integral(
            filtros['anio'], filtros['mes'], instructores=instructores,
        )
    elif tab == 'metas':
        from app.models.centro_analitica import ETIQUETAS_INDICADOR_META
        from app.services.centro_historicos import consultar_tendencias_centro, evaluar_metas_centro

        estrategia_trend = filtros['estrategia'] if filtros['estrategia'] else None
        ctx['metas_panel'] = {
            'tendencias': consultar_tendencias_centro(
                equipo_id=filtros['equipo_id'],
                sede=filtros['sede'],
                estrategia=estrategia_trend,
            ),
            'metas': evaluar_metas_centro(
                filtros['anio'],
                trimestre=filtros['trimestre'],
                fichas=fichas,
                equipo_id=filtros['equipo_id'],
                sede=filtros['sede'],
                usuario=usuario,
            ),
            'indicadores': ETIQUETAS_INDICADOR_META,
            'anio': filtros['anio'],
            'trimestre': filtros['trimestre'],
        }
    return ctx


@torre_control_bp.route('/coordinacion/torre-control')
@login_required
@torre_control_required
def torre():
    """Vista panorámica v2: 4 capas + pestañas filtradas al alcance del usuario."""
    permitir_privados = bool(getattr(current_user, 'es_coordinacion', False))
    ctx = armar_contexto_panoramico(current_user, request.args, permitir_privados=permitir_privados)
    data = construir_torre_control(
        usuario=current_user,
        filtros=ctx['filtros'],
        ver_todo=ctx['ver_todo'],
    )
    return render_template('coordinacion/torre_control.html', data=data, **ctx)


@torre_control_bp.route('/instructor/mi-jornada-hoy')
@login_required
def mi_jornada():
    """Resumen diario accionable para el instructor."""
    return render_template('instructor/mi_jornada.html', jornada=construir_mi_jornada(current_user))


@torre_control_bp.route('/coordinacion/torre-control/validar-privado')
@login_required
@torre_control_required
def validar_acceso_privado():
    """Protección explícita para vistas reservadas a coordinación y subdirección."""
    if not getattr(current_user, 'es_coordinacion', False):
        abort(403)
    return {'ok': True}
