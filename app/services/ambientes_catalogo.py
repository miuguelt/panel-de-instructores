"""Catálogo de ambientes, alta en lote, asignación habitual a fichas, aforo y novedades."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import joinedload

from app import db
from app.helpers import utc_now, fecha_hoy_colombia
from app.models.ambiente import (
    CATEGORIAS_NOVEDAD_AMBIENTE,
    ESTADOS_AMBIENTE,
    ESTADOS_NOVEDAD_AMBIENTE,
    SEVERIDADES_NOVEDAD,
    TIPOS_AMBIENTE,
    Ambiente,
    NovedadAmbiente,
    ReservaAmbiente,
)
from app.models.aprendiz import Aprendiz, ESTADOS_LLAMADO_LISTA
from app.models.ficha import Ficha
from app.models.programacion import AsignacionProgramacion
from app.services.ambientes_notificaciones import (
    notificar_mantenimiento_ambiente,
    notificar_novedad_ambiente,
)
from app.services.permisos import puede_asignar_ambiente_ficha


class ErrorAmbiente(ValueError):
    """Error de validación o permisos en la gestión de ambientes."""

    def __init__(self, mensaje: str, codigo: str = 'validacion', detalle: dict[str, Any] | None = None):
        super().__init__(mensaje)
        self.codigo = codigo
        self.detalle = detalle


def _limpiar_texto(valor: Any, limite: int) -> str:
    return ' '.join(str(valor or '').split())[:limite]


def _parsear_capacidad(valor: Any) -> int | None:
    texto = str(valor or '').strip()
    if not texto:
        return None
    try:
        capacidad = int(texto)
    except ValueError as exc:
        raise ErrorAmbiente('La capacidad debe ser un número entero positivo.') from exc
    if capacidad <= 0 or capacidad > 2000:
        raise ErrorAmbiente('La capacidad debe estar entre 1 y 2000 aprendices.')
    return capacidad


def sedes_registradas() -> list[str]:
    """Devuelve la lista ordenada de sedes con al menos un ambiente."""
    filas = (
        db.session.query(Ambiente.sede)
        .filter(Ambiente.sede.isnot(None), Ambiente.sede != '')
        .distinct()
        .order_by(Ambiente.sede)
        .all()
    )
    return [fila[0] for fila in filas if fila[0]]


def listar_ambientes(
    *,
    sede: str | None = None,
    tipo: str | None = None,
    estado: str | None = None,
    capacidad_min: int | None = None,
    incluir_inactivos: bool = True,
) -> list[Ambiente]:
    """Consulta el catálogo de ambientes con filtros opcionales."""
    consulta = Ambiente.query
    if not incluir_inactivos:
        consulta = consulta.filter(Ambiente.estado != 'inactivo')
    if sede:
        consulta = consulta.filter(Ambiente.sede == sede)
    if tipo and tipo in TIPOS_AMBIENTE:
        consulta = consulta.filter(Ambiente.tipo == tipo)
    if estado and estado in ESTADOS_AMBIENTE:
        consulta = consulta.filter(Ambiente.estado == estado)
    if capacidad_min and capacidad_min > 0:
        consulta = consulta.filter(
            Ambiente.capacidad.isnot(None),
            Ambiente.capacidad >= capacidad_min,
        )
    return consulta.order_by(
        Ambiente.sede.asc(),
        Ambiente.bloque.asc(),
        Ambiente.nombre.asc(),
        Ambiente.id.asc(),
    ).all()


def _existe_nombre_en_sede(nombre: str, sede: str | None, excluir_id: int | None = None) -> bool:
    sede_norm = (sede or '').strip().lower()
    consulta = Ambiente.query.filter(
        func.lower(Ambiente.nombre) == nombre.lower(),
        func.coalesce(func.lower(Ambiente.sede), '') == sede_norm,
    )
    if excluir_id:
        consulta = consulta.filter(Ambiente.id != excluir_id)
    return consulta.first() is not None


def validar_datos_ambiente(datos: dict[str, Any], excluir_id: int | None = None) -> dict[str, Any]:
    """Valida y normaliza los campos de creación o edición de un ambiente."""
    nombre = _limpiar_texto(datos.get('nombre'), 120)
    if not nombre:
        raise ErrorAmbiente('Escribe el nombre del ambiente de formación.')
    codigo = _limpiar_texto(datos.get('codigo'), 40) or None
    sede = _limpiar_texto(datos.get('sede'), 120) or None
    bloque = _limpiar_texto(datos.get('bloque'), 80) or None
    piso = _limpiar_texto(datos.get('piso'), 40) or None
    tipo = (datos.get('tipo') or 'aula').strip()
    if tipo not in TIPOS_AMBIENTE:
        raise ErrorAmbiente('Selecciona un tipo de ambiente válido.')
    estado = (datos.get('estado') or 'disponible').strip()
    if estado not in ESTADOS_AMBIENTE:
        raise ErrorAmbiente('Selecciona un estado operativo válido.')
    capacidad = _parsear_capacidad(datos.get('capacidad'))
    dotacion = _limpiar_texto(datos.get('dotacion'), 300) or None
    observaciones = _limpiar_texto(datos.get('observaciones'), 400) or None

    if _existe_nombre_en_sede(nombre, sede, excluir_id=excluir_id):
        detalle_sede = f' en la sede «{sede}»' if sede else ''
        raise ErrorAmbiente(f'Ya existe un ambiente llamado «{nombre}»{detalle_sede}.', codigo='duplicado')

    return {
        'codigo': codigo,
        'nombre': nombre,
        'sede': sede,
        'bloque': bloque,
        'piso': piso,
        'tipo': tipo,
        'capacidad': capacidad,
        'dotacion': dotacion,
        'estado': estado,
        'observaciones': observaciones,
    }


def afectaciones_de_ambiente(ambiente_id: int, desde: date | None = None) -> tuple[list[AsignacionProgramacion], list[ReservaAmbiente]]:
    """Lista asignaciones y reservas activas afectadas desde una fecha dada."""
    fecha_ref = desde or fecha_hoy_colombia()
    asignaciones = (
        AsignacionProgramacion.query.options(
            joinedload(AsignacionProgramacion.ficha).joinedload(Ficha.equipo),
            joinedload(AsignacionProgramacion.instructor),
        )
        .join(Ficha, AsignacionProgramacion.ficha_id == Ficha.id)
        .filter(
            AsignacionProgramacion.fecha_fin >= fecha_ref,
            db.or_(
                AsignacionProgramacion.ambiente_id == ambiente_id,
                db.and_(
                    AsignacionProgramacion.ambiente_id.is_(None),
                    Ficha.ambiente_id == ambiente_id,
                ),
            ),
        )
        .order_by(AsignacionProgramacion.fecha_inicio.asc())
        .all()
    )
    reservas = (
        ReservaAmbiente.query.options(
            joinedload(ReservaAmbiente.solicitante),
            joinedload(ReservaAmbiente.ficha),
        )
        .filter(
            ReservaAmbiente.ambiente_id == ambiente_id,
            ReservaAmbiente.estado == 'activa',
            ReservaAmbiente.fecha >= fecha_ref,
        )
        .order_by(ReservaAmbiente.fecha.asc())
        .all()
    )
    return asignaciones, reservas


def guardar_ambiente(
    datos: dict[str, Any],
    usuario,
    ambiente: Ambiente | None = None,
) -> tuple[Ambiente, dict[str, int]]:
    """Crea o actualiza un ambiente y alerta si pasa a mantenimiento o inactivo con uso activo."""
    limpio = validar_datos_ambiente(datos, excluir_id=ambiente.id if ambiente else None)
    estado_anterior = ambiente.estado if ambiente else None
    if ambiente is None:
        ambiente = Ambiente(creado_por_id=getattr(usuario, 'id', None))
        db.session.add(ambiente)
    for campo, valor in limpio.items():
        setattr(ambiente, campo, valor)
    db.session.flush()

    afectaciones = {'asignaciones': 0, 'reservas': 0}
    if estado_anterior != ambiente.estado and ambiente.estado in ('mantenimiento', 'inactivo'):
        asigs, reservas = afectaciones_de_ambiente(ambiente.id)
        afectaciones = {'asignaciones': len(asigs), 'reservas': len(reservas)}
        if asigs or reservas:
            notificar_mantenimiento_ambiente(usuario, ambiente, ambiente.estado, asigs, reservas)
    db.session.commit()
    return ambiente, afectaciones


def _extraer_items_lote(datos: dict[str, Any]) -> list[tuple[str | None, str]]:
    modo = (datos.get('modo_lote') or 'lista').strip()
    if modo == 'rango':
        prefijo = _limpiar_texto(datos.get('prefijo'), 80) or 'Ambiente '
        try:
            desde = int(str(datos.get('rango_desde') or '').strip())
            hasta = int(str(datos.get('rango_hasta') or '').strip())
        except ValueError as exc:
            raise ErrorAmbiente('Indica un rango numérico válido (inicio y fin).') from exc
        if hasta < desde or (hasta - desde + 1) > 100:
            raise ErrorAmbiente('El rango debe ir de menor a mayor y no superar 100 ambientes por lote.')
        return [(f'{prefijo}{n}'[:40], f'{prefijo}{n}'[:120]) for n in range(desde, hasta + 1)]

    texto = str(datos.get('lista_ambientes') or '')
    items: list[tuple[str | None, str]] = []
    for linea in texto.splitlines():
        cruda = linea.strip()
        if not cruda:
            continue
        if '|' in cruda:
            codigo, nombre = [p.strip() for p in cruda.split('|', 1)]
            items.append((codigo[:40] or None, _limpiar_texto(nombre, 120)))
        else:
            limpio = _limpiar_texto(cruda, 120)
            match_cod = re.match(r'^([A-Za-z0-9\-]+)\s*[-–]\s*(.+)$', limpio)
            if match_cod:
                items.append((match_cod.group(1)[:40], match_cod.group(2).strip()[:120]))
            else:
                items.append((None, limpio))
    if not items:
        raise ErrorAmbiente('Escribe al menos un ambiente (uno por línea) o usa el rango numérico.')
    if len(items) > 100:
        raise ErrorAmbiente('Puedes crear hasta 100 ambientes por lote.')
    return items


def crear_ambientes_en_lote(datos: dict[str, Any], usuario) -> dict[str, int]:
    """Crea múltiples ambientes compartiendo sede, bloque, piso, tipo, capacidad y dotación."""
    sede = _limpiar_texto(datos.get('sede'), 120) or None
    bloque = _limpiar_texto(datos.get('bloque'), 80) or None
    piso = _limpiar_texto(datos.get('piso'), 40) or None
    tipo = (datos.get('tipo') or 'aula').strip()
    if tipo not in TIPOS_AMBIENTE:
        raise ErrorAmbiente('Selecciona un tipo de ambiente válido.')
    capacidad = _parsear_capacidad(datos.get('capacidad'))
    dotacion = _limpiar_texto(datos.get('dotacion'), 300) or None
    items = _extraer_items_lote(datos)

    creados = 0
    omitidos = 0
    vistos: set[str] = set()
    for codigo, nombre in items:
        clave = nombre.lower()
        if not nombre or clave in vistos or _existe_nombre_en_sede(nombre, sede):
            omitidos += 1
            continue
        vistos.add(clave)
        db.session.add(Ambiente(
            codigo=codigo,
            nombre=nombre,
            sede=sede,
            bloque=bloque,
            piso=piso,
            tipo=tipo,
            capacidad=capacidad,
            dotacion=dotacion,
            estado='disponible',
            creado_por_id=getattr(usuario, 'id', None),
        ))
        creados += 1
    db.session.commit()
    return {'creados': creados, 'omitidos': omitidos}


def aprendices_activos_por_ficha(ficha_ids: list[int]) -> dict[int, int]:
    """Cuenta aprendices activos en formación para las fichas indicadas."""
    if not ficha_ids:
        return {}
    filas = (
        db.session.query(Aprendiz.ficha_id, func.count(Aprendiz.id))
        .filter(
            Aprendiz.ficha_id.in_(ficha_ids),
            Aprendiz.activo.is_(True),
            Aprendiz.estado.in_(ESTADOS_LLAMADO_LISTA),
        )
        .group_by(Aprendiz.ficha_id)
        .all()
    )
    return {int(fid): int(total) for fid, total in filas}


def evaluar_aforo(conteo_aprendices: int, ambiente: Ambiente | None) -> dict[str, Any]:
    """Compara aprendices activos contra la capacidad configurada del ambiente."""
    capacidad = ambiente.capacidad if ambiente else None
    excede = bool(capacidad is not None and conteo_aprendices > capacidad)
    diferencia = (conteo_aprendices - capacidad) if excede else 0
    mensaje = (
        f'Aforo excedido: {conteo_aprendices} aprendices activos para capacidad de {capacidad} (+{diferencia}).'
        if excede else ''
    )
    return {
        'excede': excede,
        'aprendices': conteo_aprendices,
        'capacidad': capacidad,
        'diferencia': diferencia,
        'mensaje': mensaje,
    }


def asignar_ambiente_a_ficha(
    ficha: Ficha,
    ambiente_id: Any,
    usuario,
) -> dict[str, Any]:
    """Asigna o retira el ambiente habitual de una ficha respetando permisos por rol y equipo."""
    if not puede_asignar_ambiente_ficha(ficha, usuario):
        raise ErrorAmbiente('No tienes permiso para asignar el ambiente de esta ficha.', codigo='permiso')
    ambiente = None
    valor = str(ambiente_id or '').strip()
    if valor:
        if not valor.isdigit():
            raise ErrorAmbiente('Selecciona un ambiente válido.')
        ambiente = db.session.get(Ambiente, int(valor))
        if ambiente is None or ambiente.estado == 'inactivo':
            raise ErrorAmbiente('El ambiente elegido no existe o está inactivo.')
    ficha.ambiente = ambiente
    ficha.ambiente_id = ambiente.id if ambiente else None
    db.session.commit()
    conteo = aprendices_activos_por_ficha([ficha.id]).get(ficha.id, 0)
    aforo = evaluar_aforo(conteo, ambiente)
    return {'ficha': ficha, 'ambiente': ambiente, 'aforo': aforo}


def reportar_novedad_ambiente(ambiente: Ambiente, datos: dict[str, Any], usuario) -> NovedadAmbiente:
    """Registra una falla o novedad de infraestructura y notifica a coordinación."""
    categoria = (datos.get('categoria') or 'equipos').strip()
    if categoria not in CATEGORIAS_NOVEDAD_AMBIENTE:
        raise ErrorAmbiente('Selecciona una categoría válida para la novedad.')
    severidad = (datos.get('severidad') or 'media').strip()
    if severidad not in SEVERIDADES_NOVEDAD:
        raise ErrorAmbiente('Selecciona una severidad válida.')
    descripcion = _limpiar_texto(datos.get('descripcion'), 500)
    if not descripcion:
        raise ErrorAmbiente('Describe brevemente la novedad presentada en el ambiente.')
    novedad = NovedadAmbiente(
        ambiente_id=ambiente.id,
        reportado_por_id=getattr(usuario, 'id', None),
        categoria=categoria,
        severidad=severidad,
        descripcion=descripcion,
        estado='abierta',
    )
    db.session.add(novedad)
    db.session.flush()
    notificar_novedad_ambiente(usuario, novedad, accion='reportada')
    db.session.commit()
    return novedad


def actualizar_novedad_ambiente(
    novedad: NovedadAmbiente,
    estado: str,
    resolucion: Any,
    usuario,
) -> NovedadAmbiente:
    """Actualiza el estado de atención o cierre de una novedad de ambiente."""
    estado_limpio = (estado or '').strip()
    if estado_limpio not in ESTADOS_NOVEDAD_AMBIENTE:
        raise ErrorAmbiente('Selecciona un estado válido para la novedad.')
    nota = _limpiar_texto(resolucion, 400) or None
    novedad.estado = estado_limpio
    if nota is not None:
        novedad.resolucion = nota
    if estado_limpio == 'resuelta':
        novedad.resuelto_por_id = getattr(usuario, 'id', None)
        novedad.resuelto_en = utc_now()
    else:
        novedad.resuelto_por_id = None
        novedad.resuelto_en = None
    db.session.flush()
    notificar_novedad_ambiente(usuario, novedad, accion='actualizada')
    db.session.commit()
    return novedad
