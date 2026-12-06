"""Pruebas de la hoja de control GD-F-003 por aprendiz y del paquete ZIP."""

from __future__ import annotations

import io
import zipfile
from datetime import date

import openpyxl
import pytest

from app import create_app, db
from app.models.aprendiz import Aprendiz
from app.models.ficha import Ficha
from app.models.instructor import Instructor
from app.services.hoja_control import (
    CELDA_EXPEDIENTE,
    generar_hoja_control,
    ruta_plantilla_gd_f_003,
)

MIMETYPE_XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
MIMETYPE_ZIP = 'application/zip'


@pytest.fixture
def entorno_hoja_control(tmp_path):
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
        ficha_larga = Ficha(
            codigo='3410511',
            codigo_ficha='3410511',
            codigo_programa='233100',
            nombre_programa=(
                'IMPLEMENTACION DE INFRAESTRUCTURA DE TECNOLOGIAS DE LA INFORMACION Y LAS '
                'COMUNICACIONES EN AMBIENTES DE FORMACION PRESENCIAL Y VIRTUAL'
            ),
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
        db.session.add_all([ficha, ficha_larga, ficha_vacia])
        db.session.flush()

        db.session.add_all([
            Aprendiz(
                ficha_id=ficha.id, documento='1005248950', tipo_documento='CC',
                nombre='CRISTIAN YESID', apellidos='MUÑOZ QUIROGA', estado='EN_FORMACION',
            ),
            Aprendiz(
                ficha_id=ficha.id, documento='1096906564', tipo_documento='TI',
                nombre='ERICK MOISES', apellidos='BENAVIDES DIAZ', estado='EN_FORMACION',
            ),
            Aprendiz(
                ficha_id=ficha.id, documento='74244824', tipo_documento='CC',
                nombre='ROLAND SCHNEIDER', apellidos='BELTRAN SAAVEDRA', estado='CANCELADO',
            ),
        ])
        db.session.add(Aprendiz(
            ficha_id=ficha_larga.id, documento='1097990095', tipo_documento='CC',
            nombre='KAREN LISETH APELLIDO COMPUESTO', apellidos='RUGELES GARCIA Y CASTILLO',
            estado='EN_FORMACION',
        ))

        aprendiz_ids = [
            aprendiz.id for aprendiz in Aprendiz.query.filter_by(ficha_id=ficha.id).all()
        ]
        db.session.commit()

        datos = {
            'app': app,
            'ficha_id': ficha.id,
            'ficha_larga_id': ficha_larga.id,
            'ficha_vacia_id': ficha_vacia.id,
            'aprendiz_ids': aprendiz_ids,
            'inst_correo': inst.correo,
            'otro_correo': otro.correo,
        }
    return datos


def _iniciar_sesion(client, correo):
    return client.post('/login', data={'correo': correo, 'password': 'ClaveSegura123!'}, follow_redirects=False)


def _abrir_hoja(contenido: bytes):
    libro = openpyxl.load_workbook(io.BytesIO(contenido))
    return libro, libro['Formato GD-F-003']


def test_plantilla_gd_f_003_sin_expediente_de_ejemplo():
    libro = openpyxl.load_workbook(ruta_plantilla_gd_f_003())
    hoja = libro['Formato GD-F-003']
    assert hoja[CELDA_EXPEDIENTE].value is None
    assert hoja['D6'].value.strip() == 'REGIONAL SANTANDER'
    assert hoja['I9'].value == '68.9546.4-37'


def test_generar_hoja_control_diligencia_solo_el_expediente(entorno_hoja_control):
    with entorno_hoja_control['app'].app_context():
        ficha = db.session.get(Ficha, entorno_hoja_control['ficha_id'])
        aprendiz = db.session.get(Aprendiz, entorno_hoja_control['aprendiz_ids'][0])
        esperado = (
            'ANALISIS Y DESARROLLO DE SOFTWARE / 3235642 - '
            f'{aprendiz.nombre} {aprendiz.apellidos} - C.C - {aprendiz.documento}'
        )
        contenido = generar_hoja_control(ficha, aprendiz)

    libro, hoja = _abrir_hoja(contenido)
    assert libro.sheetnames == ['Formato GD-F-003', 'Instrucciones']
    assert hoja[CELDA_EXPEDIENTE].value == esperado
    assert hoja[CELDA_EXPEDIENTE].alignment.wrap_text is True
    assert hoja['D6'].value.strip() == 'REGIONAL SANTANDER'
    assert hoja['D9'].value == 'HISTORIAS ACADÉMICAS'
    assert hoja['I9'].value == '68.9546.4-37'
    assert hoja['A1'].value is None
    assert hoja['B33'].value.startswith('NOMBRES Y APELLIDOS DEL RESPONSABLE')
    assert str(hoja.print_area).endswith('$B$2:$J$33')
    assert len(hoja._images) == 1
    assert hoja.sheet_properties.pageSetUpPr.fitToPage is True
    assert hoja.page_setup.fitToWidth == 1
    assert hoja.page_setup.fitToHeight == 1
    # La fecha de ingreso y el detalle documental quedan para diligenciamiento manual.
    assert hoja['B14'].value is None


def test_hoja_control_amplia_la_fila_cuando_el_expediente_es_muy_largo(entorno_hoja_control):
    with entorno_hoja_control['app'].app_context():
        ficha = db.session.get(Ficha, entorno_hoja_control['ficha_larga_id'])
        aprendiz = Aprendiz.query.filter_by(ficha_id=ficha.id).first()
        from app.services.hoja_control import generar_hoja_control
        contenido = generar_hoja_control(ficha, aprendiz)
        texto = ficha.nombre_programa

    _, hoja = _abrir_hoja(contenido)
    assert texto in hoja[CELDA_EXPEDIENTE].value
    assert hoja[CELDA_EXPEDIENTE].value.startswith('IMPLEMENTACION DE INFRAESTRUCTURA')
    assert len(hoja[CELDA_EXPEDIENTE].value) > 210
    assert hoja.row_dimensions[11].height > 32.25


def test_nombre_de_descarga_sin_acentos_ni_espacios(entorno_hoja_control):
    from app.services.hoja_control import nombre_descarga_hoja_control, nombre_descarga_paquete

    with entorno_hoja_control['app'].app_context():
        aprendiz = db.session.get(Aprendiz, entorno_hoja_control['aprendiz_ids'][0])
        ficha = db.session.get(Ficha, entorno_hoja_control['ficha_id'])
        nombre = nombre_descarga_hoja_control(aprendiz)
        paquete = nombre_descarga_paquete(ficha)

    assert nombre == 'GD-F-003_Hoja_Control_CRISTIAN_YESID_MUNOZ_QUIROGA_CC_1005248950.xlsx'
    assert ' ' not in nombre and 'Ñ' not in nombre
    assert paquete == 'GD-F-003_Hojas_Control_Ficha_3235642.zip'


def test_paquete_zip_trae_una_hoja_por_aprendiz(entorno_hoja_control):
    from app.services.hoja_control import generar_paquete_hojas_control

    with entorno_hoja_control['app'].app_context():
        ficha = db.session.get(Ficha, entorno_hoja_control['ficha_id'])
        aprendices = Aprendiz.query.filter_by(ficha_id=ficha.id).all()
        contenido = generar_paquete_hojas_control(ficha, aprendices)
        documentos = {aprendiz.documento for aprendiz in aprendices}

    paquete = zipfile.ZipFile(io.BytesIO(contenido))
    nombres = paquete.namelist()
    assert len(nombres) == len(documentos) == 3
    assert len(set(nombres)) == len(nombres)
    assert all(nombre.endswith('.xlsx') for nombre in nombres)
    for nombre in nombres:
        _, hoja = _abrir_hoja(paquete.read(nombre))
        assert any(documento in hoja[CELDA_EXPEDIENTE].value for documento in documentos)


def test_descarga_hoja_control_individual(entorno_hoja_control):
    app = entorno_hoja_control['app']
    client = app.test_client()
    _iniciar_sesion(client, entorno_hoja_control['inst_correo'])

    aprendiz_id = entorno_hoja_control['aprendiz_ids'][0]
    respuesta = client.get(
        f"/instructor/fichas/{entorno_hoja_control['ficha_id']}/formatos/"
        f"hoja-control/{aprendiz_id}/descargar"
    )
    assert respuesta.status_code == 200
    assert respuesta.mimetype == MIMETYPE_XLSX
    assert 'GD-F-003_Hoja_Control_' in respuesta.headers['Content-Disposition']

    _, hoja = _abrir_hoja(respuesta.get_data())
    assert 'MUÑOZ QUIROGA' in hoja[CELDA_EXPEDIENTE].value


def test_descarga_hoja_control_de_otra_ficha_no_existe(entorno_hoja_control):
    app = entorno_hoja_control['app']
    client = app.test_client()
    _iniciar_sesion(client, entorno_hoja_control['inst_correo'])
    aprendiz_id = entorno_hoja_control['aprendiz_ids'][0]
    respuesta = client.get(
        f"/instructor/fichas/{entorno_hoja_control['ficha_larga_id']}/formatos/"
        f"hoja-control/{aprendiz_id}/descargar"
    )
    assert respuesta.status_code == 404


def test_descarga_paquete_de_la_ficha(entorno_hoja_control):
    app = entorno_hoja_control['app']
    client = app.test_client()
    _iniciar_sesion(client, entorno_hoja_control['inst_correo'])
    respuesta = client.get(
        f"/instructor/fichas/{entorno_hoja_control['ficha_id']}/formatos/"
        'hoja-control/paquete/descargar'
    )
    assert respuesta.status_code == 200
    assert respuesta.mimetype == MIMETYPE_ZIP
    assert respuesta.headers['Content-Disposition'].endswith('.zip')
    assert len(zipfile.ZipFile(io.BytesIO(respuesta.get_data())).namelist()) == 3


def test_paquete_de_ficha_sin_aprendices_redirige(entorno_hoja_control):
    app = entorno_hoja_control['app']
    client = app.test_client()
    _iniciar_sesion(client, entorno_hoja_control['inst_correo'])
    respuesta = client.get(
        f"/instructor/fichas/{entorno_hoja_control['ficha_vacia_id']}/formatos/"
        'hoja-control/paquete/descargar',
        follow_redirects=False,
    )
    assert respuesta.status_code == 302
    assert f"/instructor/fichas/{entorno_hoja_control['ficha_vacia_id']}/formatos" in respuesta.headers['Location']


def test_formatos_documentales_sin_plantilla_avisan_y_redirigen(entorno_hoja_control, monkeypatch):
    """Si falta la plantilla en disco, las tres descargas avisan en vez de fallar con 500."""
    from pathlib import Path

    from app.services import hoja_control, inventario_documental

    app = entorno_hoja_control['app']
    client = app.test_client()
    _iniciar_sesion(client, entorno_hoja_control['inst_correo'])

    faltante = Path(app.config['UPLOAD_FOLDER']) / 'plantilla-ausente.xlsx'
    monkeypatch.setattr(hoja_control, 'ruta_plantilla_gd_f_003', lambda: faltante)
    monkeypatch.setattr(inventario_documental, 'ruta_plantilla_gd_f_004', lambda: faltante)

    ficha_id = entorno_hoja_control['ficha_id']
    aprendiz_id = entorno_hoja_control['aprendiz_ids'][0]
    destino = f'/instructor/fichas/{ficha_id}/formatos'
    rutas = (
        f'/instructor/fichas/{ficha_id}/formatos/hoja-control/{aprendiz_id}/descargar',
        f'/instructor/fichas/{ficha_id}/formatos/hoja-control/paquete/descargar',
        f'/instructor/fichas/{ficha_id}/formatos/inventario/descargar',
    )
    for ruta in rutas:
        respuesta = client.get(ruta, follow_redirects=False)
        assert respuesta.status_code == 302, ruta
        assert destino in respuesta.headers['Location'], ruta


def test_hoja_control_requiere_autorizacion(entorno_hoja_control):
    app = entorno_hoja_control['app']
    client = app.test_client()
    aprendiz_id = entorno_hoja_control['aprendiz_ids'][0]
    ruta_individual = (
        f"/instructor/fichas/{entorno_hoja_control['ficha_id']}/formatos/"
        f"hoja-control/{aprendiz_id}/descargar"
    )
    ruta_paquete = (
        f"/instructor/fichas/{entorno_hoja_control['ficha_id']}/formatos/"
        'hoja-control/paquete/descargar'
    )

    anonimo = client.get(ruta_individual)
    assert anonimo.status_code == 302
    assert '/login' in anonimo.headers['Location']

    _iniciar_sesion(client, entorno_hoja_control['otro_correo'])
    assert client.get(ruta_individual).status_code == 404
    assert client.get(ruta_paquete).status_code == 404


def test_paginas_de_formatos_ofrecen_la_hoja_de_control(entorno_hoja_control):
    app = entorno_hoja_control['app']
    client = app.test_client()
    _iniciar_sesion(client, entorno_hoja_control['inst_correo'])

    indice = client.get('/instructor/formatos').get_data(as_text=True)
    assert 'GD-F-003 (.zip)' in indice
    assert 'GD-F-003 V04' in indice

    ficha = client.get(
        f"/instructor/fichas/{entorno_hoja_control['ficha_id']}/formatos"
    ).get_data(as_text=True)
    assert 'Descargar paquete (.zip)' in ficha
    assert 'Descargar hoja de control por aprendiz' in ficha
    assert f"formatos/hoja-control/{entorno_hoja_control['aprendiz_ids'][0]}/descargar" in ficha
    assert 'data-zip-preparar-url=' in indice
    assert 'data-zip-preparar-url=' in ficha
    assert 'formatos_descarga.js' in indice
    assert 'formatos_descarga.js' in ficha


def test_cache_en_disco_reutiliza_paquete_y_limpia_version_obsoleta(entorno_hoja_control, tmp_path):
    from app.services.hoja_control import obtener_o_generar_paquete_hojas_control

    cache_dir = tmp_path / 'cache_formatos'
    with entorno_hoja_control['app'].app_context():
        ficha = db.session.get(Ficha, entorno_hoja_control['ficha_id'])
        aprendices = Aprendiz.query.filter_by(ficha_id=ficha.id).all()

        ruta_1, desde_cache_1 = obtener_o_generar_paquete_hojas_control(ficha, aprendices, cache_dir)
        assert desde_cache_1 is False
        assert ruta_1.is_file()

        ruta_2, desde_cache_2 = obtener_o_generar_paquete_hojas_control(ficha, aprendices, cache_dir)
        assert desde_cache_2 is True
        assert ruta_2 == ruta_1

        aprendices[0].nombre = 'NOMBRE ACTUALIZADO'
        ruta_3, desde_cache_3 = obtener_o_generar_paquete_hojas_control(ficha, aprendices, cache_dir)
        assert desde_cache_3 is False
        assert ruta_3 != ruta_1
        assert ruta_3.is_file()
        assert not ruta_1.exists()


def test_endpoint_preparar_paquete_usa_cache_y_valida_errores(entorno_hoja_control, monkeypatch, tmp_path):
    from pathlib import Path
    from app.services import hoja_control

    app = entorno_hoja_control['app']
    monkeypatch.setattr(app, 'instance_path', str(tmp_path / 'instance'))
    client = app.test_client()
    _iniciar_sesion(client, entorno_hoja_control['inst_correo'])

    ficha_id = entorno_hoja_control['ficha_id']
    url_preparar = f'/instructor/fichas/{ficha_id}/formatos/hoja-control/paquete/preparar'

    r1 = client.post(url_preparar)
    assert r1.status_code == 200
    d1 = r1.get_json()
    assert d1['ok'] is True
    assert d1['desde_cache'] is False
    assert d1['url_descarga'].endswith('/hoja-control/paquete/descargar')

    r2 = client.post(url_preparar)
    assert r2.status_code == 200
    d2 = r2.get_json()
    assert d2['ok'] is True
    assert d2['desde_cache'] is True

    r_vacia = client.post(
        f"/instructor/fichas/{entorno_hoja_control['ficha_vacia_id']}/formatos/"
        'hoja-control/paquete/preparar'
    )
    assert r_vacia.status_code == 400
    assert r_vacia.get_json()['ok'] is False

    faltante = Path(app.config['UPLOAD_FOLDER']) / 'no-existe.xlsx'
    monkeypatch.setattr(hoja_control, 'ruta_plantilla_gd_f_003', lambda: faltante)
    r_sin_plantilla = client.post(url_preparar)
    assert r_sin_plantilla.status_code == 404
    assert r_sin_plantilla.get_json()['ok'] is False

    _iniciar_sesion(client, entorno_hoja_control['otro_correo'])
    assert client.post(url_preparar).status_code == 404


def test_preparar_y_descargar_usa_respaldo_si_instance_no_es_escribible(entorno_hoja_control, monkeypatch, tmp_path):
    from pathlib import Path
    from app.routes.formatos import documentales

    app = entorno_hoja_control['app']
    instance_bloqueada = tmp_path / 'instance_solo_lectura'
    monkeypatch.setattr(app, 'instance_path', str(instance_bloqueada))

    original_probe = documentales._es_directorio_escribible

    def _probe_con_instance_bloqueada(ruta: Path) -> bool:
        if ruta == instance_bloqueada / 'cache' / 'formatos':
            return False
        return original_probe(ruta)

    monkeypatch.setattr(documentales, '_es_directorio_escribible', _probe_con_instance_bloqueada)

    client = app.test_client()
    _iniciar_sesion(client, entorno_hoja_control['inst_correo'])
    ficha_id = entorno_hoja_control['ficha_id']

    resp_prep = client.post(f'/instructor/fichas/{ficha_id}/formatos/hoja-control/paquete/preparar')
    assert resp_prep.status_code == 200
    datos = resp_prep.get_json()
    assert datos['ok'] is True
    assert datos['desde_cache'] is False

    cache_respaldo = Path(app.config['UPLOAD_FOLDER']) / '.cache' / 'formatos'
    zips = list(cache_respaldo.glob('gd_f_003_ficha_*.zip'))
    assert len(zips) == 1

    resp_desc = client.get(datos['url_descarga'])
    assert resp_desc.status_code == 200
    with zipfile.ZipFile(io.BytesIO(resp_desc.data)) as zf:
        assert len(zf.namelist()) == 3


def test_preparar_paquete_devuelve_json_controlado_si_falla_generacion(entorno_hoja_control, monkeypatch):
    from app.routes.formatos import documentales

    app = entorno_hoja_control['app']

    def _fallar(*_args, **_kwargs):
        raise PermissionError('sin permiso en disco')

    monkeypatch.setattr(documentales, 'obtener_o_generar_paquete_hojas_control', _fallar)
    client = app.test_client()
    _iniciar_sesion(client, entorno_hoja_control['inst_correo'])

    ficha_id = entorno_hoja_control['ficha_id']
    resp = client.post(f'/instructor/fichas/{ficha_id}/formatos/hoja-control/paquete/preparar')
    assert resp.status_code == 500
    datos = resp.get_json()
    assert datos['ok'] is False
    assert 'No fue posible generar el paquete ZIP' in datos['error']


def test_preparar_paquete_con_csrf_expirado_responde_json(tmp_path):
    app = create_app({
        'TESTING': True,
        'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
        'SQLALCHEMY_ENGINE_OPTIONS': {},
        'WTF_CSRF_ENABLED': True,
        'RATELIMIT_ENABLED': False,
        'UPLOAD_FOLDER': str(tmp_path / 'uploads'),
    })
    with app.app_context():
        db.create_all()
        inst = Instructor(nombre='Instructor CSRF', correo='csrf@sena.edu.co', rol='colaborador')
        inst.set_password('ClaveSegura123!')
        db.session.add(inst)
        db.session.flush()
        ficha = Ficha(
            codigo='3235999',
            codigo_ficha='3235999',
            codigo_programa='228118',
            nombre_programa='ADSO',
            instructor_id=inst.id,
            duracion_productiva_meses=6,
        )
        db.session.add(ficha)
        db.session.commit()
        ficha_id = ficha.id
        inst_id = inst.id

    client = app.test_client()
    with client.session_transaction() as sess:
        sess['_user_id'] = str(inst_id)
        sess['_fresh'] = True

    resp = client.post(
        f'/instructor/fichas/{ficha_id}/formatos/hoja-control/paquete/preparar',
        headers={'X-Requested-With': 'XMLHttpRequest', 'Accept': 'application/json'},
    )
    assert resp.status_code == 400
    datos = resp.get_json()
    assert datos['ok'] is False
    assert datos['reload'] is True
    assert datos['error']


def test_hoja_control_sanitiza_caracteres_de_control_xml():
    class _FichaStub:
        nombre_programa = 'ANALISIS Y DESARROLLO DE SOFTWARE'
        codigo_ficha = '3235642'
        codigo = '3235642'

    class _AprendizStub:
        nombre = 'ANA\x00\x0b MARIA'
        apellidos = 'LOPEZ\x1f & RUIZ'
        tipo_documento = 'CC'
        documento = '12345678'

    contenido = generar_hoja_control(_FichaStub(), _AprendizStub())
    libro = openpyxl.load_workbook(io.BytesIO(contenido))
    valor = libro.active[CELDA_EXPEDIENTE].value
    assert '\x00' not in valor
    assert '\x0b' not in valor
    assert '\x1f' not in valor
    assert 'ANA MARIA LOPEZ & RUIZ' in valor
