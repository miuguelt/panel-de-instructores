"""Redacción de causales a partir de un escenario típico y unos pocos datos.

Motor puro: el instructor marca la causal, elige un escenario y, si quiere,
indica fecha, lugar, testigos o un detalle; la frase sale en tercera persona y
sin marcadores pendientes, aunque falte algún dato.
"""

from datetime import date, datetime

from app.services.causales_comite_catalogo import CATALOGO_CAUSALES, ORDEN_CALIFICACION
from app.services.causales_escenarios_datos import ESCENARIOS

__all__ = ['ESCENARIOS', 'escenarios_de', 'escenario', 'fecha_desde_texto', 'redactar_escenario',
           'calificacion_con_escenarios', 'fundamentos_con_escenarios', 'catalogo_completo']

MESES = ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto',
         'septiembre', 'octubre', 'noviembre', 'diciembre')


def escenarios_de(clave):
    return list(ESCENARIOS.get(clave, ()))


def escenario(clave, clave_escenario):
    return next((e for e in ESCENARIOS.get(clave, ()) if e['clave'] == clave_escenario), None)


def fecha_desde_texto(valor):
    """Acepta date, datetime o 'AAAA-MM-DD'; devuelve date o None si no es válida."""
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    try:
        return datetime.strptime((valor or '').strip(), '%Y-%m-%d').date()
    except ValueError:
        return None


def _fecha_larga(fecha):
    return f'{fecha.day} de {MESES[fecha.month - 1]} de {fecha.year}'


def redactar_escenario(clave, clave_escenario, fecha=None, lugar=None, testigos=None, detalle=None):
    """Párrafo objetivo de la conducta; sin escenario, usa el título de la causal."""
    elegido = escenario(clave, clave_escenario)
    if elegido:
        conducta = elegido['conducta']
    else:
        conducta = 'incurrió en la situación descrita: ' + CATALOGO_CAUSALES[clave]['titulo'].lower()
    fecha = fecha_desde_texto(fecha)
    lugar = (lugar or '').strip()
    inicio = f'El {_fecha_larga(fecha)}' if fecha else ''
    if lugar:
        inicio = f'{inicio}, en {lugar}' if inicio else f'En {lugar}'
    texto = f'{inicio}, el aprendiz {conducta}.' if inicio else f'El aprendiz {conducta}.'
    detalle = (detalle or '').strip().rstrip('.')
    if detalle:
        texto += f' {detalle[0].upper()}{detalle[1:]}.'
    testigos = (testigos or '').strip().rstrip('.')
    if testigos:
        texto += f' Lo presenciaron: {testigos}.'
    return texto


def calificacion_con_escenarios(clave, claves_escenarios):
    """Calificación de la causal elevada por el escenario más grave elegido (Art. 42)."""
    nivel = ORDEN_CALIFICACION.index(CATALOGO_CAUSALES[clave]['calificacion'])
    for clave_escenario in claves_escenarios:
        elegido = escenario(clave, clave_escenario)
        if elegido and elegido['calificacion']:
            nivel = max(nivel, ORDEN_CALIFICACION.index(elegido['calificacion']))
    return ORDEN_CALIFICACION[nivel]


def fundamentos_con_escenarios(clave, claves_escenarios):
    fundamentos = list(CATALOGO_CAUSALES[clave]['fundamentos'])
    for clave_escenario in claves_escenarios:
        elegido = escenario(clave, clave_escenario)
        for extra in (elegido['fundamentos'] if elegido else ()):
            if extra not in fundamentos:
                fundamentos.append(extra)
    return fundamentos


def catalogo_completo():
    """Todas las causales con sus escenarios, agrupadas por tipo de falta para la pantalla."""
    return [
        {'clave': clave, 'titulo': base['titulo'], 'tipo_falta': base['tipo_falta'],
         'calificacion': base['calificacion'], 'automatica': base['automatica'],
         'escenarios': escenarios_de(clave)}
        for clave, base in CATALOGO_CAUSALES.items()
    ]
