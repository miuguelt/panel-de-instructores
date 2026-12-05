"""Pruebas del inventario documental GD-F-004 generado por ficha."""

from __future__ import annotations

import io
from datetime import date

import openpyxl
import pytest

from app import create_app, db
from app.models.aprendiz import Aprendiz
from app.models.ficha import Ficha
from app.models.instructor import Instructor
from app.services.inventario_documental import (
    CODIGO_TRD,
    SERIE_DOCUMENTAL,
    filas_inventario,
    generar_inventario_documental,
    nombre_descarga_inventario,
)

MIMETYPE_XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


@pytest.fixture
def entorno_inventario(tmp_path):
    app = create_app({
        'TESTING': True,
        'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
        'SQLALCHEMY_ENGINE_OPTIONS': {},
        'WTF_CSRF_ENABLED': False,
        'RATELIMIT_ENABLED': False,
        'UPLOAD_FOLDER': str(tmp_path / 'uploads'),
    })
    with app.app_context():
        db.create_all()

        inst = Instructor(nombre='Miguel Tejedor', correo='miguel@sena.edu.co', rol='colaborador')
        inst.set_password('ClaveSegura123!')
        otro = Instructor(nombre='Otro Instructor', correo='otro@sena.edu.co', rol='colaborador')
        otro.set_password('ClaveSegura123!')
        db.session.add_all([inst, otro])
        db.session.flush()

        ficha = Ficha(
            codigo='3235642',
            codigo_ficha='3235642',
            codigo_programa='228118',
            nombre_programa='ANALISIS Y DESARROLLO DE SOFTWARE.',
            instructor_id=inst.id,
            fecha_inicio=date(2025, 7, 25),
            fecha_fin=date(2027, 10, 24),
            duracion_productiva_meses=6,
        )
        ficha_sin_codigo = Ficha(
            codigo='3400123',
            codigo_ficha=None,
            codigo_programa='233100',
            nombre_programa='GESTION ADMINISTRATIVA',
            instructor_id=inst.id,
            duracion_productiva_meses=6,
        )
        ficha_vacia = Ficha(
            codigo='3400999',
            codigo_ficha='3400999',
            codigo_programa='228118',
            nombre_programa='ANALISIS Y DESARROLLO DE SOFTWARE.',
            instructor_id=inst.id,
            duracion_productiva_meses=6,
        )
        db.session.add_all([ficha, ficha_sin_codigo, ficha_vacia])
        db.session.flush()

        apellidos = [
            'ZAPATA GOMEZ', 'ALVAREZ RUIZ', 'BARRERA DIAZ', 'CASTRO LEON',
            'DUARTE PEREZ', 'ESTUPIÑAN ROJAS', 'FLOREZ MORA', 'GARZON TORRES',
            'HERNANDEZ SILVA', 'ISAZA PINTO', 'JIMENEZ CRUZ', 'KELLY VEGA',
        ]
        for indice, apellido in enumerate(apellidos):
            db.session.add(Aprendiz(
                ficha_id=ficha.id,
                documento=f'10{indice:08d}',
                tipo_documento='TI' if indice == 0 else 'CC',
                nombre=f'NOMBRE{indice}',
                apellidos=apellido,
                estado='EN_FORMACION',
            ))
        db.session.add(Aprendiz(
            ficha_id=ficha_sin_codigo.id,
            documento='1000000001',
            tipo_documento='CE',
            nombre='CARMEN',
            apellidos='ROJAS',
            estado='CONDICIONADO',
        ))
        db.session.add(Aprendiz(
            ficha_id=ficha_sin_codigo.id,
            documento='1000000002',
            tipo_documento='PAS',
            nombre='DANIEL',
            apellidos='MORA',
            estado='TRASLADADO',
        ))
        db.session.commit()

        datos = {
            'app': app,
            'inst': inst,
            'otro': otro,
            'ficha': ficha,
            'ficha_sin_codigo': ficha_sin_codigo,
            'ficha_vacia': ficha_vacia,
            'ficha_id': ficha.id,
            'ficha_sin_codigo_id': ficha_sin_codigo.id,
            'ficha_vacia_id': ficha_vacia.id,
            'inst_correo': inst.correo,
            'otro_correo': otro.correo,
        }
    return datos


