"""Gestión del ciclo de vida de actas: creación, edición, adjuntos y aprobación."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

from flask import current_app
from werkzeug.datastructures import FileStorage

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
from app.services.actas_datos import construir_borrador_prellenado, siguiente_numero_acta
from app.services.actas_docx import generar_docx_acta
from app.services.archivos import (
    ArchivoService,
    ErrorArchivo,
    TiposCarpeta,
    resolver_archivo_subido,
)

EXTENSIONES_IMAGEN_ACTA = {'png', 'jpg', 'jpeg'}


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


def _guardar_imagen_acta(archivo: FileStorage, ficha_id: int, subgrupo: str) -> dict[str, str]:
    """Valida que el adjunto sea PNG/JPG y lo guarda en UPLOAD_FOLDER/actas/."""
    ext = ArchivoService.validar_extension(archivo)
    if ext not in EXTENSIONES_IMAGEN_ACTA:
        raise ErrorArchivo('Solo se permiten imágenes PNG o JPG para firmas y capturas.')
    res = ArchivoService.guardar(
        archivo=archivo,
        carpeta=TiposCarpeta.ACTAS,
        subcarpeta=f'ficha_{ficha_id}/{subgrupo}',
        check_mime=True,
        check_magic=True,
    )
    return {'ruta': res.url, 'nombre_original': res.nombre_original}


def _normalizar_compromisos(raw_items: list[dict], existentes: list[dict], files_map, ficha_id: int) -> list[dict]:
    resultado = []
    for idx, item in enumerate(raw_items):
        actividad = str(item.get('actividad') or '').strip()
        fecha = str(item.get('fecha') or '').strip()
        responsable = str(item.get('responsable') or '').strip()
        firma_texto = str(item.get('firma_texto') or '').strip()
        ruta_actual = str(item.get('firma_imagen_ruta') or '').strip()
        if not ruta_actual and idx < len(existentes):
            ruta_actual = str(existentes[idx].get('firma_imagen_ruta') or '').strip()

        if item.get('eliminar_firma'):
            ruta_actual = ''

        archivo = files_map.get(f'compromiso_firma_{idx}')
        if archivo and getattr(archivo, 'filename', ''):
            guardado = _guardar_imagen_acta(archivo, ficha_id, 'firmas')
            ruta_actual = guardado['ruta']

        if not any((actividad, fecha, responsable, firma_texto, ruta_actual)):
            continue
        resultado.append({
            'actividad': actividad,
            'fecha': fecha,
            'responsable': responsable,
            'firma_texto': firma_texto,
            'firma_imagen_ruta': ruta_actual,
        })
    return resultado


def _normalizar_asistentes(raw_items: list[dict], existentes: list[dict], files_map, ficha_id: int) -> list[dict]:
    resultado = []
    for idx, item in enumerate(raw_items):
        nombre = str(item.get('nombre') or '').strip()
        dependencia = str(item.get('dependencia') or '').strip()
        aprueba = str(item.get('aprueba') or '').strip()
        observacion = str(item.get('observacion') or '').strip()
        firma_texto = str(item.get('firma_texto') or '').strip()
        ruta_actual = str(item.get('firma_imagen_ruta') or '').strip()
        if not ruta_actual and idx < len(existentes):
            ruta_actual = str(existentes[idx].get('firma_imagen_ruta') or '').strip()

        if item.get('eliminar_firma'):
            ruta_actual = ''

        archivo = files_map.get(f'asistente_firma_{idx}')
        if archivo and getattr(archivo, 'filename', ''):
            guardado = _guardar_imagen_acta(archivo, ficha_id, 'firmas')
            ruta_actual = guardado['ruta']

        if not any((nombre, dependencia, aprueba, observacion, firma_texto, ruta_actual)):
            continue
        resultado.append({
            'nombre': nombre,
            'dependencia': dependencia,
            'aprueba': aprueba,
            'observacion': observacion,
            'firma_texto': firma_texto,
            'firma_imagen_ruta': ruta_actual,
        })
    return resultado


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

    try:
        comp_raw = json.loads(form_data.get('compromisos_json') or '[]')
    except (ValueError, TypeError):
        comp_raw = acta.compromisos
    try:
        asist_raw = json.loads(form_data.get('asistentes_json') or '[]')
    except (ValueError, TypeError):
        asist_raw = acta.asistentes
    try:
        anexos_exist_raw = json.loads(form_data.get('anexos_imagenes_json') or '[]')
    except (ValueError, TypeError):
        anexos_exist_raw = acta.anexos_imagenes

    datos['compromisos'] = _normalizar_compromisos(
        comp_raw if isinstance(comp_raw, list) else [],
        acta.compromisos,
        files_map,
        acta.ficha_id,
    )
    datos['asistentes'] = _normalizar_asistentes(
        asist_raw if isinstance(asist_raw, list) else [],
        acta.asistentes,
        files_map,
        acta.ficha_id,
    )

    anexos_imagenes = [
        {
            'titulo': str(a.get('titulo') or '').strip(),
            'ruta': str(a.get('ruta') or '').strip(),
            'nombre_original': str(a.get('nombre_original') or '').strip(),
        }
        for a in (anexos_exist_raw if isinstance(anexos_exist_raw, list) else [])
        if str(a.get('ruta') or '').strip() and not a.get('eliminar')
    ]

    if hasattr(files_map, 'getlist'):
        nuevos_anexos = files_map.getlist('nuevos_anexos_imagen')
        titulos_nuevos = form_data.getlist('nuevo_anexo_titulo') if hasattr(form_data, 'getlist') else []
    else:
        nuevos_anexos = []
        titulos_nuevos = []

    for idx, archivo in enumerate(nuevos_anexos):
        if not archivo or not getattr(archivo, 'filename', ''):
            continue
        guardado = _guardar_imagen_acta(archivo, acta.ficha_id, 'anexos')
        titulo = (titulos_nuevos[idx] if idx < len(titulos_nuevos) else '').strip()
        anexos_imagenes.append({
            'titulo': titulo or guardado['nombre_original'],
            'ruta': guardado['ruta'],
            'nombre_original': guardado['nombre_original'],
        })

    datos['anexos_imagenes'] = anexos_imagenes
    acta.datos_especificos_json = datos
    db.session.commit()
    return acta


def resolver_imagen_acta(ruta_relativa: str) -> Path | None:
    """Resuelve de forma segura una imagen de firma o anexo dentro de UPLOAD_FOLDER."""
    if not ruta_relativa:
        return None
    try:
        raiz, relativa, _ = resolver_archivo_subido(ruta_relativa)
        return Path(raiz) / relativa
    except FileNotFoundError:
        return None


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

    acta.estado = ESTADO_ACTA_APROBADA
    acta.es_vigente = True
    acta.aprobado_por_id = usuario.id
    acta.aprobada_en = utc_now()
    acta.archivo_docx_ruta = guardado.url
    acta.archivo_docx_nombre = nombre_legible
    acta.archivo_docx_hash = sha256
    db.session.commit()
    return acta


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
