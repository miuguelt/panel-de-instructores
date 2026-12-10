"""Pruebas de servicios asíncronos: outbox SMTP, nueva ficha, indicadores coalescentes y fuentes."""

from datetime import timedelta
from io import BytesIO
import json
from pathlib import Path
from unittest.mock import patch

import pytest

import worker
from app import db
from app.helpers import utc_now
from app.models import ArchivoFichaVersion, CorreoPendiente, Ficha, ImportacionJob, Instructor
from tests import test_archivos as soporte
from tests import test_importacion_ficha as reportes


@pytest.fixture
def contexto():
    caso = soporte.ArchivosTestCase()
    caso.setUp()
    try:
        yield caso
    finally:
        caso.tearDown()


def test_outbox_correos_encola_reintenta_con_backoff_y_marca_error(contexto):
    from app.services.correos import encolar_correo, procesar_correos_pendientes

    contexto.app.config.update({
        'IMPORTACIONES_ASINCRONAS': True,
        'SMTP_HOST': 'smtp.example.com',
        'SMTP_PORT': 587,
        'SMTP_USER': 'avisos@example.com',
        'SMTP_PASSWORD': 'clave',
        'SMTP_FROM': 'avisos@example.com',
    })

    assert encolar_correo('aprendiz@example.com', 'Aviso', 'Contenido', origen='alerta', commit=True) is True
    correo = CorreoPendiente.query.one()
    assert correo.estado == 'pendiente'
    assert correo.intentos == 0

    # Primer fallo: incrementa intentos y programa backoff de 1 minuto.
    with patch('app.services.correos.enviar_smtp_directo', side_effect=OSError('timeout')):
        assert procesar_correos_pendientes() == 0
    db.session.refresh(correo)
    assert correo.estado == 'pendiente'
    assert correo.intentos == 1
    assert 'OSError' in correo.ultimo_error
    assert correo.proximo_intento > utc_now()

    # Fuerza vencimiento de los intentos restantes hasta llegar a error definitivo.
    correo.max_intentos = 2
    correo.proximo_intento = utc_now() - timedelta(seconds=1)
    db.session.commit()
    with patch('app.services.correos.enviar_smtp_directo', side_effect=OSError('rechazado')):
        assert procesar_correos_pendientes() == 0
    db.session.refresh(correo)
    assert correo.estado == 'error'
    assert correo.intentos == 2

    # Un nuevo correo se envía exitosamente en el worker.
    assert encolar_correo('otro@example.com', 'Recuperación', 'Enlace', origen='recuperacion', commit=True) is True
    with patch('app.services.correos.enviar_smtp_directo', return_value=True):
        assert procesar_correos_pendientes() == 1
    segundo = CorreoPendiente.query.filter_by(destinatario='otro@example.com').one()
    assert segundo.estado == 'enviado'
    assert segundo.enviado_en is not None


def test_recuperacion_contrasena_encola_correo_cuando_asincrono(contexto):
    from app.routes.auth import _enviar_correo_recuperacion

    contexto.app.config.update({
        'IMPORTACIONES_ASINCRONAS': True,
        'PUBLIC_BASE_URL': 'https://panel.example.com',
        'SMTP_HOST': 'smtp.example.com',
        'SMTP_PORT': 587,
        'SMTP_USER': 'avisos@example.com',
        'SMTP_PASSWORD': 'clave',
        'SMTP_FROM': 'avisos@example.com',
    })
    assert _enviar_correo_recuperacion(contexto.instructor, 'https://panel.example.com/reset?t=1') is True
    pendiente = CorreoPendiente.query.one()
    assert pendiente.origen == 'recuperacion'
    assert pendiente.destinatario == contexto.instructor.correo
    assert pendiente.estado == 'pendiente'


