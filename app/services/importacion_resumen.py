"""Resúmenes legibles y modal de resultados de importación."""

import json

from sqlalchemy import func, or_

from app import db
from app.helpers import strip_document_id, utc_now
from app.models.aprendiz import Aprendiz, ESTADOS_LLAMADO_LISTA, ETIQUETAS_ESTADO
from app.models.instructor import Instructor
from app.models.juicio import JuicioEvaluativo
from app.services.importacion_texto import (
    _JUICIOS_PENDIENTES,
    _formatear_fecha_colombia,
    _texto,
)


def resumen_importacion_texto(resultado):
    """Genera un resumen breve y legible de una importación de aprendices/juicios."""
    if not isinstance(resultado, dict):
        return 'El archivo fue procesado correctamente.'
    partes = []
    if resultado.get('nuevos', 0):
        partes.append(f"{resultado['nuevos']} aprendices nuevos")
    if resultado.get('actualizados', 0):
        partes.append(f"{resultado['actualizados']} aprendices actualizados")
    if resultado.get('juicios_nuevos', 0):
        partes.append(f"{resultado['juicios_nuevos']} juicios evaluativos incorporados")
    if resultado.get('juicios_actualizados', 0):
        partes.append(f"{resultado['juicios_actualizados']} juicios evaluativos actualizados")

    repetidos = resultado.get('juicios_repetidos', 0)
    if repetidos:
        if not resultado.get('juicios_nuevos', 0) and not resultado.get('juicios_actualizados', 0):
            partes.append(f"{repetidos} juicios evaluativos verificados y conservados al día")
        else:
            partes.append(f"{repetidos} juicios ya estaban en el historial")

    sesiones = resultado.get('sesiones_creadas', 0)
    if sesiones:
        partes.append(f"{sesiones} sesiones de clase creadas automáticamente")

    if not partes:
        return 'El archivo fue procesado correctamente.'
    return ' · '.join(partes) + '.'


def formatear_detalle_archivo(detalle):
    """Convierte a texto legible el detalle persistido de una versión de archivo."""
    texto = (detalle or '').strip()
    if not texto:
        return ''
    if texto.startswith('{'):
        try:
            datos = json.loads(texto)
        except (TypeError, ValueError):
            datos = None
        if isinstance(datos, dict):
            claves_importacion = {
                'nuevos', 'actualizados', 'juicios_nuevos',
                'juicios_actualizados', 'juicios_repetidos', 'sesiones_creadas',
                'resumen_modal',
            }
            if claves_importacion & set(datos.keys()):
                return resumen_importacion_texto(datos)
    return texto


def _acumular_rap_evaluado(acumulado, competencia, rap, funcionario, juicio_texto):
    comp = _texto(competencia) or 'Sin competencia'
    rap_txt = _texto(rap) or 'Resultado sin especificar'
    evaluador = strip_document_id(_texto(funcionario)) or 'Sin evaluador registrado'
    clave = (comp, rap_txt, evaluador)
    entrada = acumulado.setdefault(clave, {
        'competencia': comp,
        'rap': rap_txt,
        'evaluador': evaluador,
        'evaluados': 0,
        'aprobados': 0,
        'no_aprobados': 0,
    })
    entrada['evaluados'] += 1
    juicio_up = _texto(juicio_texto).upper()
    if 'NO' in juicio_up and 'APROB' in juicio_up:
        entrada['no_aprobados'] += 1
    elif 'APROB' in juicio_up:
        entrada['aprobados'] += 1


def _aprendices_pendientes_evaluacion(ficha_id):
    """Lista aprendices activos con juicios pendientes y su cantidad de RAPs por evaluar."""
    cond_pendiente = or_(
        JuicioEvaluativo.juicio.is_(None),
        func.upper(func.trim(JuicioEvaluativo.juicio)).in_(_JUICIOS_PENDIENTES),
    )
    filas = (
        db.session.query(
            Aprendiz.documento,
            Aprendiz.apellidos,
            Aprendiz.nombre,
            Aprendiz.estado,
            func.count(JuicioEvaluativo.id).label('pendientes'),
        )
        .join(JuicioEvaluativo, JuicioEvaluativo.aprendiz_id == Aprendiz.id)
        .filter(
            Aprendiz.ficha_id == ficha_id,
            Aprendiz.estado.in_(ESTADOS_LLAMADO_LISTA),
            cond_pendiente,
        )
        .group_by(Aprendiz.id, Aprendiz.documento, Aprendiz.apellidos, Aprendiz.nombre, Aprendiz.estado)
        .order_by(Aprendiz.apellidos, Aprendiz.nombre)
        .all()
    )
    return [
        {
            'documento': doc,
            'nombre': f'{apellidos} {nombre}'.strip(),
            'estado': ETIQUETAS_ESTADO.get(estado, estado),
            'pendientes': int(pendientes),
        }
        for doc, apellidos, nombre, estado, pendientes in filas
    ]


def _agrupar_raps_evaluados(raps_map):
    por_comp = {}
    for item in raps_map.values():
        comp = item['competencia']
        por_comp.setdefault(comp, []).append({
            'rap': item['rap'],
            'evaluador': item['evaluador'],
            'evaluados': item['evaluados'],
            'aprobados': item['aprobados'],
            'no_aprobados': item['no_aprobados'],
        })
    resultado = []
    for comp in sorted(por_comp):
        raps = sorted(por_comp[comp], key=lambda x: (x['rap'], x['evaluador']))
        resultado.append({'competencia': comp, 'raps': raps})
    return resultado


def _construir_resumen_modal(resultado, instructor_id, raps_map):
    ficha = resultado['ficha']
    instructor = db.session.get(Instructor, instructor_id) if instructor_id else None
    nombre_instructor = (
        (instructor.nombre or '').strip()
        if instructor else 'Instructor'
    ) or 'Instructor'
    return {
        'ficha_id': ficha.id,
        'ficha_codigo': ficha.codigo,
        'nombre_programa': ficha.nombre_programa,
        'ficha_creada': bool(resultado.get('ficha_creada')),
        'fecha_carga_texto': _formatear_fecha_colombia(utc_now()),
        'instructor_carga': nombre_instructor,
        'nuevos': resultado.get('nuevos', 0),
        'actualizados': resultado.get('actualizados', 0),
        'juicios_nuevos': resultado.get('juicios_nuevos', 0),
        'juicios_actualizados': resultado.get('juicios_actualizados', 0),
        'juicios_repetidos': resultado.get('juicios_repetidos', 0),
        'sesiones_creadas': resultado.get('sesiones_creadas', 0),
        'cambios_estado_aprendices': resultado.get('cambios_estado_aprendices', []),
        'raps_evaluados': _agrupar_raps_evaluados(raps_map),
        'aprendices_pendientes': _aprendices_pendientes_evaluacion(ficha.id),
    }
