"""Servicio agregador del tablero inicial de coordinación académica."""

from __future__ import annotations
from app.helpers import fecha_hoy_colombia

from datetime import date
from typing import Any

from app.models.equipo import EquipoEjecutor
from app.models.ficha import Ficha
from app.models.instructor import Instructor
from app.routes.programacion_soporte import rango_de_vista
from app.services import programacion_instructores as pi
from app.services.comite_coordinacion import indicadores as indicadores_comite
from app.services.comite_productiva import analizar_fichas_terminadas, resumir_remisiones
from app.services.programacion_historial import (
    contar_cambios_pendientes,
    listar_cambios_programacion,
)
from app.services.programacion_perspectivas import (
    construir_perspectiva_programas,
    semanas_del_mes,
)


def construir_tablero_coordinacion(
    usuario: Instructor,
    hoy: date | None = None,
    *,
    filtros: dict[str, Any] | None = None,
    ver_todo: bool = False,
) -> dict[str, Any]:
    """Consolida KPIs y pendientes accionables de programación, equipos, comité y cierres."""
    from app.services.permisos import fichas_en_alcance

    hoy = hoy or fecha_hoy_colombia()
    sem_desde, sem_hasta, _, _ = rango_de_vista('semana', hoy)
    mes_desde, mes_hasta, _, _ = rango_de_vista('mes', hoy)

    instructores_sem, _ = pi.instructores_visibles(usuario, sem_desde, sem_hasta)
    filas_sem = pi.ocupacion(instructores_sem, sem_desde, sem_hasta)
    resumen_sem = pi.resumen(filas_sem)

    fichas_todas = fichas_en_alcance(usuario, ver_todo=ver_todo, filtros=filtros)
    dias_mes = pi.dias_del_rango(mes_desde, mes_hasta)
    semanas_mes = semanas_del_mes(mes_desde, mes_hasta, dias_mes)
    perspectiva_prog = construir_perspectiva_programas(fichas_todas, mes_desde, mes_hasta, semanas_mes)

    equipos_activos = EquipoEjecutor.query.filter_by(activo=True).order_by(EquipoEjecutor.nombre).all()
    equipos_sin_lider = [e for e in equipos_activos if not e.lider_id]
    instructores_sin_equipo = Instructor.query.filter(
        Instructor.activo.is_(True),
        Instructor.rol != 'coordinacion',
        Instructor.equipo_id.is_(None),
    ).count()
    fichas_sin_equipo = sum(1 for f in fichas_todas if not f.equipo_id)

    certificar = resumir_remisiones(analizar_fichas_terminadas(fichas_todas, hoy))

    from app.models.ambiente import NovedadAmbiente
    from app.services.ambientes_horarios import construir_vista_hoy
    from app.services.control_jornada import construir_control_jornada

    vista_amb_hoy = construir_vista_hoy(hoy)
    jornada_hoy = construir_control_jornada(usuario, hoy)
    novedades_abiertas = NovedadAmbiente.query.filter(NovedadAmbiente.estado != 'resuelta').count()

    return {
        'hoy': hoy,
        'semana_desde': sem_desde,
        'semana_hasta': sem_hasta,
        'programacion': {
            **resumen_sem,
            **pi.resumen_horas(filas_sem),
            'fichas_sin_cobertura': perspectiva_prog['fichas_sin_cobertura'],
            'fichas_total': perspectiva_prog['fichas_total'],
            'alertas_fichas': perspectiva_prog['alertas_fichas'][:6],
            'alertas_horas': pi.alertas_horas(filas_sem),
            'instructores_sin_vinculacion': pi.instructores_sin_vinculacion(filas_sem),
        },
        'ambientes': {
            **vista_amb_hoy['resumen'],
            'novedades_abiertas': novedades_abiertas,
        },
        'control_jornada': jornada_hoy['resumen'],
        'cambios_pendientes': listar_cambios_programacion(usuario, solo_pendientes=True, limite=8),
        'total_cambios_pendientes': contar_cambios_pendientes(usuario),
        'equipos': {
            'total_activos': len(equipos_activos),
            'sin_lider': equipos_sin_lider,
            'instructores_sin_equipo': instructores_sin_equipo,
            'fichas_sin_equipo': fichas_sin_equipo,
        },
        'comite': indicadores_comite(hoy),
        'certificar': certificar,
        'total_fichas': len(fichas_todas),
    }
