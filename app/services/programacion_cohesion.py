"""Cohesión operativa de programación: vínculo a fichas, límites estrictos OPS/Planta y perfil 4.8."""

from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta
from typing import Any

from app import db
from app.models.ficha import Ficha
from app.models.ficha_instructor import FichaInstructor
from app.models.instructor import (
    HORAS_PLANTA_JORNADA_SEMANA, VINCULACION_CONTRATISTA, VINCULACION_PLANTA, Instructor,
)
from app.models.programacion import AsignacionProgramacion
from app.services.programacion_base import ErrorProgramacion, _Rango, lunes_de
from app.services.programacion_catalogo_comp import (
    _clave_competencia, _leer_contenido_programa, _obtener_version_programa,
)
from app.services.programacion_complementarias import horas_complementarias_en_semana
from app.services.programacion_horas import evaluar_mes_contratista, formatear_horas, horas_en_rango

_EPS = 1e-6
_COD_NORMA_RE = re.compile(r'\b(\d{7,10})\b')
_PALABRAS_VACIAS = {
    'areas', 'afines', 'carrera', 'ciencias', 'con', 'cualquier', 'del', 'desde',
    'diplomado', 'educacion', 'enfasis', 'entre', 'especialista', 'especializacion',
    'experiencia', 'formacion', 'general', 'grado', 'ingenieria', 'ingeniero',
    'licenciatura', 'licenciado', 'maestria', 'minima', 'minimo', 'meses', 'nivel',
    'nucleo', 'otros', 'para', 'perfil', 'pregrado', 'profesional', 'programa',
    'relacionada', 'relacionadas', 'requisitos', 'sena', 'superior', 'tecnica',
    'tecnico', 'tecnologo', 'tecnologia', 'titulo', 'universitaria', 'universitario',
}


def sincronizar_vinculo_ficha_instructor(ficha_id: int, instructor_id: int) -> bool:
    """Vincula al instructor como colaborador de la ficha si aún no es titular ni está asociado."""
    ficha = db.session.get(Ficha, ficha_id)
    if not ficha or not instructor_id or ficha.instructor_id == instructor_id:
        return False
    if FichaInstructor.query.filter_by(ficha_id=ficha_id, instructor_id=instructor_id).first() is not None:
        return False
    db.session.add(FichaInstructor(ficha_id=ficha_id, instructor_id=instructor_id))
    db.session.commit()
    return True


def _es_excepcion_admin_valida(actor: Any, limpio: dict[str, Any]) -> bool:
    autorizado = bool(
        actor
        and (
            getattr(actor, 'puede_autorizar_excepciones_horas', False)
            or getattr(actor, 'es_admin', False)
        )
    )
    if not autorizado or not limpio.get('excepcion_horas'):
        return False
    return len((limpio.get('motivo_excepcion_horas') or '').strip()) >= 10


def _asignaciones_simuladas(
    instructor_id: int,
    desde: date,
    hasta: date,
    limpio: dict[str, Any],
    excluir_id: int | None,
) -> list[Any]:
    consulta = AsignacionProgramacion.query.filter(
        AsignacionProgramacion.instructor_id == instructor_id,
        AsignacionProgramacion.fecha_inicio <= hasta,
        AsignacionProgramacion.fecha_fin >= desde,
    )
    if excluir_id is not None:
        consulta = consulta.filter(AsignacionProgramacion.id != excluir_id)
    return [*consulta.all(), _Rango(limpio)]


def _sufijo_excepcion(limpio: dict[str, Any]) -> str:
    if limpio.get('excepcion_horas'):
        return ' Solo Administración o Subdirección puede autorizar una excepción con motivo de al menos 10 caracteres.'
    return ''