def test_importar_reporte_ficha_asincrono_crea_ficha_y_redirige(contexto):
    import openpyxl

    contexto.app.config['IMPORTACIONES_ASINCRONAS'] = True
    libro = openpyxl.Workbook()
    hoja = libro.active
    hoja.append(['Ficha de Caracterización:', '', '3900111'])
    hoja.append(['Código:', '', '228118'])
    hoja.append(['Denominación:', '', 'ANALISIS Y DESARROLLO DE SOFTWARE'])
    for _ in range(5):
        hoja.append([])
    hoja.append([
        'Tipo de Documento', 'Número de Documento', 'Nombre', 'Apellidos', 'Estado',
        'Competencia', 'Resultado de Aprendizaje', 'Juicio de Evaluación',
        'Fecha y Hora del Juicio Evaluativo', 'Funcionario que registro el juicio evaluativo',
    ])
    hoja.append([
        'CC', '10998877', 'Camila', 'Rojas', 'EN_FORMACION', 'Comp 1', 'RAP 1',
        'APROBADO', '14/03/2026', 'Docente Uno',
    ])
    buf = BytesIO()
    libro.save(buf)
    buf.seek(0)

    with patch('app.routes.instructor.fichas.encolar_importacion') as mock_encolar:
        resp = contexto.cliente.post(
            '/instructor/fichas/importar-reporte',
            data={'archivo': (buf, 'reporte_nueva.xlsx')},
            content_type='multipart/form-data',
        )
    assert resp.status_code == 302
    assert '/instructor/?importacion_id=' in resp.headers['Location']
    vista_dash = contexto.cliente.get(resp.headers['Location'])
    assert vista_dash.status_code == 200
    assert b'id="import-status"' in vista_dash.data
    assert b'/instructor/importaciones/' in vista_dash.data
    job = ImportacionJob.query.one()
    assert job.tipo_trabajo == 'nueva_ficha'
    assert job.ficha_id is None
    assert Path(job.archivo_path).is_file()
    mock_encolar.assert_called_once()

    # Otro instructor sin permisos sobre esa importación recibe 404.
    otro = Instructor(nombre='Otro', correo='otro@sena.edu.co', rol='instructor')
    otro.set_password('clave-segura')
    db.session.add(otro)
    db.session.commit()
    otro_cliente = contexto.app.test_client()
    otro_cliente.post('/login', data={'correo': 'otro@sena.edu.co', 'password': 'clave-segura'})
    assert otro_cliente.get(f'/instructor/importaciones/{job.id}').status_code == 404

    with patch.object(worker, 'app', contexto.app), \
         patch('app.services.resultados_persistidos.precargar_resultados_ficha'):
        worker._procesar(job.id)

    db.session.expire_all()
    job_fin = db.session.get(ImportacionJob, job.id)
    assert job_fin.estado == 'completado'
    assert job_fin.ficha_id is not None
    ficha_nueva = db.session.get(Ficha, job_fin.ficha_id)
    assert ficha_nueva.codigo == '3900111'
    assert ArchivoFichaVersion.query.filter_by(ficha_id=ficha_nueva.id).count() == 1
    assert not Path(job_fin.archivo_path).exists()

    estado_resp = contexto.cliente.get(f'/instructor/importaciones/{job.id}')
    assert estado_resp.status_code == 200
    assert estado_resp.json['estado'] == 'completado'
    assert estado_resp.json['redirect'] == f'/instructor/fichas/{ficha_nueva.id}/aprendices'


def test_ventana_minima_evita_reencolar_indicadores_recien_calculados(contexto):
    from datetime import timedelta

    from app.services.importacion_jobs import encolar_indicadores_ficha

    contexto.app.config['IMPORTACIONES_ASINCRONAS'] = True
    ventana = timedelta(minutes=10)
    with patch('app.services.importacion_jobs.encolar_importacion') as mock_encolar:
        primero = encolar_indicadores_ficha(contexto.ficha.id, contexto.instructor.id, intervalo_minimo=ventana)
        primero.estado = 'completado'
        db.session.commit()

        # Dentro de la ventana, una vista de lectura no crea otro trabajo.
        repetido = encolar_indicadores_ficha(contexto.ficha.id, contexto.instructor.id, intervalo_minimo=ventana)
        assert repetido.id == primero.id

        # Una escritura (sin ventana) sí encola el recálculo de inmediato.
        escritura = encolar_indicadores_ficha(contexto.ficha.id, contexto.instructor.id)
        assert escritura.id != primero.id
        escritura.estado = 'completado'
        db.session.commit()

        # Fuera de la ventana se vuelve a encolar.
        for trabajo in (primero, escritura):
            trabajo.creado_en = trabajo.creado_en - timedelta(minutes=11)
        db.session.commit()
        nuevo = encolar_indicadores_ficha(contexto.ficha.id, contexto.instructor.id, intervalo_minimo=ventana)
        assert nuevo.id not in (primero.id, escritura.id)

    assert mock_encolar.call_count == 3


def test_indicadores_coalescentes_agrupan_llamadas_y_procesan_en_worker(contexto):
    from app.services.importacion_jobs import encolar_indicadores_ficha

    contexto.app.config['IMPORTACIONES_ASINCRONAS'] = True
    with patch('app.services.importacion_jobs.encolar_importacion') as mock_encolar:
        j1 = encolar_indicadores_ficha(contexto.ficha.id, contexto.instructor.id)
        j2 = encolar_indicadores_ficha(contexto.ficha.id, contexto.instructor.id)
        j3 = encolar_indicadores_ficha(contexto.ficha.id, contexto.instructor.id)

    assert j1.id == j2.id == j3.id
    assert ImportacionJob.query.filter_by(ficha_id=contexto.ficha.id, tipo_trabajo='indicadores_ficha').count() == 1
    mock_encolar.assert_called_once()

    with patch.object(worker, 'app', contexto.app), \
         patch.object(worker, 'actualizar_alertas_ficha') as mock_alertas, \
         patch.object(worker, 'actualizar_participacion_ficha') as mock_ranking:
        worker._procesar(j1.id)

    db.session.expire_all()
    job_fin = db.session.get(ImportacionJob, j1.id)
    assert job_fin.estado == 'completado'
    mock_alertas.assert_called_once_with(contexto.ficha.id)
    mock_ranking.assert_called_once_with(contexto.ficha.id)


