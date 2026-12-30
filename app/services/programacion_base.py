"""Primitivas, validaciones de fechas y reglas de cruce de equipos para programación."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Iterable

from app import db
from app.models.ficha import Ficha
from app.models.instructor import Instructor
from app.models.juicio import JuicioEvaluativo
from app.models.programacion import DIAS_SEMANA, MASCARA_MAXIMA
from app.services.festivos import es_dia_habil, es_festivo_colombia
from app.services.importacion_ficha import clasificar_competencia

MAX_DIAS_ASIGNACION = 366

NIVEL_SIN_PROGRAMACION = 'sin_programacion'
NIVEL_PARCIAL = 'parcial'
NIVEL_COMPLETO = 'completo'
NIVEL_SIN_DIAS_HABILES = 'sin_dias_habiles'
NIVEL_EXCESO_HORAS = 'exceso_horas'

ETIQUETAS_NIVEL = {
    NIVEL_SIN_PROGRAMACION: 'Sin programación',
    NIVEL_PARCIAL: 'Días libres',
    NIVEL_COMPLETO: 'Programado',
    NIVEL_SIN_DIAS_HABILES: 'Sin días hábiles',
    NIVEL_EXCESO_HORAS: 'Pasado de horas',
}

TIPO_TECNICA = 'tecnica'
TIPO_TRANSVERSAL = 'transversal'
TIPO_INGLES = 'ingles'
# Inglés lo orientan instructores de bilingüismo de otras áreas: cuenta como transversal.
TIPOS_ENTRE_EQUIPOS = {TIPO_TRANSVERSAL, TIPO_INGLES}

_VALORES_CIERTOS = {'1', 'true', 'si', 'sí', 'on'}


class ErrorProgramacion(ValueError):
    """Error de validación con mensaje legible, código de negocio y detalle estructurado."""

    def __init__(self, mensaje: str, codigo: str = 'validacion', detalle: dict[str, Any] | None = None):
        super().__init__(mensaje)
        self.codigo = codigo
        self.detalle = detalle


class _Rango:
    """Vista mínima de un rango validado con la forma de una asignación."""

    def __init__(self, datos: dict[str, Any]):
        self.fecha_inicio = datos['fecha_inicio']
        self.fecha_fin = datos['fecha_fin']
        self.dias_semana = datos['dias_semana']
        self.jornada = datos.get('jornada', 'manana')
        self.horas_sesion = datos.get('horas_sesion')


def parsear_horas_sesion(valor: Any) -> float | None:
    """Valida horas opcionales por sesión en (0, 24]; vacío devuelve None (usa estándar)."""
    if valor is None:
        return None
    if isinstance(valor, bool):
        raise ErrorProgramacion('Indica un número válido de horas por sesión (entre 0,5 y 24).')
    texto = str(valor).strip().replace(',', '.')
    if not texto:
        return None
    try:
        numero = float(texto)
    except ValueError as exc:
        raise ErrorProgramacion('Indica un número válido de horas por sesión (entre 0,5 y 24).') from exc
    if numero <= 0 or numero > 24:
        raise ErrorProgramacion('Las horas por sesión deben ser mayores que 0 y hasta 24.')
    return round(numero, 2)


def lunes_de(fecha: date) -> date:
    """Devuelve el lunes de la semana a la que pertenece `fecha`."""
    return fecha - timedelta(days=fecha.weekday())


def parsear_fecha(valor: Any) -> date | None:
    """Convierte fecha ISO, date o datetime a `date`; retorna None si no es válida."""
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = (valor or '').strip() if isinstance(valor, str) else ''
    if not texto:
        return None
    try:
        return date.fromisoformat(texto)
    except ValueError:
        return None


def parsear_booleano(valor: Any) -> bool:
    """Interpreta banderas booleanas de JSON o formularios ('1', 'true', 'si', 'sí', 'on')."""
    if isinstance(valor, bool):
        return valor
    if valor is None:
        return False
    if isinstance(valor, (int, float)):
        return bool(valor)
    return str(valor).strip().lower() in _VALORES_CIERTOS


def mascara_desde_dias(valores: Iterable[Any] | None) -> int:
    """Convierte índices de día (0=lunes ... 5=sábado) en máscara; ignora valores inválidos."""
    mascara = 0
    for valor in valores or ():
        try:
            dia = int(valor)
        except (TypeError, ValueError):
            continue
        if 0 <= dia <= 5:
            mascara |= 1 << dia
    return mascara


def dias_desde_mascara(mascara: int) -> list[int]:
    """Extrae la lista ordenada de índices de día (0..5) presentes en la máscara."""
    return [bit for bit, _, _ in DIAS_SEMANA if mascara & (1 << bit)]


def normalizar_mascara_dias(dias_semana: Any) -> int:
    """Normaliza una lista de días, texto separado por comas o máscara entera a bits válidos."""
    if isinstance(dias_semana, bool):
        return 0
    if isinstance(dias_semana, int):
        if 0 <= dias_semana <= 5:
            return 1 << dias_semana
        return dias_semana & MASCARA_MAXIMA if 6 <= dias_semana <= MASCARA_MAXIMA else 0
    if isinstance(dias_semana, str):
        partes = [p.strip() for p in dias_semana.split(',')] if ',' in dias_semana else [dias_semana]
        return mascara_desde_dias(partes) & MASCARA_MAXIMA
    return mascara_desde_dias(dias_semana) & MASCARA_MAXIMA


def es_dia_laborable(fecha: date) -> bool:
    """Lunes a viernes sin festivos: base del porcentaje de ocupación."""
    return fecha.weekday() < 5 and es_dia_habil(fecha)


def fechas_de_asignacion(asignacion, desde: date | None = None, hasta: date | None = None) -> list[date]:
    """Fechas concretas en que se dicta la asignación (sin domingos ni festivos)."""
    inicio = max(asignacion.fecha_inicio, desde) if desde else asignacion.fecha_inicio
    fin = min(asignacion.fecha_fin, hasta) if hasta else asignacion.fecha_fin
    fechas = []
    actual = inicio
    while actual <= fin:
        dia = actual.weekday()
        if dia <= 5 and asignacion.dias_semana & (1 << dia) and not es_festivo_colombia(actual):
            fechas.append(actual)
        actual += timedelta(days=1)
    return fechas


def tipo_de_competencia(ficha_id: int, competencia: str | None) -> str:
    """Tipo registrado en los juicios de la ficha; si no hay, se clasifica por el nombre."""
    texto = ' '.join(str(competencia or '').split())
    if not texto:
        return TIPO_TECNICA
    registrado = (db.session.query(JuicioEvaluativo.tipo_competencia)
                  .filter(JuicioEvaluativo.ficha_id == ficha_id,
                          JuicioEvaluativo.competencia == texto,
                          JuicioEvaluativo.tipo_competencia.isnot(None))
                  .limit(1).scalar())
    tipo = registrado or clasificar_competencia(texto)
    return tipo if tipo in (TIPO_TECNICA, TIPO_TRANSVERSAL, TIPO_INGLES) else TIPO_TECNICA


def es_transversal(ficha_id: int, competencia: str | None) -> bool:
    """Indica si una competencia explícita corresponde a transversal o inglés."""
    return bool(competencia and str(competencia).strip()) and tipo_de_competencia(ficha_id, competencia) in TIPOS_ENTRE_EQUIPOS


def es_cruce_de_equipo(instructor: Instructor, ficha: Ficha | None) -> bool:
    """La ficha tiene equipo ejecutor y el instructor no pertenece a él."""
    return bool(ficha and ficha.equipo_id) and instructor.equipo_id != ficha.equipo_id


def _nombre_equipo(equipo) -> str | None:
    return equipo.nombre if equipo else None


def detalle_cruce_equipo(instructor: Instructor, ficha: Ficha) -> dict[str, Any]:
    """Devuelve los equipos involucrados en un cruce entre equipos ejecutores."""
    return {
        'instructor_id': instructor.id,
        'instructor_nombre': instructor.nombre,
        'equipo_instructor_id': instructor.equipo_id,
        'equipo_instructor': _nombre_equipo(instructor.equipo),
        'ficha_id': ficha.id,
        'ficha_codigo': ficha.codigo,
        'equipo_ficha_id': ficha.equipo_id,
        'equipo_ficha': _nombre_equipo(ficha.equipo),
    }


def validar_cruce_de_equipo(
    instructor: Instructor,
    ficha: Ficha,
    competencia: str | None,
    es_apoyo_transversal: bool = False,
) -> None:
    """Valida cruce entre equipos: técnica bloquea; sin competencia exige apoyo transversal."""
    if not es_cruce_de_equipo(instructor, ficha):
        return
    detalle = detalle_cruce_equipo(instructor, ficha)
    equipo_ficha = detalle['equipo_ficha'] or 'de la ficha'
    texto_comp = ' '.join(str(competencia or '').split())
    if texto_comp:
        if es_transversal(ficha.id, texto_comp):
            return
        raise ErrorProgramacion(
            f'{instructor.nombre} no pertenece al equipo ejecutor {equipo_ficha}: entre equipos solo se '
            'programan competencias transversales. Programa a alguien de ese equipo o pide a '
            'coordinación que traslade al instructor.',
            codigo='cruce_equipo_tecnica',
            detalle=detalle,
        )
    if es_apoyo_transversal:
        return
    equipo_inst = detalle['equipo_instructor'] or 'Sin equipo asignado'
    raise ErrorProgramacion(
        f'{instructor.nombre} ({equipo_inst}) no pertenece al equipo ejecutor {equipo_ficha}. '
        'Sin competencia definida, confirma que es un apoyo transversal para continuar.',
        codigo='requiere_confirmacion_transversal',
        detalle=detalle,
    )