def _validar_ops(
    instructor: Instructor,
    limpio: dict[str, Any],
    excluir_id: int | None,
    autorizada: bool,
) -> dict[str, Any]:
    f_ini, f_fin = limpio['fecha_inicio'], limpio['fecha_fin']
    c_ini, c_fin = instructor.contrato_inicio, instructor.contrato_fin
    if (c_ini and f_ini < c_ini) or (c_fin and f_fin > c_fin):
        if autorizada:
            return {'ok': True, 'excepcion_aplicada': True, 'advertencia': 'Excepción OPS fuera de vigencia autorizada.'}
        vig_ini = c_ini.strftime('%d/%m/%Y') if c_ini else 'sin inicio'
        vig_fin = c_fin.strftime('%d/%m/%Y') if c_fin else 'sin cierre'
        raise ErrorProgramacion(
            f'No puedes programar a {instructor.nombre} fuera de la vigencia de su contrato OPS '
            f'({vig_ini} al {vig_fin}).{_sufijo_excepcion(limpio)}',
            codigo='fuera_contrato_ops',
            detalle={'contrato_inicio': vig_ini, 'contrato_fin': vig_fin},
        )

    mes_inicio = f_ini.replace(day=1)
    mes_limite = f_fin.replace(day=1)
    ultimo_dia = date(
        mes_limite.year + (1 if mes_limite.month == 12 else 0),
        1 if mes_limite.month == 12 else mes_limite.month + 1,
        1,
    ) - timedelta(days=1)
    simuladas = _asignaciones_simuladas(instructor.id, mes_inicio, ultimo_dia, limpio, excluir_id)

    cursor = mes_inicio
    while cursor <= mes_limite:
        evaluacion = evaluar_mes_contratista(instructor, simuladas, cursor)
        if evaluacion['es_exceso']:
            if autorizada:
                return {'ok': True, 'excepcion_aplicada': True, 'advertencia': 'Excepción OPS por exceso mensual autorizada.'}
            raise ErrorProgramacion(
                f'Esta asignación supera la meta mensual del contrato OPS de {instructor.nombre} en '
                f"{evaluacion['periodo_texto']} ({evaluacion['horas_programadas_texto']} de "
                f"{evaluacion['horas_maximo_texto']}).{_sufijo_excepcion(limpio)}",
                codigo='exceso_ops',
                detalle={
                    'periodo_texto': evaluacion['periodo_texto'],
                    'horas_programadas': evaluacion['horas_programadas'],
                    'horas_maximo': evaluacion['horas_maximo'],
                },
            )
        anio = cursor.year + (1 if cursor.month == 12 else 0)
        mes = 1 if cursor.month == 12 else cursor.month + 1
        cursor = date(anio, mes, 1)

    return {'ok': True, 'excepcion_aplicada': False, 'advertencia': None}


def _validar_planta(
    instructor: Instructor,
    limpio: dict[str, Any],
    excluir_id: int | None,
    autorizada: bool,
) -> dict[str, Any]:
    lunes_ini = lunes_de(limpio['fecha_inicio'])
    lunes_fin = lunes_de(limpio['fecha_fin'])
    sabado_fin = lunes_fin + timedelta(days=5)
    simuladas = _asignaciones_simuladas(instructor.id, lunes_ini, sabado_fin, limpio, excluir_id)
    tope = HORAS_PLANTA_JORNADA_SEMANA

    cursor = lunes_ini
    while cursor <= lunes_fin:
        fin_sem = cursor + timedelta(days=5)
        directas = horas_en_rango(simuladas, cursor, fin_sem)
        comp = horas_complementarias_en_semana(instructor.id, cursor)['efectivas']
        total = round(directas + comp, 2)
        if directas > tope + _EPS or total > tope + _EPS:
            if autorizada:
                return {'ok': True, 'excepcion_aplicada': True, 'advertencia': 'Excepción Planta > 42,5 h autorizada.'}
            detalle_comp = f' + {formatear_horas(comp)} complementarias' if comp > _EPS else ''
            raise ErrorProgramacion(
                f'En la semana del {cursor:%d/%m/%Y}, {instructor.nombre} quedaría con '
                f'{formatear_horas(directas)} directas{detalle_comp} ({formatear_horas(total)} en total), '
                f'superando la jornada máxima legal de {formatear_horas(tope)} '
                f'(Res. 0642/2004).{_sufijo_excepcion(limpio)}',
                codigo='exceso_planta',
                detalle={
                    'semana_inicio': cursor.isoformat(),
                    'horas_directas': directas,
                    'horas_complementarias': comp,
                    'horas_total': total,
                    'tope_legal': tope,
                },
            )
        cursor += timedelta(days=7)

    return {'ok': True, 'excepcion_aplicada': False, 'advertencia': None}


