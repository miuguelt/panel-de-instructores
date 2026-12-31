"""Pruebas integradas de la remisión de aprendices a comité (instructor y coordinación)."""

from __future__ import annotations

import io
import zipfile
from datetime import date, timedelta

import docx
import pytest
from PIL import Image

from app import create_app, db
from app.models.alertas import Alerta
from app.models.aprendiz import Aprendiz
from app.models.asistencia import RegistroAsistencia, SesionAsistencia
from app.models.comite import LoteRemision, RemisionComite
from app.models.corte import Corte
from app.models.ficha import Ficha
from app.models.instructor import Instructor
from app.services import remisiones_comite as servicio
from app.services.debido_proceso import ReglaDebidoProceso

CLAVE = 'ClaveSegura123!'


@pytest.fixture
def entorno(tmp_path):
    app = create_app({
        'TESTING': True,
        'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
        'SQLALCHEMY_ENGINE_OPTIONS': {},
        'WTF_CSRF_ENABLED': False,
        'UPLOAD_FOLDER': str(tmp_path / 'uploads'),
    })
    with app.app_context():
        db.create_all()
        inst = Instructor(nombre='Miguel Tejedor', correo='miguel@sena.edu.co', rol='colaborador')
        otro = Instructor(nombre='Otro Instructor', correo='otro@sena.edu.co', rol='colaborador')
        coord = Instructor(nombre='Coordinación Académica', correo='coord@sena.edu.co', rol='coordinacion')
        for usuario in (inst, otro, coord):
            usuario.set_password(CLAVE)
        db.session.add_all([inst, otro, coord])
        db.session.flush()

        ficha = Ficha(
            codigo='2931558', codigo_ficha='2931558', codigo_programa='228118',
            nombre_programa='ANÁLISIS Y DESARROLLO DE SOFTWARE', instructor_id=inst.id,
            fecha_inicio=date(2025, 2, 1), fecha_fin=date(2027, 2, 1), duracion_productiva_meses=6,
        )
        db.session.add(ficha)
        db.session.flush()
        corte = Corte(ficha_id=ficha.id, instructor_id=inst.id, nombre='Trimestre 1')
        db.session.add(corte)
        db.session.flush()

        aprendices = [
            Aprendiz(ficha_id=ficha.id, documento='1001234567', tipo_documento='CC', nombre='Laura',
                     apellidos='Gómez', estado='EN_FORMACION', correo='laura@example.com'),
            Aprendiz(ficha_id=ficha.id, documento='1009876543', tipo_documento='CC', nombre='Carlos',
                     apellidos='Pérez', estado='EN_FORMACION'),
            Aprendiz(ficha_id=ficha.id, documento='1005555555', tipo_documento='CC', nombre='Ana',
                     apellidos='Ruiz', estado='EN_FORMACION'),
        ]
        db.session.add_all(aprendices)
        db.session.flush()

        inicio = date.today() - timedelta(days=30)
        for indice in range(4):
            sesion = SesionAsistencia(ficha_id=ficha.id, corte_id=corte.id, fecha=inicio + timedelta(days=indice))
            db.session.add(sesion)
            db.session.flush()
            for aprendiz in aprendices:
                estado = 'FALTA' if aprendiz.apellidos != 'Ruiz' and indice > 0 else 'ASISTE'
                db.session.add(RegistroAsistencia(sesion_id=sesion.id, aprendiz_id=aprendiz.id, estado=estado))
        db.session.add(Alerta(
            ficha_id=ficha.id, aprendiz_id=aprendices[0].id, tipo='inasistencia', nivel='roja',
            titulo='Tres fallas', mensaje='Tres fallas consecutivas.', estado='activa',
        ))
        db.session.commit()
        yield {
            'app': app, 'ficha_id': ficha.id, 'inst': inst.correo, 'otro': otro.correo,
            'coord': coord.correo, 'aprendices': [a.id for a in aprendices],
        }
        db.session.remove()
        db.drop_all()


def _login(app, correo):
    client = app.test_client()
    resp = client.post('/login', data={'correo': correo, 'password': CLAVE})
    assert resp.status_code in (302, 303)
    return client


def _png():
    salida = io.BytesIO()
    Image.new('RGB', (40, 30), (200, 40, 40)).save(salida, format='PNG')
    salida.seek(0)
    return salida


def _completar(client, remision_id):
    resp = client.post(f'/instructor/comite/remisiones/{remision_id}/guardar', data={
        'causal_auto': ['desercion_consecutivas'],
        'precision_desercion_consecutivas': 'No respondió a las llamadas ni al correo institucional.',
        'manual_clave': ['otra_causal'],
        'manual_descripcion': ['El aprendiz dejó de presentar los avances del proyecto formativo.'],
        'relato_hechos': 'El aprendiz faltó tres sesiones seguidas sin presentar excusa ni comunicarse con el equipo.',
        'soportes_texto': 'Listas de asistencia del trimestre.',
        'lugar': 'Málaga',
    })
    assert resp.status_code == 302


