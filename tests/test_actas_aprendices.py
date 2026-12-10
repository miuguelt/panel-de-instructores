"""Tier 1: agrupación pura de aprendices por estado para actas (sin mocks)."""

from __future__ import annotations

from types import SimpleNamespace

from app.services.actas_aprendices import (
    ORDEN_ESTADOS,
    agrupar_por_estado,
    clave_estado,
    resumen_por_estado,
)


def _ap(nombre: str, estado, documento: str = '1', tipo: str | None = 'CC'):
    return SimpleNamespace(nombre_completo=nombre, estado=estado, documento=documento, tipo_documento=tipo)


def test_clave_estado_normaliza_alias_y_vacios():
    assert clave_estado('EN') == 'EN_FORMACION'
    assert clave_estado('En formación') == 'EN_FORMACION'
    assert clave_estado('retiro voluntario') == 'RETIRO_VOLUNTARIO'
    assert clave_estado(None) == 'SIN_ESTADO'
    assert clave_estado('  ') == 'SIN_ESTADO'


def test_agrupa_en_orden_institucional_y_ordena_por_nombre():
    aprendices = [
        _ap('Zoe Ruiz', 'CANCELADO'),
        _ap('beto Díaz', 'EN'),
        _ap('Ana Pérez', 'EN FORMACION', documento='99', tipo=None),
        _ap('Carla Gil', 'CONDICIONADO'),
        _ap('Luis Mora', 'TRASLADADO'),
        _ap('Eva Sol', 'ABANDONO'),
        _ap('Sin Dato', ''),
    ]
    grupos = agrupar_por_estado(aprendices, lambda a: f'obs {a.nombre_completo}')
    assert [g['estado'] for g in grupos] == [
        'En formación',
        'Condicionado',
        'Cancelado',
        'Abandono',
        'Trasladado',
        'Sin estado registrado',
    ]
    en_formacion = grupos[0]
    assert en_formacion['cantidad'] == 2
    assert [a['nombre'] for a in en_formacion['aprendices']] == ['Ana Pérez', 'beto Díaz']
    assert en_formacion['aprendices'][0] == {'nombre': 'Ana Pérez', 'documento': 'CC 99', 'observacion': 'obs Ana Pérez'}


def test_sin_funcion_de_observacion_y_lista_vacia():
    grupos = agrupar_por_estado([_ap('Ana', 'RETIRADO')])
    assert grupos[0]['aprendices'][0]['observacion'] == ''
    assert agrupar_por_estado([]) == []


def test_orden_cubre_todos_los_estados_conocidos():
    from app.models.aprendiz import ETIQUETAS_ESTADO

    conocidos = {clave_estado(k) for k in ETIQUETAS_ESTADO}
    assert conocidos <= set(ORDEN_ESTADOS)


def test_resumen_con_porcentajes_que_suman_cien():
    grupos = agrupar_por_estado([
        _ap('A', 'EN'), _ap('B', 'EN'), _ap('C', 'EN'),
        _ap('D', 'RETIRADO'), _ap('E', 'RETIRADO'),
        _ap('F', 'CANCELADO'),
    ])
    filas = resumen_por_estado(grupos)
    assert filas == [
        {'estado': 'En formación', 'cantidad': '3', 'porcentaje': '50 %'},
        {'estado': 'Retirado', 'cantidad': '2', 'porcentaje': '33 %'},
        {'estado': 'Cancelado', 'cantidad': '1', 'porcentaje': '17 %'},
        {'estado': 'Total', 'cantidad': '6', 'porcentaje': '100 %'},
    ]


def test_resumen_tercios_reparte_residuo_y_vacio():
    grupos = agrupar_por_estado([_ap('A', 'EN'), _ap('B', 'RETIRADO'), _ap('C', 'CANCELADO')])
    porcentajes = [int(f['porcentaje'].split()[0]) for f in resumen_por_estado(grupos)[:-1]]
    assert sum(porcentajes) == 100
    assert porcentajes == [34, 33, 33]
    assert resumen_por_estado([]) == []