def test_recuperar_fuentes_asincrono_encola_y_procesa_en_worker(contexto):
    contexto.app.config['IMPORTACIONES_ASINCRONAS'] = True
    with patch('app.services.importacion_jobs.encolar_importacion'):
        resp = contexto.cliente.post(
            f'/instructor/fichas/{contexto.ficha.id}/planeacion/recuperar-fuentes',
        )
    assert resp.status_code == 302
    assert 'importacion_id=' in resp.headers['Location']
    job = ImportacionJob.query.filter_by(ficha_id=contexto.ficha.id, tipo_trabajo='recuperar_fuentes').one()

    with patch.object(worker, 'app', contexto.app), \
         patch('app.services.recuperacion_fuentes.recuperar_fuentes_ficha', return_value={
             'ok': True, 'total_nuevas': 1, 'nuevas': ['Reporte de Juicios'], 'advertencias': [],
         }) as mock_rec:
        worker._procesar(job.id)

    db.session.expire_all()
    job_fin = db.session.get(ImportacionJob, job.id)
    assert job_fin.estado == 'completado'
    assert json.loads(job_fin.resultado)['total_nuevas'] == 1
    mock_rec.assert_called_once()


def test_migracion_z58_asincronia_correos_y_jobs_es_reversible():
    import importlib.util
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    import sqlalchemy as sa

    ruta_mig = Path(__file__).resolve().parents[1] / 'migrations' / 'versions' / 'z58_asincronia_correos_y_jobs.py'
    spec = importlib.util.spec_from_file_location('z58_mig', ruta_mig)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)

    engine = sa.create_engine('sqlite:///:memory:')
    with engine.begin() as conn:
        conn.execute(sa.text('CREATE TABLE fichas (id INTEGER PRIMARY KEY)'))
        conn.execute(sa.text('CREATE TABLE importaciones_jobs (id INTEGER PRIMARY KEY, ficha_id INTEGER NOT NULL)'))
        ctx = MigrationContext.configure(conn)
        with Operations.context(ctx):
            modulo.upgrade()
            tablas = set(sa.inspect(conn).get_table_names())
            assert 'correos_pendientes' in tablas
            cols = {c['name']: c for c in sa.inspect(conn).get_columns('importaciones_jobs')}
            assert cols['ficha_id']['nullable'] is True

            modulo.downgrade()
            tablas_despues = set(sa.inspect(conn).get_table_names())
            assert 'correos_pendientes' not in tablas_despues
            cols_despues = {c['name']: c for c in sa.inspect(conn).get_columns('importaciones_jobs')}
            assert cols_despues['ficha_id']['nullable'] is False


VISTAS_LECTURA = (
    ('/instructor/fichas/{id}/alertas', 'app.routes.instructor.alertas_materiales.actualizar_alertas_ficha'),
    ('/instructor/fichas/{id}/casos-seguimiento', 'app.routes.seguimiento.actualizar_alertas_ficha'),
    ('/instructor/fichas/{id}/ranking', 'app.routes.ranking.actualizar_participacion_ficha'),
)


@pytest.mark.parametrize('ruta, calculo', VISTAS_LECTURA)
def test_vistas_de_lectura_encolan_el_recalculo_en_modo_asincrono(contexto, ruta, calculo):
    contexto.app.config['IMPORTACIONES_ASINCRONAS'] = True
    url = ruta.format(id=contexto.ficha.id)
    with patch('app.services.importacion_jobs.encolar_importacion') as mock_encolar, \
         patch(calculo) as mock_calculo:
        primera = contexto.cliente.get(url)
        segunda = contexto.cliente.get(url)

    assert primera.status_code == 200
    assert segunda.status_code == 200
    mock_calculo.assert_not_called()
    trabajos = ImportacionJob.query.filter_by(ficha_id=contexto.ficha.id, tipo_trabajo='indicadores_ficha').all()
    assert len(trabajos) == 1, 'dos visitas seguidas comparten un solo recálculo'
    mock_encolar.assert_called_once()


@pytest.mark.parametrize('ruta, calculo', VISTAS_LECTURA)
def test_vistas_de_lectura_calculan_en_la_peticion_en_modo_sincrono(contexto, ruta, calculo):
    contexto.app.config['IMPORTACIONES_ASINCRONAS'] = False
    with patch(calculo) as mock_calculo:
        respuesta = contexto.cliente.get(ruta.format(id=contexto.ficha.id))

    assert respuesta.status_code == 200
    mock_calculo.assert_called_once()
    assert ImportacionJob.query.filter_by(tipo_trabajo='indicadores_ficha').count() == 0


def test_vista_de_lectura_se_muestra_aunque_falle_el_encolado(contexto):
    contexto.app.config['IMPORTACIONES_ASINCRONAS'] = True
    with patch('app.services.importacion_jobs.encolar_indicadores_ficha', side_effect=RuntimeError('BD ocupada')), \
         patch('app.routes.instructor.alertas_materiales.actualizar_alertas_ficha') as mock_calculo:
        respuesta = contexto.cliente.get(f'/instructor/fichas/{contexto.ficha.id}/alertas')

    assert respuesta.status_code == 200
    mock_calculo.assert_not_called()