def test_flujo_individual_completo(entorno):
    app = entorno['app']
    ficha_id, laura = entorno['ficha_id'], entorno['aprendices'][0]
    client = _login(app, entorno['inst'])

    casos = client.get(f'/instructor/fichas/{ficha_id}/casos-seguimiento')
    assert casos.status_code == 200
    pagina = client.get(f'/instructor/fichas/{ficha_id}/alertas')
    assert pagina.status_code == 200
    assert 'Enviar a comité' in pagina.get_data(as_text=True)

    resp = client.post(f'/instructor/fichas/{ficha_id}/comite/remitir', data={'aprendiz_id': [str(laura)]})
    assert resp.status_code == 302
    with app.app_context():
        remision = RemisionComite.query.filter_by(aprendiz_id=laura).one()
        rid = remision.id
        assert remision.estado == 'borrador'
        assert 'desercion_consecutivas' in {c.clave for c in remision.causales}

    editor = client.get(f'/instructor/comite/remisiones/{rid}')
    assert editor.status_code == 200
    html = editor.get_data(as_text=True)
    assert 'Radicar' in html and 'pantallazo' in html.lower()

    # Una segunda remisión del mismo aprendiz abre el expediente existente.
    repetida = client.post(f'/instructor/fichas/{ficha_id}/comite/remitir', data={'aprendiz_id': [str(laura)]})
    assert repetida.headers['Location'].endswith(f'/instructor/comite/remisiones/{rid}')

    _completar(client, rid)
    assert client.post(f'/instructor/comite/remisiones/{rid}/evidencias', data={
        'imagen': (_png(), 'pantallazo.png'), 'descripcion': 'Chat sin respuesta del aprendiz',
    }, content_type='multipart/form-data').status_code == 302
    assert client.post(f'/instructor/comite/remisiones/{rid}/enlaces', data={
        'url': 'https://drive.google.com/soporte', 'descripcion': 'Carpeta de soportes',
    }).status_code == 302
    with app.app_context():
        remision = db.session.get(RemisionComite, rid)
        assert len(remision.evidencias) == 2
        assert [c.origen for c in remision.causales].count('manual') == 1
        evidencia_id = next(e.id for e in remision.evidencias if e.tipo == 'imagen')
    imagen = client.get(f'/instructor/comite/remisiones/{rid}/evidencias/{evidencia_id}')
    assert imagen.status_code == 200 and imagen.mimetype.startswith('image/')

    borrador = client.get(f'/instructor/comite/remisiones/{rid}/formato.docx')
    assert borrador.status_code == 200
    assert 'BORRADOR_' in borrador.headers['Content-Disposition']
    texto = '\n'.join(p.text for p in docx.Document(io.BytesIO(borrador.data)).paragraphs)
    assert 'FUNDAMENTO NORMATIVO' in texto and 'SOLICITUD' in texto

    assert client.post(f'/instructor/comite/remisiones/{rid}/radicar').status_code == 302
    with app.app_context():
        remision = db.session.get(RemisionComite, rid)
        assert remision.estado == 'radicada'
        assert remision.documento_sha256 and remision.documento_ruta
        alerta = Alerta.query.filter_by(aprendiz_id=laura, titulo='Tres fallas').one()
        assert alerta.remision_id == rid and alerta.estado == 'escalada_comite'
    expediente = client.get(f'/instructor/comite/remisiones/{rid}')
    assert expediente.status_code == 200 and 'Registrar citación' not in expediente.get_data(as_text=True)
    radicado = client.get(f'/instructor/comite/remisiones/{rid}/formato.docx')
    assert radicado.status_code == 200 and 'BORRADOR_' not in radicado.headers['Content-Disposition']

    pestana = client.get(f'/instructor/fichas/{ficha_id}/comite')
    assert pestana.status_code == 200 and 'Gómez' in pestana.get_data(as_text=True)

    # Coordinación: bandeja, detalle, citación, decisión y salida del comité.
    coord = _login(app, entorno['coord'])
    bandeja = coord.get('/coordinacion/comite')
    assert bandeja.status_code == 200 and 'Gómez' in bandeja.get_data(as_text=True)
    assert coord.get('/coordinacion/comite?estado=vencidas').status_code == 200
    detalle = coord.get(f'/coordinacion/comite/{rid}')
    assert detalle.status_code == 200 and '2931558' in detalle.get_data(as_text=True)

    hoy = date.today()
    coord.post(f'/instructor/comite/remisiones/{rid}/citar', data={
        'fecha_citacion': hoy.isoformat(), 'lugar_hora': 'Sala 2, 8:00 a. m.', 'volver': 'coordinacion'})
    resp = coord.post(f'/instructor/comite/remisiones/{rid}/decidir', data={
        'decision': 'plan_concertado', 'acta': 'ACTA-15', 'detalle': 'Se concierta un plan de mejoramiento.',
        'condiciones': 'Asistir a todas las sesiones y entregar las evidencias atrasadas.',
        'fecha_limite': (hoy + timedelta(days=30)).isoformat(), 'fecha_decision': hoy.isoformat(),
        'volver': 'coordinacion'})
    assert resp.headers['Location'].endswith(f'/coordinacion/comite/{rid}')
    with app.app_context():
        assert db.session.get(RemisionComite, rid).estado == 'en_cumplimiento'

    assert client.post(f'/instructor/comite/remisiones/{rid}/cerrar', data={
        'tipo_cierre': 'cumplio', 'motivo': 'Intento sin competencia.'}).status_code == 403
    assert coord.post(f'/instructor/comite/remisiones/{rid}/cerrar', data={
        'tipo_cierre': 'cumplio', 'motivo': 'Cumplió el plan concertado en su totalidad.'}).status_code == 302
    with app.app_context():
        remision = db.session.get(RemisionComite, rid)
        assert remision.estado == 'cerrada'
        acciones = [e.accion for e in remision.eventos]
        assert acciones[0] == 'creada' and acciones[-1] == 'cerrada'
        assert Alerta.query.filter_by(aprendiz_id=laura, titulo='Tres fallas').one().estado != 'escalada_comite'
    assert client.get(f'/instructor/fichas/{ficha_id}/comite?vista=cerradas').status_code == 200
    assert client.get(f'/instructor/comite/remisiones/{rid}').status_code == 200
    assert coord.get('/coordinacion/comite?estado=cerradas').status_code == 200


