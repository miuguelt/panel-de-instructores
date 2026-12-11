"""Causales elegidas en la pantalla de remisión: casilla, escenarios y datos del hecho.

Puro: recibe las causales sugeridas del aprendiz, las claves marcadas y un
lector de campos del formulario, y devuelve las causales listas para guardar.
Los datos del escenario quedan en ``evidencia`` para volver a mostrarlos.
"""

from app.services.causales_comite import CATALOGO_CAUSALES, madurez_debido_proceso
from app.services.causales_escenarios import (
    calificacion_con_escenarios, escenario, fecha_desde_texto, fundamentos_con_escenarios, redactar_escenario,
)

MINIMO_TEXTO = 20
CAMPOS_HECHO = ('fecha', 'lugar', 'testigos')

__all__ = ['causales_seleccionadas', 'columnas_matriz', 'estado_guardado', 'lectores_con_respaldo', 'MINIMO_TEXTO']


class ErrorCausal(ValueError):
    """Una causal marcada no tiene descripción suficiente."""


def _base(clave, sugeridas, llamados, planes):
    if clave in sugeridas:
        return dict(sugeridas[clave])
    base = CATALOGO_CAUSALES[clave]
    return {
        'clave': clave, 'origen': 'auto' if base['automatica'] else 'manual', 'titulo': base['titulo'],
        'tipo_falta': base['tipo_falta'], 'calificacion_sugerida': base['calificacion'],
        'fundamentos': list(base['fundamentos']), 'evidencia': {}, 'resumen': '',
        'madurez': madurez_debido_proceso(base['tipo_falta'], base['requiere_medidas'], llamados, planes),
    }


def causales_seleccionadas(sugeridas, marcadas, leer, leer_lista, llamados=(), planes=()):
    """Causales marcadas en el orden de la pantalla.

    ``sugeridas``: lista de ``causales_sugerencias.sugerir_causales``.
    ``marcadas``: claves con la casilla activa.
    ``leer(nombre)`` y ``leer_lista(nombre)``: acceso a los campos del formulario.
    """
    por_clave = {c['clave']: c for c in sugeridas}
    orden = [c['clave'] for c in sugeridas] + [c for c in CATALOGO_CAUSALES if c not in por_clave]
    resultado = []
    for clave in [c for c in orden if c in set(marcadas)]:
        causal = _base(clave, por_clave, list(llamados), list(planes))
        escenarios = [e for e in leer_lista(f'escenario_{clave}') if escenario(clave, e)]
        datos = {campo: (leer(f'{campo}_{clave}') or '').strip()[:200] for campo in CAMPOS_HECHO}
        texto = (leer(f'texto_{clave}') or '').strip()
        automatica = CATALOGO_CAUSALES[clave]['automatica']
        con_datos = automatica and clave in por_clave
        if not texto and (escenarios or not con_datos) and clave != 'otra_causal':
            texto = redactar_escenario(clave, escenarios[0] if escenarios else None, **datos)
            for adicional in escenarios[1:]:
                texto += ' ' + redactar_escenario(clave, adicional)
        if not con_datos and len(texto) < MINIMO_TEXTO:
            raise ErrorCausal(
                f'Describa los hechos de «{causal["titulo"]}» con al menos {MINIMO_TEXTO} caracteres.')
        causal['descripcion_instructor'] = texto
        if not con_datos or not causal.get('resumen'):
            causal['resumen'] = texto
        causal['calificacion_sugerida'] = max(
            calificacion_con_escenarios(clave, escenarios), causal['calificacion_sugerida'],
            key=('leve', 'grave', 'gravisima').index)
        causal['fundamentos'] = list(dict.fromkeys(
            list(causal.get('fundamentos') or []) + fundamentos_con_escenarios(clave, escenarios)))
        fecha = fecha_desde_texto(datos['fecha'])
        causal['evidencia'] = {**(causal.get('evidencia') or {}), 'escenarios': escenarios,
                               'fecha_hecho': fecha.isoformat() if fecha else '',
                               'lugar_hecho': datos['lugar'], 'testigos': datos['testigos']}
        causal['origen'] = 'auto' if automatica else 'manual'
        resultado.append(causal)
    return resultado


def estado_guardado(causales_guardadas):
    """{clave: {escenarios, fecha, lugar, testigos, texto}} de las causales ya guardadas."""
    estado = {}
    for causal in causales_guardadas:
        evidencia = causal.evidencia_json or {}
        estado[causal.clave] = {
            'escenarios': list(evidencia.get('escenarios') or []),
            'fecha': evidencia.get('fecha_hecho') or '',
            'lugar': evidencia.get('lugar_hecho') or '',
            'testigos': evidencia.get('testigos') or '',
            'texto': causal.descripcion_instructor or (causal.redaccion if causal.origen == 'manual' else '') or '',
        }
    return estado


def lectores_con_respaldo(leer, leer_lista, guardado):
    """Lectores para la matriz del lote: el campo común manda; si está vacío, se conserva lo guardado.

    ``guardado``: resultado de ``estado_guardado`` para la remisión del aprendiz.
    """
    def _partes(nombre):
        campo, _, clave = nombre.partition('_')
        return campo, guardado.get(clave) or {}

    def leer_respaldo(nombre):
        valor = (leer(nombre) or '').strip()
        if valor:
            return valor
        campo, previo = _partes(nombre)
        return previo.get(campo, '')

    def leer_lista_respaldo(nombre):
        valores = [v for v in leer_lista(nombre) if v]
        if valores:
            return valores
        _campo, previo = _partes(nombre)
        return list(previo.get('escenarios') or [])

    return leer_respaldo, leer_lista_respaldo


def columnas_matriz(sugeridas_por_aprendiz, guardadas_por_aprendiz, extra=()):
    """Claves de causal para las columnas de la matriz: las sugeridas o guardadas de algún aprendiz.

    Orden: primero las que superan el umbral en más aprendices, luego el resto del catálogo.
    """
    conteo = {}
    for sugeridas in sugeridas_por_aprendiz.values():
        for causal in sugeridas:
            peso = 2 if causal.get('nivel') == 'configurada' else 1
            conteo[causal['clave']] = conteo.get(causal['clave'], 0) + peso
    for claves in guardadas_por_aprendiz.values():
        for clave in claves:
            conteo[clave] = conteo.get(clave, 0) + 2
    for clave in extra:
        if clave in CATALOGO_CAUSALES:
            conteo.setdefault(clave, 0)
    orden = list(CATALOGO_CAUSALES)
    return sorted(conteo, key=lambda clave: (-conteo[clave], orden.index(clave)))
