"""Motor puro de reglas para justificación de inasistencias (Acuerdo 009 de 2024).

Sin acceso a base de datos ni efectos secundarios: calcula ventanas en días
hábiles de Colombia, valida radicaciones, determina el cierre reglamentario y
evalúa el semáforo preventivo de deserción (Art. 28 par. 3, Art. 29 y Art. 30).
"""

from __future__ import annotations

from datetime import date, timedelta

from app.models.asistencia import CAUSALES_JUSTIFICADAS, CAUSALES_MEDICAS, TIPOS_AUSENCIA
from app.services.debido_proceso import DIAS_HABILES_JUSTIFICACION, sumar_dias_habiles
from app.services.festivos import es_dia_habil

MAX_INTENTOS_JUSTIFICACION = 2
MAX_LONGITUD_EXPLICACION = 2000
MAX_LONGITUD_RESPUESTA = 1500
CAUSALES_VALIDAS = frozenset(clave for clave, _etiqueta in CAUSALES_JUSTIFICADAS)


class ErrorReglaJustificacion(ValueError):
    """Error de validación de reglas reglamentarias de justificación."""


def contar_dias_habiles_entre(desde: date, hasta: date) -> int:
    """Cuenta días hábiles posteriores a `desde` hasta `hasta` (inclusive)."""
    if hasta <= desde:
        return 0
    cursor = desde
    total = 0
    while cursor < hasta:
        cursor += timedelta(days=1)
        if es_dia_habil(cursor):
            total += 1
    return total


def calcular_ventana_justificacion(
    fecha_falta: date,
    hoy: date,
    dias_habiles: int = DIAS_HABILES_JUSTIFICACION,
) -> dict:
    """Calcula fecha límite y estado de la ventana de justificación (Art. 28, par. 3)."""
    plazo = max(DIAS_HABILES_JUSTIFICACION, int(dias_habiles or DIAS_HABILES_JUSTIFICACION))
    fecha_limite = sumar_dias_habiles(fecha_falta, plazo)
    en_plazo = hoy <= fecha_limite
    dias_restantes = contar_dias_habiles_entre(hoy, fecha_limite) if en_plazo else 0

    if not en_plazo:
        estado_plazo = 'vencido'
        etiqueta_plazo = f'Plazo vencido el {fecha_limite.strftime("%d/%m/%Y")}'
    elif hoy == fecha_limite or dias_restantes == 0:
        estado_plazo = 'ultimo_dia'
        etiqueta_plazo = f'Último día hábil ({fecha_limite.strftime("%d/%m/%Y")})'
    else:
        estado_plazo = 'vigente'
        unidad = 'día hábil' if dias_restantes == 1 else 'días hábiles'
        etiqueta_plazo = f'Quedan {dias_restantes} {unidad} (hasta el {fecha_limite.strftime("%d/%m/%Y")})'

    return {
        'fecha_limite': fecha_limite,
        'en_plazo': en_plazo,
        'dias_restantes': dias_restantes,
        'estado_plazo': estado_plazo,
        'etiqueta_plazo': etiqueta_plazo,
        'dias_habiles_config': plazo,
    }


def estado_asistencia_por_causal(causal: str) -> str:
    """Mapea la causal aprobada al estado de RegistroAsistencia."""
    return 'EXCUSA_MEDICA' if causal in CAUSALES_MEDICAS else 'FALTA_JUSTIFICADA'


def validar_datos_radicacion(
    causal: str,
    explicacion: str | None,
    tiene_archivo: bool,
    declara_veracidad: bool,
    tipo_ausencia: str = 'no_programada',
) -> tuple[str, str | None, str]:
    """Valida campos obligatorios y deber de veracidad (Art. 8 num. 23, Art. 28 y 29)."""
    tipo_limpio = (tipo_ausencia or 'no_programada').strip()
    if tipo_limpio not in TIPOS_AUSENCIA:
        raise ErrorReglaJustificacion('El tipo de ausencia indicado no es válido.')

    causal_limpia = (causal or '').strip()
    if causal_limpia not in CAUSALES_VALIDAS:
        raise ErrorReglaJustificacion('Selecciona una causal de justificación válida del reglamento.')

    explicacion_limpia = (explicacion or '').strip() or None
    if not tiene_archivo and not explicacion_limpia:
        raise ErrorReglaJustificacion(
            'Adjunta un soporte documental o explica el motivo en el formulario para que tu instructor pueda revisarlo.'
        )
    if explicacion_limpia and len(explicacion_limpia) > MAX_LONGITUD_EXPLICACION:
        raise ErrorReglaJustificacion(
            f'La explicación no puede superar los {MAX_LONGITUD_EXPLICACION} caracteres.'
        )
    if not declara_veracidad:
        raise ErrorReglaJustificacion(
            'Debes confirmar la veracidad de la información y los soportes aportados (Acuerdo 009, Art. 8, num. 23).'
        )
    return causal_limpia, explicacion_limpia, tipo_limpio


