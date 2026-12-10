"""Lectura y validación de calificaciones de evidencias enviadas en lote.

Funciones puras: no tocan la base de datos ni el contexto de Flask, para que la
regla de negocio se pruebe sin dobles (Tier 1).
"""
from typing import Any, Iterable, Optional

MAX_LONGITUD_CALIFICACION = 10
MAX_LONGITUD_FEEDBACK = 500
ESTADOS_REVISION = ('aprobada', 'rechazada')


def validar_calificacion(valor: Optional[str], obligatoria: bool = False) -> tuple[Optional[str], Optional[str]]:
    """Normaliza una nota y valida el límite definido por ``Entrega``."""
    calificacion = (valor or '').strip()
    if obligatoria and not calificacion:
        return None, 'La nota es obligatoria.'
    if len(calificacion) > MAX_LONGITUD_CALIFICACION:
        return None, f'La nota no puede superar {MAX_LONGITUD_CALIFICACION} caracteres.'
    return calificacion or None, None


def normalizar_estado_revision(valor: Optional[str]) -> str:
    """Devuelve un estado de revisión permitido; cualquier otro valor se trata como aprobada."""
    estado = (valor or '').strip()
    return estado if estado in ESTADOS_REVISION else 'aprobada'


def leer_ids(valores: Iterable[Any]) -> list[int]:
    """Convierte los ids recibidos a enteros positivos, sin duplicados y en orden de llegada."""
    ids: list[int] = []
    for valor in valores:
        try:
            numero = int(str(valor).strip())
        except (TypeError, ValueError):
            continue
        if numero > 0 and numero not in ids:
            ids.append(numero)
    return ids


def leer_evaluaciones(form: Any) -> tuple[list[dict], dict[int, str]]:
    """Extrae una evaluación por entrega seleccionada.

    ``form`` debe ofrecer ``getlist`` y ``get`` (``MultiDict`` de Werkzeug o similar).
    Devuelve ``(evaluaciones, errores)`` donde ``errores`` mapea id de entrega a mensaje.
    """
    evaluaciones: list[dict] = []
    errores: dict[int, str] = {}
    for entrega_id in leer_ids(form.getlist('entrega_ids')):
        calificacion, error = validar_calificacion(form.get(f'calificacion_{entrega_id}'), obligatoria=True)
        if error:
            errores[entrega_id] = error
            continue
        feedback = (form.get(f'feedback_{entrega_id}') or '').strip()[:MAX_LONGITUD_FEEDBACK]
        evaluaciones.append({
            'entrega_id': entrega_id,
            'calificacion': calificacion,
            'estado_revision': normalizar_estado_revision(form.get(f'estado_revision_{entrega_id}')),
            'feedback': feedback or None,
        })
    return evaluaciones, errores


def entrega_pertenece_al_aprendiz(entrega: Any, aprendiz_id: int, grupos_ids: Iterable[int]) -> bool:
    """Indica si la entrega es del aprendiz: propia (individual) o de uno de sus grupos."""
    grupo_id = getattr(entrega, 'grupo_id', None)
    if grupo_id:
        return grupo_id in set(grupos_ids)
    return getattr(entrega, 'aprendiz_id', None) == aprendiz_id
