"""Consultas base y utilidades compartidas para prellenado de actas por ficha."""

from __future__ import annotations

from datetime import date, datetime

from app.models.acta import ActaFicha
from app.models.archivo_ficha import (
    ArchivoFichaVersion,
    TIPO_PLANEACION,
    TIPO_PROGRAMA,
)
from app.models.ficha_instructor import FichaInstructor


def fecha_es(valor: date | datetime | None) -> str:
    """Formatea una fecha o datetime al formato colombiano DD/MM/AAAA."""
    if isinstance(valor, datetime):
        valor = valor.date()
    return valor.strftime('%d/%m/%Y') if isinstance(valor, date) else 'Por definir'


def siguiente_numero_acta(ficha_id: int) -> str:
    """Calcula el siguiente consecutivo numérico (01, 02, 03...) de la ficha."""
    existentes = (
        ActaFicha.query
        .with_entities(ActaFicha.numero_acta)
        .filter_by(ficha_id=ficha_id)
        .all()
    )
    maximo = 0
    for (texto,) in existentes:
        digitos = ''.join(ch for ch in str(texto or '') if ch.isdigit())
        if digitos:
            maximo = max(maximo, int(digitos))
    return f'{maximo + 1:02d}'


def instructores_de_ficha(ficha) -> list[dict[str, str]]:
    """Recopila el instructor responsable y los colaboradores vinculados."""
    lista = []
    vistos = set()
    if ficha.instructor:
        vistos.add(ficha.instructor.id)
        lista.append({
            'nombre': ficha.instructor.nombre,
            'rol': 'Instructor responsable',
            'correo': ficha.instructor.correo or '',
        })
    vinculos = (
        FichaInstructor.query
        .filter_by(ficha_id=ficha.id)
        .all()
    )
    for vinculo in vinculos:
        inst = vinculo.instructor
        if inst and inst.id not in vistos:
            vistos.add(inst.id)
            lista.append({
                'nombre': inst.nombre,
                'rol': 'Instructor colaborador',
                'correo': inst.correo or '',
            })
    return lista


def competencias_y_fases_planeacion(ficha_id: int) -> tuple[list[dict], list[dict], dict]:
    """Extrae fases y competencias desde la planeación o programa de formación."""
    version_plan = ArchivoFichaVersion.obtener_version_activa(ficha_id, TIPO_PLANEACION)
    version_prog = ArchivoFichaVersion.obtener_version_activa(ficha_id, TIPO_PROGRAMA)
    fases = []
    competencias = []
    resumen_horas = {'horas_total': 0, 'horas_directas': 0, 'horas_independientes': 0}

    if version_plan and isinstance(version_plan.contenido_extraido_json, dict):
        data = version_plan.contenido_extraido_json
        resumen_horas = data.get('resumen') or resumen_horas
        fases_vistas = {}
        comp_horas = {}
        for item in (data.get('unidades') or data.get('items') or []):
            fase = (item.get('fase') or '').strip()
            actividad = (item.get('actividad_proyecto') or '').strip()
            if fase and fase not in fases_vistas:
                fases_vistas[fase] = {'fase': fase, 'actividad': actividad}
            comp = (item.get('competencia') or '').strip()
            if comp:
                comp_horas[comp] = comp_horas.get(comp, 0.0) + float(item.get('horas_total') or 0)
        fases = list(fases_vistas.values())
        competencias = [
            {'nombre': nombre, 'horas': round(horas, 1)}
            for nombre, horas in comp_horas.items()
        ]
    elif version_prog and isinstance(version_prog.contenido_extraido_json, dict):
        data = version_prog.contenido_extraido_json
        for comp in data.get('competencias', []):
            nombre = (comp.get('nombre') or '').strip()
            if nombre:
                competencias.append({
                    'nombre': nombre,
                    'horas': round(float(comp.get('horas') or 0), 1),
                })

    return fases, competencias, resumen_horas


def asistentes_base(instructores: list[dict[str, str]]) -> list[dict[str, str]]:
    """Construye la lista inicial de asistentes a partir del equipo ejecutor."""
    asistentes = []
    for inst in instructores:
        asistentes.append({
            'nombre': inst['nombre'],
            'dependencia': f'SENA / {inst["rol"]}',
            'aprueba': 'SI',
            'observacion': 'N/A',
            'firma_texto': '',
            'firma_imagen_ruta': '',
        })
    return asistentes or [{
        'nombre': '',
        'dependencia': 'INSTRUCTOR',
        'aprueba': 'SI',
        'observacion': '',
        'firma_texto': '',
        'firma_imagen_ruta': '',
    }]