def test_remision_masiva_y_zip(entorno):
    app = entorno['app']
    ficha_id = entorno['ficha_id']
    client = _login(app, entorno['inst'])
    resp = client.post(f'/instructor/fichas/{ficha_id}/comite/remitir',
                       data={'aprendiz_id': [str(i) for i in entorno['aprendices'][:2]]})
    assert resp.status_code == 302 and '/comite/lotes/' in resp.headers['Location']
    with app.app_context():
        lote = LoteRemision.query.one()
        lote_id = lote.id
        ids = [r.id for r in lote.remisiones]
        assert len(ids) == 2 and lote.relato_comun
    assert client.get(f'/instructor/comite/lotes/{lote_id}').status_code == 200

    for rid in ids:
        _completar(client, rid)
    client.post(f'/instructor/comite/lotes/{lote_id}/guardar', data={'relato_comun': 'Relato común del grupo.'})
    masivo = client.get(f'/instructor/comite/lotes/{lote_id}/formato.docx')
    assert masivo.status_code == 200
    documento = docx.Document(io.BytesIO(masivo.data))
    texto = '\n'.join(p.text for p in documento.paragraphs)
    assert 'Resumen de causales por aprendiz' in texto
    celdas = '\n'.join(c.text for t in documento.tables for f in t.rows for c in f.cells)
    assert celdas.index('GÓMEZ') < celdas.index('PÉREZ')

    paquete = client.get(f'/instructor/comite/lotes/{lote_id}/individuales.zip')
    assert paquete.status_code == 200
    assert len(zipfile.ZipFile(io.BytesIO(paquete.data)).namelist()) == 2

    assert client.post(f'/instructor/comite/lotes/{lote_id}/radicar').status_code == 302
    with app.app_context():
        remisiones = db.session.get(LoteRemision, lote_id).remisiones
        assert {r.estado for r in remisiones} == {'radicada'}
        assert len({r.documento_sha256 for r in remisiones}) == 1

    # Volver a remitir a los mismos no duplica.
    resp = client.post(f'/instructor/fichas/{ficha_id}/comite/remitir',
                       data={'aprendiz_id': [str(i) for i in entorno['aprendices'][:2]]})
    assert resp.headers['Location'].endswith(f'/instructor/fichas/{ficha_id}/comite')


