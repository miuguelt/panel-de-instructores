"""Notificaciones in-app y del navegador (sin SMTP) para programación y equipos ejecutores."""

from __future__ import annotations
from app.helpers import fecha_hoy_colombia

from datetime import date
from typing import Iterable

from app.models.equipo import EquipoEjecutor
from app.models.ficha import Ficha
from app.models.instructor import ROLES_COORDINACION, Instructor
from app.models.programacion import CambioProgramacion
from app.services.alertas_notificaciones import registrar_notificacion


def usuarios_coordinacion_activos(excluir_id: int | None = None) -> list[Instructor]:
    """Devuelve cuentas activas con rol de coordinación o administración."""
    consulta = Instructor.query.filter(
        Instructor.rol.in_(tuple(ROLES_COORDINACION)),
        Instructor.activo.is_(True),
    )
    if excluir_id is not None:
        consulta = consulta.filter(Instructor.id != excluir_id)
    return consulta.order_by(Instructor.id).all()


def _lider_activo(equipo: EquipoEjecutor | None) -> Instructor | None:
    if not equipo or not equipo.lider_id:
        return None
    lider = equipo.lider
    if lider and lider.activo:
        return lider
    return None


def _notificar(
    destinatario_id: int | None,
    mensaje: str,
    tipo: str,
    clave: str,
    url: str,
    ficha_id: int | None = None,
    enviados: set[int] | None = None,
    excluir_id: int | None = None,
) -> bool:
    if not destinatario_id or destinatario_id == excluir_id:
        return False
    if enviados is not None and destinatario_id in enviados:
        return False
    registrar_notificacion(
        'instructor',
        destinatario_id,
        mensaje,
        tipo,
        clave,
        ficha_id=ficha_id,
        url=url,
        enviar_correo=False,
    )
    if enviados is not None:
        enviados.add(destinatario_id)
    return True


def _fecha_iso_cambio(cambio: CambioProgramacion) -> str:
    datos = cambio.despues_json or cambio.antes_json or {}
    valor = datos.get('fecha_inicio')
    return str(valor) if valor else fecha_hoy_colombia().isoformat()


def _lideres_equipos(equipos: Iterable[EquipoEjecutor | None]) -> list[tuple[EquipoEjecutor, Instructor]]:
    resultado: list[tuple[EquipoEjecutor, Instructor]] = []
    vistos: set[int] = set()
    for equipo in equipos:
        if not equipo or equipo.id in vistos:
            continue
        lider = _lider_activo(equipo)
        if lider:
            vistos.add(equipo.id)
            resultado.append((equipo, lider))
    return resultado


def notificar_cambio_programacion(
    cambio: CambioProgramacion,
    *,
    actor: Instructor,
    ficha: Ficha | None,
    instructor: Instructor | None,
    instructor_anterior: Instructor | None = None,
    equipo_ficha: EquipoEjecutor | None = None,
    equipo_instructor: EquipoEjecutor | None = None,
    equipo_anterior: EquipoEjecutor | None = None,
) -> int:
    """Emite notificaciones por rol (in-app/navegador, sin SMTP) tras un cambio en firme."""
    enviados: set[int] = set()
    total = 0
    ficha_id = ficha.id if ficha else None
    fecha_iso = _fecha_iso_cambio(cambio)
    nota_motivo = f' Motivo: {cambio.motivo}.' if cambio.motivo else ''
    mensaje_base = f'{cambio.resumen}{nota_motivo}'
    prefijo = f'prog-cambio:{cambio.id}'
    url_mia = f'/programacion/mia?fecha={fecha_iso}'

    for afectado in (instructor, instructor_anterior):
        if afectado and _notificar(
            afectado.id,
            f'{actor.nombre} actualizó tu programación: {mensaje_base}',
            'programacion', f'{prefijo}:inst:{afectado.id}', url_mia,
            ficha_id=ficha_id, enviados=enviados, excluir_id=actor.id,
        ):
            total += 1

    url_cambios = (
        f'/programacion/cambios?equipo={cambio.equipo_id}'
        if cambio.equipo_id else '/programacion/cambios'
    )
    es_coord = bool(actor.es_coordinacion)
    texto_coord = (
        f'{actor.nombre} (coordinación) registró un cambio: {mensaje_base}'
        if es_coord else
        f'{actor.nombre} (líder de equipo) registró un cambio en firme: {mensaje_base}'
    )
    for coord in usuarios_coordinacion_activos(excluir_id=actor.id):
        if _notificar(
            coord.id, texto_coord, 'programacion',
            f'{prefijo}:coord:{coord.id}', url_cambios,
            ficha_id=ficha_id, enviados=enviados, excluir_id=actor.id,
        ):
            total += 1

    for equipo_obj, lider in _lideres_equipos((equipo_instructor, equipo_ficha, equipo_anterior)):
        url_lider = f'/programacion/?vista=semana&fecha={fecha_iso}&equipo={equipo_obj.id}'
        rol_texto = 'Coordinación' if es_coord else actor.nombre
        if _notificar(
            lider.id,
            f'{rol_texto} realizó un cambio en programación ({equipo_obj.nombre}): {mensaje_base}',
            'programacion', f'{prefijo}:lider:{lider.id}', url_lider,
            ficha_id=ficha_id, enviados=enviados, excluir_id=actor.id,
        ):
            total += 1
    return total


