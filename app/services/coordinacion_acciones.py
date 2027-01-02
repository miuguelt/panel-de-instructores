"""Acciones en lote para coordinación y bandeja centralizada de novedades del aprendiz."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy.orm import joinedload

from app import db
from app.helpers import fecha_hoy_colombia
from app.models.archivo_ficha import ArchivoFichaVersion, TIPO_REPORTE_JUICIOS
from app.models.ficha import Ficha
from app.models.instructor import Instructor
from app.models.novedades import NovedadAprendiz
from app.models.tarea import Entrega, Tarea
from app.services.alertas_notificaciones import registrar_notificacion
from app.services.control_jornada import construir_control_jornada, enviar_recordatorio_llamado_lista
from app.services.fase3_productiva import _sumar_dias_habiles
from app.services.novedades import cambiar_estado_novedad
from app.services.permisos import fichas_en_alcance


def _registrar_si_nueva(dest_id: int, msg: str, clave: str, ficha_id: int, url: str) -> bool:
    from app.models.alertas import Notificacion

    existe = Notificacion.query.filter_by(
        destinatario_tipo='instructor', destinatario_id=dest_id, clave=clave[:180],
    ).first()
    if existe is not None:
        return False
    registrar_notificacion(
        'instructor', dest_id, msg, 'general', clave,
        ficha_id=ficha_id, url=url, enviar_correo=False,
    )
    return True


def enviar_recordatorios_masivos(
    actor: Instructor,
    tipo: str,
    *,
    fichas: list[Ficha] | None = None,
    hoy: date | None = None,
) -> dict[str, Any]:
    """Envía recordatorios idempotentes en lote según el tipo operativo."""
    fecha_ref = hoy or fecha_hoy_colombia()
    if tipo not in ('sofia_desactualizado', 'llamado_pendiente', 'entregas_fuera_sla'):
        raise ValueError('Tipo de recordatorio masivo no válido.')

    alcance_fichas = fichas if fichas is not None else fichas_en_alcance(actor)
    fichas_ids = {f.id for f in alcance_fichas}
    notificados = 0
    cubiertas = 0

    if tipo == 'llamado_pendiente':
        jornada = construir_control_jornada(actor, fecha_ref, estado='pendiente')
        for fila in jornada['filas']:
            if fila['ficha'].id not in fichas_ids:
                continue
            env = enviar_recordatorio_llamado_lista(actor, fila['ficha'].id, fecha_ref, fila['jornada'])
            if env:
                notificados += env
                cubiertas += 1
        return {'tipo': tipo, 'notificados': notificados, 'fichas': cubiertas}

    if tipo == 'sofia_desactualizado':
        for ficha in alcance_fichas:
            if not ficha.instructor_id:
                continue
            ultima = (
                ArchivoFichaVersion.query.filter_by(
                    ficha_id=ficha.id, tipo=TIPO_REPORTE_JUICIOS, estado='procesado',
                )
                .order_by(ArchivoFichaVersion.creado_en.desc())
                .first()
            )
            if ultima and ultima.creado_en and (fecha_ref - fecha_hoy_colombia(ultima.creado_en)).days <= 15:
                continue
            clave = f'lote-sofia:{ficha.id}:{fecha_ref.isoformat()}'
            msg = (
                f'Recordatorio de coordinación: la ficha {ficha.codigo} requiere un reporte reciente '
                'de juicios evaluativos de SOFIA Plus.'
            )
            if _registrar_si_nueva(
                ficha.instructor_id, msg, clave, ficha.id,
                f'/instructor/fichas/{ficha.id}/aprendices',
            ):
                notificados += 1
                cubiertas += 1
        db.session.commit()
        return {'tipo': tipo, 'notificados': notificados, 'fichas': cubiertas}

    # entregas_fuera_sla
    if not fichas_ids:
        return {'tipo': tipo, 'notificados': 0, 'fichas': 0}
    tareas = Tarea.query.filter(Tarea.ficha_id.in_(list(fichas_ids))).all()
    por_tarea = {t.id: t for t in tareas}
    pendientes = (
        Entrega.query.filter(Entrega.tarea_id.in_(list(por_tarea)), Entrega.calificada.is_(False)).all()
        if por_tarea else []
    )
    por_instructor_ficha: dict[tuple[int, int], int] = {}
    for ent in pendientes:
        t = por_tarea[ent.tarea_id]
        base = ent.fecha_entrega.date() if ent.fecha_entrega else fecha_ref
        if fecha_ref > _sumar_dias_habiles(base, t.sla_revision_dias_habiles or 2):
            clave_if = (t.instructor_id, t.ficha_id)
            por_instructor_ficha[clave_if] = por_instructor_ficha.get(clave_if, 0) + 1
    for (inst_id, fid), total in por_instructor_ficha.items():
        clave = f'lote-sla:{fid}:{inst_id}:{fecha_ref.isoformat()}'
        msg = (
            f'Recordatorio de coordinación: tienes {total} entrega(s) pendiente(s) '
            'fuera del plazo de 2 días hábiles.'
        )
        if _registrar_si_nueva(inst_id, msg, clave, fid, '/instructor/mi-jornada-hoy'):
            notificados += 1
            cubiertas += 1
    db.session.commit()
    return {'tipo': tipo, 'notificados': notificados, 'fichas': cubiertas}


def listar_novedades_pendientes_alcance(
    usuario: Instructor,
    *,
    ver_todo: bool = False,
    estado: str = 'solicitada',
) -> list[NovedadAprendiz]:
    """Lista novedades académicas dentro del alcance del usuario directivo."""
    fichas = fichas_en_alcance(usuario, ver_todo=ver_todo)
    if not fichas:
        return []
    ficha_ids = [f.id for f in fichas]
    consulta = (
        NovedadAprendiz.query.options(joinedload(NovedadAprendiz.aprendiz))
        .filter(NovedadAprendiz.ficha_id.in_(ficha_ids))
    )
    if estado in ('solicitada', 'autorizada', 'negada'):
        consulta = consulta.filter(NovedadAprendiz.estado == estado)
    return consulta.order_by(NovedadAprendiz.fecha_solicitud.desc(), NovedadAprendiz.id.desc()).all()


def decidir_novedad_coordinacion(
    actor: Instructor,
    novedad_id: int,
    nuevo_estado: str,
    *,
    observacion: str = '',
    acta_comite: str = '',
) -> NovedadAprendiz:
    """Valida alcance y decide una novedad desde la bandeja central de coordinación."""
    novedad = db.session.get(NovedadAprendiz, novedad_id)
    if novedad is None:
        raise LookupError('Novedad no encontrada.')
    permitidas = {f.id for f in fichas_en_alcance(actor, ver_todo=False)}
    if novedad.ficha_id not in permitidas:
        raise PermissionError('Esta novedad está fuera de tu alcance de coordinación.')
    if observacion.strip():
        prev = (novedad.observacion or '').strip()
        novedad.observacion = f'{prev}\nDecisión coordinación: {observacion.strip()}'.strip()
    novedad = cambiar_estado_novedad(
        novedad,
        nuevo_estado,
        instructor_id=actor.id,
        acta_comite=acta_comite,
    )
    ficha = db.session.get(Ficha, novedad.ficha_id)
    msg = (
        f'Tu solicitud de {novedad.etiqueta_tipo.lower()} fue '
        f'{novedad.etiqueta_estado.lower()} por coordinación.'
    )
    registrar_notificacion(
        'aprendiz', novedad.aprendiz_id, msg, 'general',
        f'novedad-dec:{novedad.id}:{nuevo_estado}',
        ficha_id=novedad.ficha_id,
        url=f'/aprendiz/{novedad.ficha_id}/novedades',
        enviar_correo=False,
    )
    if ficha and ficha.instructor_id:
        registrar_notificacion(
            'instructor', ficha.instructor_id,
            f'Coordinación dejó como {novedad.etiqueta_estado.lower()} la novedad #{novedad.id} de la ficha {ficha.codigo}.',
            'general',
            f'novedad-inst:{novedad.id}:{nuevo_estado}',
            ficha_id=ficha.id,
            url=f'/instructor/fichas/{ficha.id}/novedades-productiva',
            enviar_correo=False,
        )
    db.session.commit()
    return novedad