def evaluar_posibilidad_radicacion(
    ventana: dict,
    estado_actual: str | None = None,
    intento_actual: int = 0,
    permitir_extemporanea: bool = True,
) -> dict:
    """Determina si el aprendiz puede radicar o subsanar una justificación."""
    if estado_actual == 'aprobada':
        raise ErrorReglaJustificacion('Esta inasistencia ya fue aprobada por tu instructor.')
    if estado_actual == 'en_revision':
        raise ErrorReglaJustificacion('Ya tienes una justificación en revisión para esta fecha.')
    if estado_actual in ('cerrada_rechazada', 'cerrada_vencida'):
        raise ErrorReglaJustificacion(
            'Esta inasistencia ya cerró su trámite conforme al Reglamento del Aprendiz.'
        )

    if estado_actual == 'rechazada':
        if not ventana['en_plazo']:
            raise ErrorReglaJustificacion(
                'El plazo de cinco (5) días hábiles ya venció; la justificación quedó cerrada.'
            )
        if intento_actual >= MAX_INTENTOS_JUSTIFICACION:
            raise ErrorReglaJustificacion(
                'Ya utilizaste el reenvío de subsanación permitido dentro de la ventana reglamentaria.'
            )
        return {'es_extemporanea': False, 'es_subsanacion': True, 'nuevo_intento': intento_actual + 1}

    if ventana['en_plazo']:
        return {'es_extemporanea': False, 'es_subsanacion': False, 'nuevo_intento': 1}

    if permitir_extemporanea:
        return {'es_extemporanea': True, 'es_subsanacion': False, 'nuevo_intento': 1}

    raise ErrorReglaJustificacion(
        'Venció el plazo de cinco (5) días hábiles para justificar esta inasistencia (Art. 28, par. 3).'
    )


def validar_decision_instructor(
    estado_actual: str,
    decision: str,
    motivo_respuesta: str | None,
    en_plazo: bool,
    intento: int,
) -> dict:
    """Valida la decisión del instructor y calcula el estado resultante acorde al reglamento."""
    if estado_actual != 'en_revision':
        raise ErrorReglaJustificacion('Solo se pueden decidir solicitudes que están en revisión.')

    decision_limpia = (decision or '').strip().lower()
    if decision_limpia not in ('aprobar', 'rechazar'):
        raise ErrorReglaJustificacion('La decisión debe ser aceptar o rechazar la justificación.')

    motivo_limpio = (motivo_respuesta or '').strip() or None
    if motivo_limpio and len(motivo_limpio) > MAX_LONGITUD_RESPUESTA:
        raise ErrorReglaJustificacion(
            f'La observación no puede superar los {MAX_LONGITUD_RESPUESTA} caracteres.'
        )

    if decision_limpia == 'aprobar':
        return {'nuevo_estado': 'aprobada', 'motivo': motivo_limpio, 'cierra': True}

    if not motivo_limpio:
        raise ErrorReglaJustificacion(
            'Indica el motivo del rechazo para garantizar el debido proceso del aprendiz (Art. 29 y 50).'
        )

    puede_subsanar = en_plazo and intento < MAX_INTENTOS_JUSTIFICACION
    nuevo_estado = 'rechazada' if puede_subsanar else 'cerrada_rechazada'
    return {'nuevo_estado': nuevo_estado, 'motivo': motivo_limpio, 'cierra': not puede_subsanar}


def puede_consolidar_falta_reglamento(
    fecha_falta: date,
    hoy: date,
    dias_habiles: int = DIAS_HABILES_JUSTIFICACION,
    estado_justificacion: str | None = None,
    es_extemporanea: bool = False,
) -> bool:
    """Indica si una falta ya es firme como injustificada según el Acuerdo 009."""
    if estado_justificacion == 'aprobada':
        return False
    if estado_justificacion == 'en_revision' and not es_extemporanea:
        return False
    limite = sumar_dias_habiles(fecha_falta, max(DIAS_HABILES_JUSTIFICACION, int(dias_habiles or 5)))
    return limite < hoy


def debe_cerrar_por_vencimiento(
    fecha_limite: date,
    hoy: date,
    estado_actual: str | None,
) -> bool:
    """Determina si una solicitud rechazada o falta sin radicar debe cerrarse por vencimiento."""
    if hoy <= fecha_limite:
        return False
    return estado_actual in (None, 'rechazada')


def resumir_semaforo_desercion_aprendiz(
    consecutivas_consolidadas: int,
    acumuladas_consolidadas: int,
    en_ventana_justificacion: int,
    en_revision_oportuna: int,
    umbral_consec: int = 3,
    umbral_acum: int = 5,
) -> dict:
    """Resumen preventivo personal del Art. 30, num. 1, lit. a para el aprendiz."""
    umbral_consec = max(1, int(umbral_consec or 3))
    umbral_acum = max(1, int(umbral_acum or 5))
    faltan_consec = max(umbral_consec - consecutivas_consolidadas, 0)
    faltan_acum = max(umbral_acum - acumuladas_consolidadas, 0)

    if consecutivas_consolidadas >= umbral_consec or acumuladas_consolidadas >= umbral_acum:
        nivel = 'rojo'
        titulo = 'Límite reglamentario de inasistencias alcanzado (Art. 30)'
    elif consecutivas_consolidadas >= umbral_consec - 1 or acumuladas_consolidadas >= umbral_acum - 1:
        nivel = 'amarillo'
        titulo = 'Estás cerca del límite de inasistencias injustificadas'
    else:
        nivel = 'verde'
        titulo = 'Dentro del margen reglamentario de asistencia'

    return {
        'nivel': nivel,
        'titulo': titulo,
        'consecutivas': consecutivas_consolidadas,
        'umbral_consecutivas': umbral_consec,
        'faltan_consecutivas': faltan_consec,
        'acumuladas': acumuladas_consolidadas,
        'umbral_acumuladas': umbral_acum,
        'faltan_acumuladas': faltan_acum,
        'en_ventana_justificacion': en_ventana_justificacion,
        'en_revision_oportuna': en_revision_oportuna,
    }