def notificar_copia_programacion(
    actor: Instructor,
    *,
    equipo: EquipoEjecutor | None,
    destino_inicio: date,
    destino_fin: date,
    creadas: int,
    omitidas: int,
    instructores_conteo: dict[int, int],
    lideres_cruzados: Iterable[tuple[EquipoEjecutor, Instructor]] = (),
    clave_lote: str,
) -> int:
    """Envía una única notificación resumida por rol/afectado tras copiar un periodo."""
    enviados: set[int] = set()
    total = 0
    rango = f'{destino_inicio:%d/%m/%Y} al {destino_fin:%d/%m/%Y}'
    nombre_eq = equipo.nombre if equipo else 'todos los equipos'
    sufijo_omit = f' ({omitidas} bloque(s) omitido(s) por choque o festivo).' if omitidas else '.'
    fecha_iso = destino_inicio.isoformat()

    for inst_id, cantidad in instructores_conteo.items():
        if _notificar(
            inst_id,
            f'{actor.nombre} copió {cantidad} asignación(es) tuyas para el periodo {rango}{sufijo_omit}',
            'programacion', f'prog-copia:{clave_lote}:inst:{inst_id}',
            f'/programacion/mia?fecha={fecha_iso}',
            enviados=enviados, excluir_id=actor.id,
        ):
            total += 1

    url_cambios = f'/programacion/cambios?equipo={equipo.id}' if equipo else '/programacion/cambios'
    resumen_coord = (
        f'{actor.nombre} copió programación ({nombre_eq}) al periodo {rango}: '
        f'{creadas} bloque(s) creado(s){sufijo_omit}'
    )
    for coord in usuarios_coordinacion_activos(excluir_id=actor.id):
        if _notificar(
            coord.id, resumen_coord, 'programacion',
            f'prog-copia:{clave_lote}:coord:{coord.id}', url_cambios,
            enviados=enviados, excluir_id=actor.id,
        ):
            total += 1

    equipos_aviso: list[tuple[EquipoEjecutor, Instructor]] = []
    if equipo:
        lider_eq = _lider_activo(equipo)
        if lider_eq:
            equipos_aviso.append((equipo, lider_eq))
    equipos_aviso.extend(lideres_cruzados)
    for eq_obj, lider in equipos_aviso:
        if _notificar(
            lider.id,
            f'{actor.nombre} copió programación con impacto en {eq_obj.nombre} ({rango}): '
            f'{creadas} bloque(s) creado(s){sufijo_omit}',
            'programacion', f'prog-copia:{clave_lote}:lider:{lider.id}',
            f'/programacion/?vista=semana&fecha={fecha_iso}&equipo={eq_obj.id}',
            enviados=enviados, excluir_id=actor.id,
        ):
            total += 1
    return total


