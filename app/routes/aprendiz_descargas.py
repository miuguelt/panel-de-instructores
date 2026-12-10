"""Rutas de descarga de archivos, evidencias, planes y soportes del aprendiz."""

from __future__ import annotations

from flask import abort, request, session
from flask_login import current_user

from app import db, limiter
from app.models.alertas import PlanMejoramiento
from app.models.aprendiz import Aprendiz
from app.models.asistencia import RegistroAsistencia
from app.models.grupo import Grupo
from app.models.material import MaterialFicha
from app.models.tarea import Entrega, Tarea
from app.services.archivos import ArchivoService, nombre_original_desde_ruta, resolver_archivo_subido
from app.services.permisos import aprendiz_de_sesion, puede_gestionar_ficha, puede_gestionar_tarea


def _resolver_archivo_subido(filename):
    try:
        return resolver_archivo_subido(filename)
    except FileNotFoundError:
        abort(404)


def _puede_descargar_archivo(candidatos):
    tareas = Tarea.query.filter(Tarea.material_apoyo_url.in_(candidatos)).all()
    entregas = Entrega.query.filter(Entrega.archivo_url.in_(candidatos)).all()
    registros = RegistroAsistencia.query.filter(RegistroAsistencia.soporte_url.in_(candidatos)).all()
    materiales = MaterialFicha.query.filter(MaterialFicha.url_archivo.in_(candidatos)).all()

    if current_user.is_authenticated:
        if any(puede_gestionar_tarea(t) for t in tareas):
            return True
        if any(
            e.tarea and e.aprendiz and e.aprendiz.ficha_id == e.tarea.ficha_id and puede_gestionar_tarea(e.tarea)
            for e in entregas
        ):
            return True
        if any(r.sesion and r.sesion.ficha and puede_gestionar_ficha(r.sesion.ficha) for r in registros):
            return True
        return any(m.ficha and puede_gestionar_ficha(m.ficha) for m in materiales)

    ficha_id = request.args.get('ficha_id', type=int) or session.get('aprendiz_ficha_id')
    aprendiz = aprendiz_de_sesion(ficha_id) if ficha_id else None
    if not aprendiz:
        return False
    if any(t.ficha_id == ficha_id for t in tareas):
        return True
    if any(
        e.aprendiz_id == aprendiz.id and e.tarea and e.aprendiz
        and e.aprendiz.ficha_id == ficha_id and e.tarea.ficha_id == ficha_id
        for e in entregas
    ):
        return True
    if any(m.ficha_id == ficha_id for m in materiales):
        return True
    return any(r.aprendiz_id == aprendiz.id and r.sesion and r.sesion.ficha_id == ficha_id for r in registros)


def registrar_rutas_descargas(aprendiz_bp):
    @aprendiz_bp.route('/descargar/<path:filename>')
    @limiter.limit('60 per minute')
    def descargar_archivo(filename):
        raiz, relativa, candidatos = _resolver_archivo_subido(filename)
        if not _puede_descargar_archivo(candidatos):
            abort(404)
        material = MaterialFicha.query.filter(MaterialFicha.url_archivo.in_(candidatos)).first()
        return ArchivoService.enviar(
            raiz, relativa, nombre_descarga=(material.nombre_archivo if material else ''),
            inline=request.args.get('inline') == '1',
        )

    @aprendiz_bp.route('/descargar-evidencia/<int:entrega_id>')
    @limiter.limit('60 per minute')
    def descargar_evidencia(entrega_id):
        entrega = db.session.get(Entrega, entrega_id)
        ficha_id = session.get('aprendiz_ficha_id')
        documento = session.get('aprendiz_documento', '').strip()
        aprendiz = Aprendiz.query.filter_by(ficha_id=ficha_id, documento=documento).first() if ficha_id and documento else None
        if (
            not entrega or not entrega.archivo_url or not aprendiz or not entrega.tarea
            or entrega.tarea.ficha_id != ficha_id or not entrega.aprendiz or entrega.aprendiz.ficha_id != ficha_id
        ):
            abort(404)
        if entrega.grupo_id:
            puede = bool(
                entrega.tarea.es_grupal and Grupo.query.filter(
                    Grupo.id == entrega.grupo_id, Grupo.ficha_id == ficha_id, Grupo.activo.is_(True),
                    Grupo.aprendices.any(Aprendiz.id == aprendiz.id),
                    Grupo.tareas_grupales.any(Tarea.id == entrega.tarea_id),
                ).first()
            )
        else:
            puede = entrega.aprendiz_id == aprendiz.id
        if not puede:
            abort(404)
        raiz, relativa, _ = _resolver_archivo_subido(entrega.archivo_url)
        return ArchivoService.enviar(
            raiz, relativa,
            nombre_descarga=f'evidencia_{entrega.id}_{nombre_original_desde_ruta(entrega.archivo_url)}',
        )

    @aprendiz_bp.route('/descargar-evidencia-plan/<int:plan_id>')
    @limiter.limit('60 per minute')
    def descargar_evidencia_plan(plan_id):
        plan = db.session.get(PlanMejoramiento, plan_id)
        ficha_id = session.get('aprendiz_ficha_id')
        documento = session.get('aprendiz_documento', '').strip()
        aprendiz = Aprendiz.query.filter_by(ficha_id=ficha_id, documento=documento).first() if ficha_id and documento else None
        if not plan or not plan.evidencia_url or not aprendiz or plan.aprendiz_id != aprendiz.id or plan.ficha_id != ficha_id:
            abort(404)
        raiz, relativa, _ = _resolver_archivo_subido(plan.evidencia_url)
        return ArchivoService.enviar(
            raiz, relativa,
            nombre_descarga=f'plan_{plan.id}_evidencia_{nombre_original_desde_ruta(plan.evidencia_url)}',
        )

    @aprendiz_bp.route('/descargar-soporte/<int:registro_id>')
    @limiter.limit('60 per minute')
    def descargar_soporte(registro_id):
        registro = db.session.get(RegistroAsistencia, registro_id)
        ficha_id = session.get('aprendiz_ficha_id')
        documento = session.get('aprendiz_documento', '').strip()
        aprendiz = Aprendiz.query.filter_by(ficha_id=ficha_id, documento=documento).first() if ficha_id and documento else None
        if (
            not registro or not registro.soporte_url or not aprendiz
            or registro.aprendiz_id != aprendiz.id or not registro.sesion or registro.sesion.ficha_id != ficha_id
        ):
            abort(404)
        raiz, relativa, _ = _resolver_archivo_subido(registro.soporte_url)
        return ArchivoService.enviar(
            raiz, relativa,
            nombre_descarga=f'soporte_inasistencia_{registro.id}_{nombre_original_desde_ruta(registro.soporte_url)}',
        )