def _iniciar_sesion(client, correo):
    return client.post('/login', data={'correo': correo, 'password': 'ClaveSegura123!'}, follow_redirects=False)


def _abrir_libro(contenido: bytes):
    libro = openpyxl.load_workbook(io.BytesIO(contenido))
    return libro, libro['Formato GD-F-004']


def _generar(entorno, ficha_id, fecha=None):
    with entorno['app'].app_context():
        ficha = db.session.get(Ficha, ficha_id)
        aprendices = Aprendiz.query.filter_by(ficha_id=ficha_id).all()
        return generar_inventario_documental(ficha, aprendices, fecha=fecha), aprendices


def test_generar_inventario_documental_con_todos_los_aprendices(entorno_inventario):
    contenido, aprendices = _generar(entorno_inventario, entorno_inventario['ficha_id'], date(2026, 12, 4))
    libro, hoja = _abrir_libro(contenido)

    assert libro.sheetnames == ['Formato GD-F-004', 'Instrucciones']
    assert hoja['C5'].value == 'REGIONAL SANTANDER'
    assert hoja['C6'].value == 'CENTRO DE GESTIÓN AGROEMPRESARIAL DEL ORIENTE'
    assert 'GESTION EDUCATIVA Y RELACIONES CORPORATIVAS' in hoja['C7'].value
    assert hoja['F7'].value == 2026
    assert hoja['H7'].value == 'DICIEMBRE'

    # Una fila de la serie más una fila por aprendiz; el pie se desplaza sin perder combinaciones.
    total = len(aprendices) + 1
    ultima = 10 + total
    assert hoja.cell(row=11, column=3).value == SERIE_DOCUMENTAL
    assert hoja.cell(row=11, column=2).value == CODIGO_TRD
    assert hoja.cell(row=11, column=2).number_format == '@'
    assert hoja.cell(row=11, column=3).font.b is True
    for fila in range(11, ultima + 1):
        assert hoja.cell(row=fila, column=1).value == fila - 10
        assert hoja.cell(row=fila, column=2).value == CODIGO_TRD
        assert hoja.cell(row=fila, column=3).value
    assert hoja.cell(row=12, column=3).value.startswith(
        'ANALISIS Y DESARROLLO DE SOFTWARE / 3235642 - NOMBRE1 ALVAREZ RUIZ - C.C - 1000000001'
    )

    fila_pie = 19 + (total - 8)
    assert hoja.cell(row=fila_pie, column=1).value == 'NOMBRES Y APELLIDOS'
    combinaciones = {str(rango) for rango in hoja.merged_cells.ranges}
    assert f'A{fila_pie}:B{fila_pie + 1}' in combinaciones
    assert f'K{fila_pie}:N{fila_pie}' in combinaciones
    assert hoja.print_area.endswith(f'$N${fila_pie + 4}')
    assert hoja.column_dimensions['C'].width > 43
    assert len(hoja._images) == 1


def test_inventario_sin_aprendices_y_variantes_de_codigo_y_documento(entorno_inventario):
    contenido, aprendices = _generar(entorno_inventario, entorno_inventario['ficha_vacia_id'])
    assert aprendices == []
    _, hoja = _abrir_libro(contenido)
    assert hoja.cell(row=11, column=3).value == SERIE_DOCUMENTAL
    assert hoja.cell(row=19, column=1).value == 'NOMBRES Y APELLIDOS'
    assert hoja.print_area.endswith('$N$23')

    contenido, _ = _generar(entorno_inventario, entorno_inventario['ficha_sin_codigo_id'])
    _, hoja = _abrir_libro(contenido)
    filas = [hoja.cell(row=fila, column=3).value for fila in range(12, 14)]
    # Se ordena por apellidos y usa el código de la ficha cuando codigo_ficha es nulo.
    assert filas == [
        'GESTION ADMINISTRATIVA / 3400123 - DANIEL MORA - PAS - 1000000002',
        'GESTION ADMINISTRATIVA / 3400123 - CARMEN ROJAS - C.E - 1000000001',
    ]