def notificar_cambio_equipo(
    actor: Instructor,
    evento: str,
    *,
    equipo: EquipoEjecutor | None = None,
    equipo_anterior: EquipoEjecutor | None = None,
    instructor: Instructor | None = None,
    lider_anterior: Instructor | None = None,
    lider_nuevo: Instructor | None = None,
    ficha: Ficha | None = None,
    clave_evento: str,
) -> int:
    """Notifica cambios en equipos ejecutores (líder, miembro o ficha) sin SMTP."""
    enviados: set[int] = set()
    total = 0
    ficha_id = ficha.id if ficha else None
    prefijo = f'equipo:{evento}:{clave_evento}'
    nombre_eq = equipo.nombre if equipo else 'sin equipo'
    nombre_ant = equipo_anterior.nombre if equipo_anterior else 'sin equipo'

    if evento == 'lider_actualizado' and equipo:
        msg_general = (
            f'{actor.nombre} asignó a {lider_nuevo.nombre} como líder del equipo {nombre_eq}.'
            if lider_nuevo else
            f'{actor.nombre} dejó el equipo {nombre_eq} sin líder asignado.'
        )
        if lider_nuevo and _notificar(
            lider_nuevo.id,
            f'{actor.nombre} te asignó como líder del equipo ejecutor {nombre_eq}. Ya puedes programar a tu equipo.',
            'equipos', f'{prefijo}:nuevo:{lider_nuevo.id}', '/programacion/',
            enviados=enviados, excluir_id=actor.id,
        ):
            total += 1
        if lider_anterior and _notificar(
            lider_anterior.id,
            f'{actor.nombre} actualizó el liderazgo del equipo {nombre_eq}: ya no apareces como líder.',
            'equipos', f'{prefijo}:ant:{lider_anterior.id}', '/programacion/equipo',
            enviados=enviados, excluir_id=actor.id,
        ):
            total += 1
    elif evento == 'miembro_movido' and instructor:
        msg_general = f'{actor.nombre} movió a {instructor.nombre} de {nombre_ant} a {nombre_eq}.'
        if _notificar(
            instructor.id,
            f'{actor.nombre} actualizó tu equipo ejecutor: ahora perteneces a {nombre_eq}.',
            'equipos', f'{prefijo}:inst:{instructor.id}', '/programacion/equipo',
            enviados=enviados, excluir_id=actor.id,
        ):
            total += 1
    elif evento == 'ficha_movida' and ficha:
        msg_general = f'{actor.nombre} movió la ficha {ficha.codigo} de {nombre_ant} a {nombre_eq}.'
        if ficha.instructor_id and _notificar(
            ficha.instructor_id,
            f'{actor.nombre} asignó tu ficha {ficha.codigo} al equipo ejecutor {nombre_eq}.',
            'equipos', f'{prefijo}:resp:{ficha.instructor_id}', f'/instructor/fichas/{ficha.id}',
            ficha_id=ficha_id, enviados=enviados, excluir_id=actor.id,
        ):
            total += 1
    else:
        return 0

    for eq_obj, lider in _lideres_equipos((equipo_anterior, equipo)):
        if _notificar(
            lider.id, f'{msg_general} (Equipo {eq_obj.nombre}).', 'equipos',
            f'{prefijo}:lider:{lider.id}', '/programacion/',
            ficha_id=ficha_id, enviados=enviados, excluir_id=actor.id,
        ):
            total += 1
    for coord in usuarios_coordinacion_activos(excluir_id=actor.id):
        if _notificar(
            coord.id, msg_general, 'equipos',
            f'{prefijo}:coord:{coord.id}', '/programacion/equipos/',
            ficha_id=ficha_id, enviados=enviados, excluir_id=actor.id,
        ):
            total += 1
    return total


