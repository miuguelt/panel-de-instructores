"""Gestión del ciclo de vida de actas: creación, edición, adjuntos y aprobación."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from app import db
from app.helpers import utc_now
from app.models.acta import (
    ActaFicha,
    ESTADO_ACTA_APROBADA,
    ESTADO_ACTA_BORRADOR,
    TIPO_ACTA_AVANCE,
    TIPO_ACTA_CIERRE,
    TIPO_ACTA_INICIO,
    TIPOS_ACTA,
)
from app.services.actas_ciclo_adjuntos import (
    EXTENSIONES_IMAGEN_ACTA,
    _guardar_imagen_acta,
    _normalizar_asistentes,
    _normalizar_compromisos,
    actualizar_adjuntos_acta,
    resolver_imagen_acta,
)
from app.services.actas_datos import construir_borrador_prellenado, siguiente_numero_acta
from app.services.actas_docx import generar_docx_acta
from app.services.archivos import (
    ArchivoService,
    TiposCarpeta,
    resolver_archivo_subido,
)


class ErrorCicloActa(ValueError):
    """Error controlado en reglas de ciclo de vida de un acta."""


def _validar_tipo(tipo: str) -> str:
    if tipo not in TIPOS_ACTA:
        raise ErrorCicloActa('El tipo de acta solicitado no es válido.')
    return tipo


def _fecha_desde_texto(valor: str | date | None, defecto: date) -> date:
    if isinstance(valor, date) and not isinstance(valor, datetime):
        return valor
    texto = str(valor or '').strip()
    for fmt in ('%Y-%m-%d', '%d/%m/%Y'):
        try:
            return datetime.strptime(texto, fmt).date()
        except ValueError:
            continue
    return defecto


def crear_borrador_acta(
    ficha,
    usuario,
    tipo: str,
    corte_id: int | None = None,
    datos_reunion: dict[str, Any] | None = None,
) -> ActaFicha:
    """Crea y persiste un nuevo borrador de acta prellenado con datos de la ficha."""
    tipo = _validar_tipo(tipo)

    if tipo in (TIPO_ACTA_INICIO, TIPO_ACTA_CIERRE):
        borrador_existente = (
            ActaFicha.query
            .filter_by(ficha_id=ficha.id, tipo=tipo, estado=ESTADO_ACTA_BORRADOR, es_vigente=True)
            .first()
        )
        if borrador_existente:
            return borrador_existente

    version_anterior = (
        ActaFicha.query
        .filter_by(ficha_id=ficha.id, tipo=tipo)
        .order_by(ActaFicha.version.desc())
        .first()
    )
    nueva_version = (version_anterior.version + 1) if (version_anterior and tipo != TIPO_ACTA_AVANCE) else 1

    base = construir_borrador_prellenado(ficha, tipo, corte_id=corte_id, datos_reunion=datos_reunion)
    acta = ActaFicha(
        ficha_id=ficha.id,
        corte_id=base.get('corte_id'),
        creado_por_id=usuario.id,
        tipo=tipo,
        version=nueva_version,
        es_vigente=True,
        estado=ESTADO_ACTA_BORRADOR,
        numero_acta=base['numero_acta'],
        titulo_reunion=base['titulo_reunion'],
        ciudad=base['ciudad'],
        fecha_reunion=base['fecha_reunion'],
        hora_inicio=base['hora_inicio'],
        hora_fin=base['hora_fin'],
        lugar_enlace=base['lugar_enlace'],
        direccion_regional_centro=base['direccion_regional_centro'],
        agenda=base['agenda'],
        objetivos=base['objetivos'],
        desarrollo=base['desarrollo'],
        conclusiones=base['conclusiones'],
        anexos_texto=base['anexos_texto'],
        datos_especificos_json=base['datos_especificos'],
    )
    db.session.add(acta)
    db.session.commit()
    return acta


def actualizar_borrador_acta(acta: ActaFicha, form_data: dict[str, Any], files_map=None) -> ActaFicha:
    """Actualiza un borrador de acta con datos editados, firmas e imágenes anexas."""
    if acta.esta_aprobada:
        raise ErrorCicloActa('El acta ya fue aprobada y no puede modificarse. Crea una nueva versión si requieres ajustes.')

    files_map = files_map or {}
    acta.numero_acta = str(form_data.get('numero_acta') or acta.numero_acta).strip()[:30] or acta.numero_acta
    acta.titulo_reunion = str(form_data.get('titulo_reunion') or acta.titulo_reunion).strip()[:300]
    acta.ciudad = str(form_data.get('ciudad') or acta.ciudad).strip()[:120]
    acta.fecha_reunion = _fecha_desde_texto(form_data.get('fecha_reunion'), acta.fecha_reunion)
    acta.hora_inicio = str(form_data.get('hora_inicio') or acta.hora_inicio).strip()[:20]
    acta.hora_fin = str(form_data.get('hora_fin') or acta.hora_fin).strip()[:20]
    acta.lugar_enlace = str(form_data.get('lugar_enlace') or '').strip()[:255]
    acta.direccion_regional_centro = str(
        form_data.get('direccion_regional_centro') or acta.direccion_regional_centro
    ).strip()[:255]
    acta.agenda = str(form_data.get('agenda') or '').strip()
    acta.objetivos = str(form_data.get('objetivos') or '').strip()
    acta.desarrollo = str(form_data.get('desarrollo') or '').strip()
    acta.conclusiones = str(form_data.get('conclusiones') or '').strip()
    acta.anexos_texto = str(form_data.get('anexos_texto') or '').strip()

    datos = dict(acta.datos_dict)
    for clave in (
        'codigo_proyecto',
        'modalidad',
        'materiales_disponibles',
        'ambientes_equipos',
        'perfil_instructores',
        'periodo_label',
    ):
        if clave in form_data:
            datos[clave] = str(form_data.get(clave) or '').strip()

    actualizar_adjuntos_acta(
        datos,
        acta.compromisos,
        acta.asistentes,
        acta.anexos_imagenes,
        form_data,
        files_map,
        acta.ficha_id,
    )
    acta.datos_especificos_json = datos
    db.session.commit()
    return acta


def nombre_descarga_acta(acta: ActaFicha) -> str:
    codigo_ficha = acta.ficha.codigo if acta.ficha else acta.ficha_id
    return f'GOR-F-084_Acta_{acta.tipo.capitalize()}_Ficha_{codigo_ficha}_No{acta.numero_acta}_v{acta.version}.docx'


def aprobar_acta(acta: ActaFicha, usuario) -> ActaFicha:
    """Genera el DOCX oficial GOR-F-084 V02, lo guarda en disco y aprueba el acta."""
    if acta.esta_aprobada:
        raise ErrorCicloActa('Esta acta ya se encuentra aprobada.')

    contenido_docx, sha256 = generar_docx_acta(
        acta,
        resolver_ruta_imagen=resolver_imagen_acta,
    )
    nombre_legible = nombre_descarga_acta(acta)
    guardado = ArchivoService.guardar_bytes(
        contenido_docx,
        nombre_archivo_original=nombre_legible,
        carpeta=TiposCarpeta.ACTAS,
        subcarpeta=f'ficha_{acta.ficha_id}',
        prefijo_extra=f'acta_{acta.tipo}_v{acta.version}',
    )

    if acta.tipo in (TIPO_ACTA_INICIO, TIPO_ACTA_CIERRE):
        previas = (
            ActaFicha.query
            .filter_by(ficha_id=acta.ficha_id, tipo=acta.tipo, es_vigente=True)
            .filter(ActaFicha.id != acta.id)
            .all()
        )
        for previa in previas:
            previa.es_vigente = False

    datos = dict(acta.datos_dict)
    datos['docx_layout_version'] = DOCX_LAYOUT_VERSION_ACTUAL
    acta.datos_especificos_json = datos
    acta.estado = ESTADO_ACTA_APROBADA
    acta.es_vigente = True
    acta.aprobado_por_id = usuario.id
    acta.aprobada_en = utc_now()
    acta.archivo_docx_ruta = guardado.url
    acta.archivo_docx_nombre = nombre_legible
    acta.archivo_docx_hash = sha256
    db.session.commit()
    return acta


def asegurar_docx_aprobado_actualizado(acta: ActaFicha) -> bool:
    """Regenera el archivo .docx oficial de un acta aprobada si usa una maquetación anterior o falta en disco."""
    if not acta.esta_aprobada:
        return False
    datos_act = dict(acta.datos_dict)
    version_layout = int(datos_act.get('docx_layout_version') or 1)
    archivo_ok = False
    if acta.archivo_docx_ruta:
        try:
            resolver_archivo_subido(acta.archivo_docx_ruta)
            archivo_ok = True
        except FileNotFoundError:
            archivo_ok = False
    if version_layout >= DOCX_LAYOUT_VERSION_ACTUAL and archivo_ok:
        return False

    contenido_docx, sha256 = generar_docx_acta(
        acta,
        resolver_ruta_imagen=resolver_imagen_acta,
    )
    nombre_legible = nombre_descarga_acta(acta)
    guardado = ArchivoService.guardar_bytes(
        contenido_docx,
        nombre_archivo_original=nombre_legible,
        carpeta=TiposCarpeta.ACTAS,
        subcarpeta=f'ficha_{acta.ficha_id}',
        prefijo_extra=f'acta_{acta.tipo}_v{acta.version}',
    )
    datos_act['docx_layout_version'] = DOCX_LAYOUT_VERSION_ACTUAL
    acta.datos_especificos_json = datos_act
    acta.archivo_docx_ruta = guardado.url
    acta.archivo_docx_nombre = nombre_legible
    acta.archivo_docx_hash = sha256
    db.session.commit()
    return True


def crear_nueva_version_acta(acta_origen: ActaFicha, usuario) -> ActaFicha:
    """Crea un borrador editable clonando el contenido de un acta aprobada."""
    if not acta_origen.esta_aprobada:
        raise ErrorCicloActa('Solo puedes crear una nueva versión a partir de un acta aprobada.')

    max_ver = (
        db.session.query(db.func.max(ActaFicha.version))
        .filter_by(ficha_id=acta_origen.ficha_id, tipo=acta_origen.tipo)
        .scalar()
        or acta_origen.version
    )
    nueva = ActaFicha(
        ficha_id=acta_origen.ficha_id,
        corte_id=acta_origen.corte_id,
        creado_por_id=usuario.id,
        tipo=acta_origen.tipo,
        version=max_ver + 1,
        es_vigente=True,
        estado=ESTADO_ACTA_BORRADOR,
        numero_acta=(
            siguiente_numero_acta(acta_origen.ficha_id)
            if acta_origen.tipo == TIPO_ACTA_AVANCE
            else acta_origen.numero_acta
        ),
        titulo_reunion=acta_origen.titulo_reunion,
        ciudad=acta_origen.ciudad,
        fecha_reunion=acta_origen.fecha_reunion,
        hora_inicio=acta_origen.hora_inicio,
        hora_fin=acta_origen.hora_fin,
        lugar_enlace=acta_origen.lugar_enlace,
        direccion_regional_centro=acta_origen.direccion_regional_centro,
        agenda=acta_origen.agenda,
        objetivos=acta_origen.objetivos,
        desarrollo=acta_origen.desarrollo,
        conclusiones=acta_origen.conclusiones,
        anexos_texto=acta_origen.anexos_texto,
        datos_especificos_json=dict(acta_origen.datos_dict),
    )
    db.session.add(nueva)
    db.session.commit()
    return nueva


def eliminar_borrador_acta(acta: ActaFicha) -> None:
    """Elimina un borrador aún no aprobado."""
    if acta.esta_aprobada:
        raise ErrorCicloActa('No es posible eliminar un acta ya aprobada.')
    db.session.delete(acta)
    db.session.commit()


MODELO_PLANTILLA_ACTUAL = 4
DOCX_LAYOUT_VERSION_ACTUAL = 3


def regenerar_borrador_acta(acta: ActaFicha, *, forzar: bool = True) -> bool:
    """Actualiza un borrador con la plantilla de alta calidad v3 y datos actuales de la ficha."""
    if acta.esta_aprobada:
        return False
    datos_act = dict(acta.datos_dict)
    if not forzar and int(datos_act.get('plantilla_modelo_version') or 1) >= MODELO_PLANTILLA_ACTUAL:
        return False

    datos_reunion = {
        'fecha_reunion': acta.fecha_reunion,
        'hora_inicio': acta.hora_inicio,
        'hora_fin': acta.hora_fin,
        'lugar_enlace': acta.lugar_enlace,
        'modalidad': datos_act.get('modalidad') or 'Presencial',
        'codigo_proyecto': datos_act.get('codigo_proyecto') or '',
        'materiales_disponibles': datos_act.get('materiales_disponibles') or '',
        'ambientes_equipos': datos_act.get('ambientes_equipos') or '',
    }
    base = construir_borrador_prellenado(
        acta.ficha,
        acta.tipo,
        corte_id=acta.corte_id,
        hoy=acta.fecha_reunion,
        datos_reunion=datos_reunion,
    )
    acta.titulo_reunion = base['titulo_reunion']
    acta.agenda = base['agenda']
    acta.objetivos = base['objetivos']
    acta.desarrollo = base['desarrollo']
    acta.conclusiones = base['conclusiones']
    acta.anexos_texto = base['anexos_texto']

    nuevos_datos = dict(base['datos_especificos'])
    if datos_act.get('asistentes'):
        nuevos_datos['asistentes'] = datos_act['asistentes']
    if datos_act.get('anexos_imagenes'):
        nuevos_datos['anexos_imagenes'] = datos_act['anexos_imagenes']
    if datos_act.get('perfil_instructores'):
        nuevos_datos['perfil_instructores'] = datos_act['perfil_instructores']
    nuevos_datos['plantilla_modelo_version'] = MODELO_PLANTILLA_ACTUAL
    nuevos_datos['docx_layout_version'] = DOCX_LAYOUT_VERSION_ACTUAL

    acta.datos_especificos_json = nuevos_datos
    db.session.commit()
    return True