def test_filas_inventario_ordenan_por_apellidos_y_reutilizan_el_codigo_trd(entorno_inventario):
    with entorno_inventario['app'].app_context():
        ficha = db.session.get(Ficha, entorno_inventario['ficha_id'])
        aprendices = Aprendiz.query.filter_by(ficha_id=ficha.id).all()
        filas = filas_inventario(ficha, aprendices)
        assert filas[0] == (CODIGO_TRD, SERIE_DOCUMENTAL)
        assert len(filas) == len(aprendices) + 1
        assert all(codigo == CODIGO_TRD for codigo, _ in filas)
        assert 'ALVAREZ RUIZ' in filas[1][1]
        assert filas[2][1].startswith('ANALISIS Y DESARROLLO DE SOFTWARE / 3235642 -')
        assert ' - T.I - 10' in ' '.join(texto for _, texto in filas)


def test_descarga_inventario_documental_por_ficha(entorno_inventario):
    app = entorno_inventario['app']
    client = app.test_client()
    _iniciar_sesion(client, entorno_inventario['inst_correo'])

    respuesta = client.get(
        f"/instructor/fichas/{entorno_inventario['ficha_id']}/formatos/inventario/descargar"
    )
    assert respuesta.status_code == 200
    assert respuesta.mimetype == MIMETYPE_XLSX
    assert 'GD-F-004_Inventario_Documental_Ficha_3235642.xlsx' in respuesta.headers['Content-Disposition']

    libro = openpyxl.load_workbook(io.BytesIO(respuesta.get_data()))
    hoja = libro['Formato GD-F-004']
    assert hoja.cell(row=11, column=2).value == CODIGO_TRD
    assert hoja.cell(row=11, column=3).value == SERIE_DOCUMENTAL


def test_descarga_inventario_documental_requiere_autorizacion(entorno_inventario):
    app = entorno_inventario['app']
    client = app.test_client()
    ruta = f"/instructor/fichas/{entorno_inventario['ficha_id']}/formatos/inventario/descargar"

    anonimo = client.get(ruta)
    assert anonimo.status_code == 302
    assert '/login' in anonimo.headers['Location']

    _iniciar_sesion(client, entorno_inventario['otro_correo'])
    ajeno = client.get(ruta)
    assert ajeno.status_code == 404


def test_paginas_de_formatos_ofrecen_la_descarga_del_inventario(entorno_inventario):
    app = entorno_inventario['app']
    client = app.test_client()
    _iniciar_sesion(client, entorno_inventario['inst_correo'])

    indice = client.get('/instructor/formatos')
    assert indice.status_code == 200
    indice_html = indice.get_data(as_text=True)
    assert 'GD-F-004' in indice_html
    assert f"/instructor/fichas/{entorno_inventario['ficha_id']}/formatos/inventario/descargar" in indice_html

    ficha = client.get(f"/instructor/fichas/{entorno_inventario['ficha_id']}/formatos")
    assert ficha.status_code == 200
    assert 'Descargar inventario (.xlsx)' in ficha.get_data(as_text=True)


def test_nombre_descarga_sanea_el_codigo_de_la_ficha():
    class FichaSimple:
        id = 7
        codigo = '3235642/2026'
        codigo_ficha = None

    assert nombre_descarga_inventario(FichaSimple()) == 'GD-F-004_Inventario_Documental_Ficha_3235642_2026.xlsx'