def capturar_estados_horas(
    instructores: Iterable[Instructor | None],
    rango_inicio: date,
    rango_fin: date,
) -> dict[tuple[int, str], str]:
    """Registra el estado horario previo por (instructor, periodo) para detectar caídas."""
    from app.models.instructor import VINCULACION_CONTRATISTA, VINCULACION_PLANTA
    from app.services.programacion_consultas import asignaciones_en_rango
    from app.services.programacion_horas import evaluar_balance_instructor, periodos_afectados_por_rango

    estados: dict[tuple[int, str], str] = {}
    clasificados = [
        inst for inst in {i.id: i for i in instructores if i and i.activo}.values()
        if inst.tipo_vinculacion in (VINCULACION_PLANTA, VINCULACION_CONTRATISTA)
    ]
    if not clasificados:
        return estados
    for inst in clasificados:
        periodos = periodos_afectados_por_rango(inst, rango_inicio, rango_fin)
        if not periodos:
            continue
        asigs = asignaciones_en_rango([inst.id], periodos[0][0], periodos[-1][1])
        for p_ini, p_fin in periodos:
            ev = evaluar_balance_instructor(inst, asigs, p_ini, p_fin)
            estados[(inst.id, ev['periodo_clave'])] = ev['estado']
    return estados


def _debe_notificar_balance(
    ev: dict,
    *,
    accion: str,
    previo: str | None,
) -> bool:
    if not ev['tiene_alerta']:
        return False
    if ev['es_exceso']:
        return True
    if accion in ('editar', 'eliminar', 'liberar_tramo', 'reemplazar'):
        return True
    return previo == 'cumple'


def notificar_desbalance_horas(
    actor: Instructor,
    instructores: Iterable[Instructor | None],
    rango_inicio: date,
    rango_fin: date,
    *,
    accion: str,
    ficha: Ficha | None = None,
    estados_previos: dict[tuple[int, str], str] | None = None,
) -> int:
    """Emite alertas in-app deduplicadas con norma legal a coordinación y líder del equipo."""
    from app.models.instructor import VINCULACION_CONTRATISTA, VINCULACION_PLANTA
    from app.services.programacion_consultas import asignaciones_en_rango
    from app.services.programacion_horas import evaluar_balance_instructor, periodos_afectados_por_rango

    clasificados = [
        inst for inst in {i.id: i for i in instructores if i and i.activo}.values()
        if inst.tipo_vinculacion in (VINCULACION_PLANTA, VINCULACION_CONTRATISTA)
    ]
    if not clasificados:
        return 0
    previos = estados_previos or {}
    ficha_id = ficha.id if ficha else None
    coordinadores = usuarios_coordinacion_activos(excluir_id=actor.id)
    total = 0

    for inst in clasificados:
        periodos = periodos_afectados_por_rango(inst, rango_inicio, rango_fin)
        if not periodos:
            continue
        asigs = asignaciones_en_rango([inst.id], periodos[0][0], periodos[-1][1])
        lider = _lider_activo(inst.equipo)
        for p_ini, p_fin in periodos:
            ev = evaluar_balance_instructor(inst, asigs, p_ini, p_fin)
            if not _debe_notificar_balance(ev, accion=accion, previo=previos.get((inst.id, ev['periodo_clave']))):
                continue
            url_destino = (
                f"/programacion/?vista=semana&perspectiva=equipos&fecha={p_ini.isoformat()}"
                if inst.es_planta else
                f"/programacion/?vista=mes&perspectiva=general&fecha={p_ini.isoformat()}"
            )
            mensaje = (
                f"Alerta de horas ({ev['etiqueta']}): {inst.nombre} ({ev['vinculacion_etiqueta']}) · "
                f"{ev['periodo_texto']} — {ev['mensaje']} Norma: {ev['norma_corta']}."
            )
            enviados: set[int] = set()
            for coord in coordinadores:
                clave = f"prog-horas:{inst.id}:{ev['periodo_clave']}:{ev['estado']}:coord:{coord.id}"
                if _notificar(
                    coord.id, mensaje, 'programacion', clave, url_destino,
                    ficha_id=ficha_id, enviados=enviados, excluir_id=actor.id,
                ):
                    total += 1
            if lider:
                clave = f"prog-horas:{inst.id}:{ev['periodo_clave']}:{ev['estado']}:lider:{lider.id}"
                if _notificar(
                    lider.id, mensaje, 'programacion', clave, url_destino,
                    ficha_id=ficha_id, enviados=enviados, excluir_id=actor.id,
                ):
                    total += 1
    return total