def validar_limites_horas_al_guardar(
    instructor: Instructor,
    limpio: dict[str, Any],
    *,
    excluir_id: int | None = None,
    actor: Any = None,
) -> dict[str, Any]:
    """Bloquea excesos duros OPS/Planta salvo excepción auditada por Administración/Subdirección."""
    autorizada = _es_excepcion_admin_valida(actor, limpio)
    if instructor.tipo_vinculacion == VINCULACION_CONTRATISTA:
        return _validar_ops(instructor, limpio, excluir_id, autorizada)
    if instructor.tipo_vinculacion == VINCULACION_PLANTA:
        return _validar_planta(instructor, limpio, excluir_id, autorizada)
    return {'ok': True, 'excepcion_aplicada': False, 'advertencia': None}


def _tokens_perfil(texto: str) -> set[str]:
    sin_tildes = ''.join(
        ch for ch in unicodedata.normalize('NFKD', texto.lower()) if not unicodedata.combining(ch)
    )
    palabras = re.findall(r'[a-z]{5,}', sin_tildes)
    return {p for p in palabras if p not in _PALABRAS_VACIAS}


def verificar_perfil_instructor_competencia(
    instructor: Instructor | None,
    ficha: Ficha | None,
    competencia: str | None,
) -> dict[str, Any]:
    """Cruza de forma no bloqueante la profesión del instructor con el numeral 4.8 del programa."""
    vacio = {'verificado': False, 'coincide': True, 'mensaje': None, 'requisitos': ''}
    if not instructor or not ficha or not competencia:
        return vacio
    carrera = (instructor.carrera_nombre or '').strip()
    if not carrera:
        return vacio
    contenido = _leer_contenido_programa(_obtener_version_programa(ficha))
    if not contenido:
        return vacio

    clave_obj = _clave_competencia(competencia)
    cod_match = _COD_NORMA_RE.search(competencia)
    cod_obj = cod_match.group(1) if cod_match else ''
    req = ''
    for item in contenido.get('competencias') or ():
        nombre_item = item.get('nombre') or item.get('norma') or ''
        cod_item = str(item.get('codigo_norma') or '')
        if (cod_obj and cod_item == cod_obj) or _clave_competencia(nombre_item) == clave_obj:
            req = ((item.get('perfil_instructor') or {}).get('requisitos_academicos') or '').strip()
            break
    if not req:
        return vacio

    tokens_inst = _tokens_perfil(carrera)
    tokens_req = _tokens_perfil(req)
    if not tokens_inst or not tokens_req:
        return vacio
    raices_inst = {t[:5] for t in tokens_inst}
    raices_req = {t[:5] for t in tokens_req}
    if tokens_inst & tokens_req or raices_inst & raices_req:
        return {'verificado': True, 'coincide': True, 'mensaje': None, 'requisitos': req[:180]}
    return {
        'verificado': True,
        'coincide': False,
        'requisitos': req[:180],
        'mensaje': (
            f'Advertencia de perfil (numeral 4.8): la formación registrada de {instructor.nombre} '
            f'({carrera}) no menciona términos afines al perfil académico sugerido para esta competencia.'
        ),
    }