def test_permisos(entorno):
    app = entorno['app']
    ficha_id, laura = entorno['ficha_id'], entorno['aprendices'][0]
    dueno = _login(app, entorno['inst'])
    dueno.post(f'/instructor/fichas/{ficha_id}/comite/remitir', data={'aprendiz_id': [str(laura)]})
    with app.app_context():
        rid = RemisionComite.query.one().id

    ajeno = _login(app, entorno['otro'])
    assert ajeno.get(f'/instructor/comite/remisiones/{rid}').status_code == 404
    assert ajeno.get(f'/instructor/fichas/{ficha_id}/comite').status_code == 404
    assert ajeno.post(f'/instructor/fichas/{ficha_id}/comite/remitir',
                      data={'aprendiz_id': [str(laura)]}).status_code == 404
    assert ajeno.get('/coordinacion/comite').status_code in (302, 403)

    anonimo = app.test_client()
    assert anonimo.get(f'/instructor/comite/remisiones/{rid}').status_code == 302

    # Sin selección vuelve a alertas con aviso.
    vacio = dueno.post(f'/instructor/fichas/{ficha_id}/comite/remitir', data={})
    assert vacio.headers['Location'].endswith(f'/instructor/fichas/{ficha_id}/alertas')


def test_reglas_del_servicio(entorno):
    app = entorno['app']
    with app.app_context():
        ficha = db.session.get(Ficha, entorno['ficha_id'])
        laura = db.session.get(Aprendiz, entorno['aprendices'][0])
        inst = Instructor.query.filter_by(correo=entorno['inst']).one()
        remision = servicio.crear_borrador(ficha, laura, inst.id, [], relato='')
        db.session.commit()

        problemas = servicio.validar_para_radicar(remision)
        assert len(problemas) == 2
        with pytest.raises(ReglaDebidoProceso):
            servicio.crear_borrador(ficha, laura, inst.id, [])
        with pytest.raises(ReglaDebidoProceso):
            servicio.registrar_citacion(remision, date.today(), 'Sala', inst.id)
        with pytest.raises(ReglaDebidoProceso):
            servicio.anular(remision, 'corto', inst.id)
        with pytest.raises(ReglaDebidoProceso):
            servicio.agregar_enlace(remision, 'ftp://servidor/archivo', 'Soporte', inst.id)

        servicio.anular(remision, 'Remisión creada por error de digitación.', inst.id)
        db.session.commit()
        assert remision.estado == 'anulada'
        # Anulada, ya no bloquea una nueva remisión.
        nueva = servicio.crear_borrador(ficha, laura, inst.id, [])
        assert nueva.id != remision.id


def test_eliminar_evidencia_retira_archivo_y_respeta_el_estado(entorno):
    from pathlib import Path

    from app.models.comite import RemisionEvento

    app = entorno['app']
    ficha_id, laura = entorno['ficha_id'], entorno['aprendices'][0]
    client = _login(app, entorno['inst'])
    client.post(f'/instructor/fichas/{ficha_id}/comite/remitir', data={'aprendiz_id': [str(laura)]})
    with app.app_context():
        rid = RemisionComite.query.filter_by(aprendiz_id=laura).one().id
    client.post(f'/instructor/comite/remisiones/{rid}/evidencias', data={
        'imagen': (_png(), 'pantallazo.png'), 'descripcion': 'Chat sin respuesta del aprendiz',
    }, content_type='multipart/form-data')
    client.post(f'/instructor/comite/remisiones/{rid}/enlaces', data={
        'url': 'https://drive.google.com/soporte', 'descripcion': 'Carpeta de soportes',
    })
    carpeta = Path(app.config['UPLOAD_FOLDER'])
    archivos = lambda: [p for p in carpeta.rglob('*') if p.is_file() and p.suffix == '.png']
    assert len(archivos()) == 1
    with app.app_context():
        remision = db.session.get(RemisionComite, rid)
        imagen_id = next(e.id for e in remision.evidencias if e.tipo == 'imagen')
        enlace_id = next(e.id for e in remision.evidencias if e.tipo != 'imagen')

    url = f'/instructor/comite/remisiones/{rid}/evidencias/{{}}/eliminar'
    resp = client.post(url.format(imagen_id))
    assert resp.status_code == 302
    assert resp.headers['Location'].endswith(f'/instructor/comite/remisiones/{rid}')
    assert archivos() == [], 'el archivo de la imagen se borra del almacenamiento'
    with app.app_context():
        remision = db.session.get(RemisionComite, rid)
        assert [e.id for e in remision.evidencias] == [enlace_id]
        evento = RemisionEvento.query.filter_by(remision_id=rid, accion='evidencia_retirada').one()
        assert evento.nota == 'Chat sin respuesta del aprendiz'

    # A support that does not belong to the referral is rejected without changes.
    assert client.post(url.format(999999)).status_code == 302
    with app.app_context():
        assert len(db.session.get(RemisionComite, rid).evidencias) == 1

    # Once filed, the evidence can no longer be removed.
    _completar(client, rid)
    assert client.post(f'/instructor/comite/remisiones/{rid}/radicar').status_code == 302
    client.post(url.format(enlace_id))
    with app.app_context():
        remision = db.session.get(RemisionComite, rid)
        assert remision.estado == 'radicada'
        assert [e.id for e in remision.evidencias] == [enlace_id]
