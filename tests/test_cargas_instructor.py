"""Las cargas conservan archivos confirmados y revierten fallas de persistencia."""

from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.datastructures import FileStorage, MultiDict

from app import db
import worker
from app.models import ArchivoFichaVersion, ImportacionJob, Tarea
from app.models.material import MaterialFicha
from app.models.archivo_ficha import TIPO_PLANEACION
from app.services.carga_documentos import procesar_carga_unificada
from app.services.importacion_jobs import ColaImportacionesNoDisponible
from app.services.versiones_archivos import crear_version
from tests import test_archivos as soporte
from tests import test_importacion_ficha as reportes
from tests.apoyo_planeacion import crear_planeacion_xlsx
from tests.apoyo_programa import crear_programa_pdf


@pytest.fixture
def contexto():
    caso = soporte.ArchivosTestCase()
    caso.setUp()
    try:
        yield caso
    finally:
        caso.tearDown()


def archivos(contexto):
    return sorted(p for p in Path(contexto.uploads.name).rglob('*') if p.is_file())


def test_material_fallido_revierte_registro_y_archivo(contexto):
    with patch('app.routes.instructor.db.session.commit', side_effect=SQLAlchemyError('sin conexión')):
        respuesta = contexto.cliente.post(
            f'/instructor/fichas/{contexto.ficha.id}/materiales',
            data={'archivo': (BytesIO(soporte.PDF), 'guia.pdf')},
        )
    assert respuesta.status_code == 302
    assert MaterialFicha.query.count() == 0
    assert archivos(contexto) == []
    with contexto.cliente.session_transaction() as sesion:
        assert any('No fue posible registrar el material' in m for _, m in sesion['_flashes'])


def test_tarea_fallida_limpia_material_nuevo(contexto):
    with patch('app.routes.instructor.db.session.commit', side_effect=SQLAlchemyError('sin conexión')):
        respuesta = contexto.cliente.post(
            f'/instructor/fichas/{contexto.ficha.id}/tareas',
            data={'titulo': 'Tarea con material', 'material_apoyo': (BytesIO(soporte.PDF), 'guia.pdf')},
        )
    assert respuesta.status_code == 302
    assert Tarea.query.count() == 0
    assert archivos(contexto) == []


def test_edicion_fallida_conserva_material_anterior(contexto):
    respuesta = contexto.cliente.post(
        f'/instructor/fichas/{contexto.ficha.id}/tareas',
        data={'titulo': 'Tarea original', 'material_apoyo': (BytesIO(soporte.PDF), 'anterior.pdf')},
    )
    assert respuesta.status_code == 302
    tarea = Tarea.query.one()
    anterior = tarea.material_apoyo_url
    archivos_antes = archivos(contexto)
    with patch('app.routes.instructor.db.session.commit', side_effect=SQLAlchemyError('sin conexión')):
        respuesta = contexto.cliente.post(
            f'/instructor/fichas/{contexto.ficha.id}/tareas/{tarea.id}/editar',
            data={'titulo': 'Nuevo título', 'material_apoyo': (BytesIO(soporte.PDF), 'nuevo.pdf')},
        )
    assert respuesta.status_code == 302
    db.session.refresh(tarea)
    assert tarea.titulo == 'Tarea original'
    assert tarea.material_apoyo_url == anterior
    assert archivos(contexto) == archivos_antes


def test_carga_unificada_no_borra_una_version_reutilizada(contexto):
    contexto.ficha.codigo_programa = '228118'
    contexto.ficha.nombre_programa = 'Tecnólogo en Analisis y Desarrollo de Software'
    db.session.commit()
    contenido = crear_planeacion_xlsx(contexto.uploads.name).read_bytes()
    original = crear_version(FileStorage(BytesIO(contenido), filename='plan.xlsx'), contexto.ficha.id,
                             contexto.instructor.id, TIPO_PLANEACION)
    db.session.commit()
    ruta = Path(contexto.uploads.name) / original.ruta_archivo
    ok, mensaje, estado = procesar_carga_unificada(contexto.ficha, contexto.instructor.id, MultiDict({
        'archivo_planeacion': FileStorage(BytesIO(contenido), filename='plan.xlsx'),
        'archivo_programa': FileStorage(BytesIO(b'no corresponde'), filename='programa.txt'),
    }))
    assert ok is False and estado == 422
    assert 'formato .pdf' in mensaje
    assert ArchivoFichaVersion.query.count() == 1
    assert ruta.read_bytes() == contenido


def test_flush_de_version_fallido_no_deja_archivo_huerfano(contexto):
    with patch('app.services.versiones_archivos.db.session.flush', side_effect=SQLAlchemyError('fallo')):
        with pytest.raises(SQLAlchemyError):
            crear_version(FileStorage(BytesIO(b'contenido'), filename='plan.xlsx'), contexto.ficha.id,
                          contexto.instructor.id, TIPO_PLANEACION)
    db.session.rollback()
    assert archivos(contexto) == []


def test_recalculo_fallido_conserva_planeacion_confirmada(contexto):
    contexto.ficha.codigo_programa = '228118'
    contexto.ficha.nombre_programa = 'Tecnólogo en Analisis y Desarrollo de Software'
    db.session.commit()
    contenido = crear_planeacion_xlsx(contexto.uploads.name).read_bytes()
    with patch('app.routes.planeacion.encolar_recalculo_resumen', side_effect=RuntimeError('sin cola')):
        respuesta = contexto.cliente.post(
            f'/instructor/fichas/{contexto.ficha.id}/planeacion/cargar',
            data={'archivo_planeacion': (BytesIO(contenido), 'plan.xlsx')},
            headers={'X-Requested-With': 'XMLHttpRequest'},
        )
    assert respuesta.status_code == 200
    assert respuesta.json['ok'] is True
    version = ArchivoFichaVersion.query.one()
    assert (Path(contexto.uploads.name) / version.ruta_archivo).read_bytes() == contenido
    assert 'guardada' in respuesta.json['message']


def test_cola_caida_informa_error_y_preserva_reporte(contexto):
    contexto.ficha.codigo = '2672089'
    contexto.ficha.codigo_ficha = '2672089'
    contexto.ficha.codigo_programa = '228117'
    contexto.ficha.nombre_programa = 'Programa'
    contexto.app.config['IMPORTACIONES_ASINCRONAS'] = True
    db.session.commit()
    archivo = reportes.ImportacionFichaTestCase()._archivo()
    with patch('app.services.carga_documentos.encolar_importacion', side_effect=ColaImportacionesNoDisponible('sin cola')):
        ok, mensaje, estado = procesar_carga_unificada(contexto.ficha, contexto.instructor.id,
                                                      MultiDict({'archivo_juicios': archivo}))
    assert ok is False and estado == 503
    assert 'no pudo iniciarse' in mensaje
    version = ArchivoFichaVersion.query.one()
    assert (Path(contexto.uploads.name) / version.ruta_archivo).is_file()
    assert ImportacionJob.query.one().estado == 'error'
    assert list((Path(contexto.uploads.name) / 'importaciones').glob('*')) == []


def test_planeacion_delega_un_solo_envio_al_control_comun():
    contenido = Path('app/templates/instructor/planeacion.html').read_text(encoding='utf-8')
    assert 'xhr.send(formData)' not in contenido


def test_tarea_confirmada_informa_falla_de_indicadores(contexto):
    with patch('app.routes.instructor.actualizar_alertas_ficha', side_effect=RuntimeError('sin alertas')):
        respuesta = contexto.cliente.post(
            f'/instructor/fichas/{contexto.ficha.id}/tareas',
            data={'titulo': 'Tarea durable', 'material_apoyo': (BytesIO(soporte.PDF), 'guia.pdf')},
        )
    assert respuesta.status_code == 302
    tarea = Tarea.query.one()
    assert (Path(contexto.uploads.name) / tarea.material_apoyo_url).read_bytes() == soporte.PDF
    with contexto.cliente.session_transaction() as sesion:
        assert any('indicadores' in m and c == 'warning' for c, m in sesion['_flashes'])


def test_importacion_advierte_si_falla_el_respaldo_original(contexto):
    archivo = reportes.ImportacionFichaTestCase()._archivo()
    with patch('app.routes.instructor.crear_version', side_effect=SQLAlchemyError('sin respaldo')):
        respuesta = contexto.cliente.post(
            '/instructor/fichas/importar-reporte',
            data={'archivo': (archivo.stream, archivo.filename)},
        )
    assert respuesta.status_code == 302
    with contexto.cliente.session_transaction() as sesion:
        assert any('reporte original' in m and c == 'warning' for c, m in sesion['_flashes'])


def test_commit_asincrono_fallido_limpia_copia_y_version(contexto):
    contexto.ficha.codigo = '2672089'
    contexto.ficha.codigo_ficha = '2672089'
    contexto.ficha.codigo_programa = '228117'
    contexto.ficha.nombre_programa = 'Programa'
    contexto.app.config['IMPORTACIONES_ASINCRONAS'] = True
    db.session.commit()
    archivo = reportes.ImportacionFichaTestCase()._archivo()
    with patch('app.services.carga_documentos.db.session.commit', side_effect=SQLAlchemyError('sin conexión')):
        ok, mensaje, estado = procesar_carga_unificada(contexto.ficha, contexto.instructor.id,
                                                      MultiDict({'archivo_juicios': archivo}))
    assert ok is False and estado == 500
    assert ArchivoFichaVersion.query.count() == ImportacionJob.query.count() == 0
    assert archivos(contexto) == []


def test_reporte_confirmado_se_conserva_si_falla_el_ranking(contexto):
    contexto.ficha.codigo = '2672089'
    contexto.ficha.codigo_ficha = '2672089'
    contexto.ficha.codigo_programa = '228117'
    contexto.ficha.nombre_programa = 'Programa'
    db.session.commit()
    archivo = reportes.ImportacionFichaTestCase()._archivo()
    with patch('app.services.carga_documentos.actualizar_participacion_ficha', side_effect=RuntimeError('sin ranking')):
        ok, mensaje, estado = procesar_carga_unificada(contexto.ficha, contexto.instructor.id,
                                                      MultiDict({'archivo_juicios': archivo}))
    assert ok is True and estado == 200
    assert 'indicadores' in mensaje
    version = ArchivoFichaVersion.query.one()
    assert (Path(contexto.uploads.name) / version.ruta_archivo).is_file()


def test_importacion_reutilizada_no_borra_el_original_ante_error(contexto):
    contexto.ficha.codigo = '2672089'
    contexto.ficha.codigo_ficha = '2672089'
    contexto.ficha.codigo_programa = '228117'
    contexto.ficha.nombre_programa = 'Programa'
    db.session.commit()
    contenido = reportes.ImportacionFichaTestCase()._archivo().read()
    respuesta = contexto.cliente.post(
        f'/instructor/fichas/{contexto.ficha.id}/cargar-excel',
        data={'archivo': (BytesIO(contenido), 'reporte.xlsx')},
    )
    assert respuesta.status_code == 302
    version = ArchivoFichaVersion.query.one()
    ruta_original = Path(contexto.uploads.name) / version.ruta_archivo
    with patch('app.routes.instructor.importar_archivo', side_effect=RuntimeError('fallo de procesamiento')):
        respuesta = contexto.cliente.post(
            f'/instructor/fichas/{contexto.ficha.id}/cargar-excel',
            data={'archivo': (BytesIO(contenido), 'reporte.xlsx')},
        )
    assert respuesta.status_code == 302
    assert ArchivoFichaVersion.query.count() == 1
    assert ruta_original.read_bytes() == contenido


def test_indicadores_fallidos_no_invalidan_edicion_confirmada(contexto):
    respuesta = contexto.cliente.post(
        f'/instructor/fichas/{contexto.ficha.id}/tareas',
        data={'titulo': 'Tarea inicial', 'material_apoyo': (BytesIO(soporte.PDF), 'anterior.pdf')},
    )
    assert respuesta.status_code == 302
    tarea = Tarea.query.one()
    with patch('app.routes.instructor.actualizar_participacion_ficha', side_effect=RuntimeError('sin ranking')):
        respuesta = contexto.cliente.post(
            f'/instructor/fichas/{contexto.ficha.id}/tareas/{tarea.id}/editar',
            data={'titulo': 'Tarea final', 'material_apoyo': (BytesIO(soporte.PDF), 'nuevo.pdf')},
        )
    assert respuesta.status_code == 302
    db.session.refresh(tarea)
    assert tarea.titulo == 'Tarea final'
    assert (Path(contexto.uploads.name) / tarea.material_apoyo_url).is_file()
    assert len(archivos(contexto)) == 1


@pytest.mark.parametrize('tipo', ['planeacion', 'programa'])
def test_resumen_en_error_se_informa_sin_perder_documento(contexto, tipo):
    contexto.ficha.codigo_programa = '228118'
    contexto.ficha.nombre_programa = 'Tecnólogo en Analisis y Desarrollo de Software'
    db.session.commit()
    if tipo == 'planeacion':
        ruta = crear_planeacion_xlsx(contexto.uploads.name)
        campo, destino = 'archivo_planeacion', 'cargar'
    else:
        ruta = crear_programa_pdf(contexto.uploads.name)
        campo, destino = 'archivo_programa', 'programa'
    contenido = ruta.read_bytes()
    with patch('app.services.importacion_jobs.encolar_importacion', side_effect=ColaImportacionesNoDisponible('cola no disponible')):
        respuesta = contexto.cliente.post(
            f'/instructor/fichas/{contexto.ficha.id}/planeacion/{destino}',
            data={campo: (BytesIO(contenido), ruta.name)},
            headers={'X-Requested-With': 'XMLHttpRequest'},
        )
    assert respuesta.status_code == 200 and respuesta.json['ok'] is True
    assert 'indicadores' in respuesta.json['message']
    trabajo = ImportacionJob.query.filter_by(tipo_trabajo='resumen_ficha').one()
    assert trabajo.estado == 'encolado'
    assert trabajo.error == 'cola no disponible'
    version = ArchivoFichaVersion.query.one()
    assert version.estado == 'procesado'
    assert (Path(contexto.uploads.name) / version.ruta_archivo).read_bytes() == contenido


def test_carga_unificada_informa_resumen_en_error_con_documento_conservado(contexto):
    contexto.ficha.codigo_programa = '228118'
    contexto.ficha.nombre_programa = 'Tecnólogo en Analisis y Desarrollo de Software'
    db.session.commit()
    contenido = crear_planeacion_xlsx(contexto.uploads.name).read_bytes()
    with patch('app.services.importacion_jobs.encolar_importacion', side_effect=ColaImportacionesNoDisponible('cola no disponible')):
        ok, mensaje, estado = procesar_carga_unificada(contexto.ficha, contexto.instructor.id,
            MultiDict({'archivo_planeacion': FileStorage(BytesIO(contenido), filename='plan.xlsx')}))
    assert ok is True and estado == 200
    assert 'indicadores' in mensaje
    trabajo = ImportacionJob.query.filter_by(tipo_trabajo='resumen_ficha').one()
    assert trabajo.estado == 'encolado'
    assert trabajo.error == 'cola no disponible'
    version = ArchivoFichaVersion.query.one()
    assert (Path(contexto.uploads.name) / version.ruta_archivo).read_bytes() == contenido


def test_resumen_sin_trabajo_nuevo_no_se_reporta_como_falla(contexto):
    contexto.ficha.codigo_programa = '228118'
    contexto.ficha.nombre_programa = 'Tecnólogo en Analisis y Desarrollo de Software'
    db.session.commit()
    contenido = crear_planeacion_xlsx(contexto.uploads.name).read_bytes()
    with patch('app.routes.planeacion.encolar_recalculo_resumen', return_value=None):
        respuesta = contexto.cliente.post(
            f'/instructor/fichas/{contexto.ficha.id}/planeacion/cargar',
            data={'archivo_planeacion': (BytesIO(contenido), 'plan.xlsx')},
            headers={'X-Requested-With': 'XMLHttpRequest'},
        )
    assert respuesta.status_code == 200 and respuesta.json['ok'] is True
    assert 'indicadores' not in respuesta.json['message']
    assert ArchivoFichaVersion.query.one().estado == 'procesado'


def test_carga_unificada_excel_completa_codigo_programa_antes_de_validar_planeacion(contexto):
    import openpyxl

    contexto.ficha.codigo = '2672089'
    contexto.ficha.codigo_ficha = '2672089'
    contexto.ficha.codigo_programa = None
    contexto.ficha.nombre_programa = 'Nombre manual incompleto'
    db.session.commit()

    libro = openpyxl.Workbook()
    hoja = libro.active
    hoja.append(['Ficha de Caracterización:', '', '2672089'])
    hoja.append(['Código:', '', '228118'])
    hoja.append(['Denominación:', '', 'Tecnólogo en Analisis y Desarrollo de Software'])
    for _ in range(10):
        hoja.append([])
    hoja.append([
        'Tipo de Documento', 'Número de Documento', 'Nombre', 'Apellidos', 'Estado',
        'Competencia', 'Resultado de Aprendizaje', 'Juicio de Evaluación',
        'Fecha y Hora del Juicio Evaluativo', 'Funcionario que registro el juicio evaluativo',
    ])
    hoja.append([
        'CC', '1001', 'Ana', 'Pérez', 'EN_FORMACION', 'Competencia 1', 'Resultado 1',
        'APROBADO', '14/03/2023', 'Instructor anterior',
    ])
    salida_rep = BytesIO()
    libro.save(salida_rep)
    salida_rep.seek(0)

    contenido_plan = crear_planeacion_xlsx(contexto.uploads.name).read_bytes()
    ok, mensaje, estado = procesar_carga_unificada(
        contexto.ficha,
        contexto.instructor.id,
        MultiDict({
            'archivo_planeacion': FileStorage(BytesIO(contenido_plan), filename='plan.xlsx'),
            'archivo_juicios': FileStorage(salida_rep, filename='reporte.xlsx'),
        }),
    )
    assert ok is True and estado == 200, mensaje
    db.session.refresh(contexto.ficha)
    assert contexto.ficha.codigo_programa == '228118'
    assert contexto.ficha.nombre_programa == 'Tecnólogo en Analisis y Desarrollo de Software'


def test_planeacion_cargar_todo_asincrono_redirige_con_importacion_id(contexto):
    contexto.ficha.codigo = '2672089'
    contexto.ficha.codigo_ficha = '2672089'
    db.session.commit()
    contexto.app.config['IMPORTACIONES_ASINCRONAS'] = True
    archivo = reportes.ImportacionFichaTestCase()._archivo()
    with patch('app.services.carga_documentos.encolar_importacion'):
        respuesta = contexto.cliente.post(
            f'/instructor/fichas/{contexto.ficha.id}/planeacion/cargar-todo',
            data={'archivo_juicios': (archivo.stream, 'reporte.xlsx')},
            headers={'X-Requested-With': 'XMLHttpRequest'},
        )
    assert respuesta.status_code == 200
    assert respuesta.json['ok'] is True
    job = ImportacionJob.query.order_by(ImportacionJob.id.desc()).first()
    assert job is not None
    assert f'importacion_id={job.id}' in respuesta.json['redirect']


def test_crear_version_reutilizada_recupera_archivo_faltante_y_limpia_error(contexto):
    from app.models.archivo_ficha import TIPO_REPORTE_JUICIOS
    from app.services.versiones_archivos import actualizar_estado

    contenido = b'reporte-xls-de-prueba'
    version = crear_version(
        FileStorage(BytesIO(contenido), filename='reporte.xls'),
        contexto.ficha.id,
        contexto.instructor.id,
        TIPO_REPORTE_JUICIOS,
    )
    actualizar_estado(version, 'error', detalle='Fallo transitorio')
    db.session.commit()

    ruta_original = Path(contexto.uploads.name) / version.ruta_archivo
    ruta_original.unlink()
    assert not ruta_original.exists()

    reutilizada = crear_version(
        FileStorage(BytesIO(contenido), filename='reporte.xls'),
        contexto.ficha.id,
        contexto.instructor.id,
        TIPO_REPORTE_JUICIOS,
        permitir_existente=True,
    )
    db.session.commit()
    assert reutilizada.id == version.id
    assert reutilizada.estado == 'pendiente'
    assert reutilizada.detalle is None
    assert (Path(contexto.uploads.name) / reutilizada.ruta_archivo).read_bytes() == contenido


def test_worker_guarda_detalle_legible_y_recupera_trabajos_pendientes(contexto):
    import json
    from datetime import timedelta
    from app.helpers import utc_now
    from app.models.archivo_ficha import TIPO_REPORTE_JUICIOS

    contexto.ficha.codigo = '2672089'
    contexto.ficha.codigo_ficha = '2672089'
    db.session.commit()

    archivo = reportes.ImportacionFichaTestCase()._archivo()
    version = crear_version(
        archivo,
        contexto.ficha.id,
        contexto.instructor.id,
        TIPO_REPORTE_JUICIOS,
    )
    ruta_abs = str(Path(contexto.uploads.name) / version.ruta_archivo)
    job = ImportacionJob(
        ficha_id=contexto.ficha.id,
        instructor_id=contexto.instructor.id,
        archivo_version_id=version.id,
        archivo_path=ruta_abs,
        nombre_archivo='reporte.xlsx',
        estado='encolado',
        creado_en=utc_now() - timedelta(minutes=2),
    )
    db.session.add(job)
    db.session.commit()
    job_id = job.id
    version_id = version.id

    with patch.object(worker, 'app', contexto.app), \
         patch('app.services.resultados_persistidos.precargar_resultados_ficha'):
        recuperados = worker._recuperar_importaciones_pendientes(antiguedad_encolado_seg=30)

    assert recuperados == 1
    db.session.expire_all()
    job_fin = db.session.get(ImportacionJob, job_id)
    version_fin = db.session.get(ArchivoFichaVersion, version_id)
    assert job_fin.estado == 'completado'
    datos_job = json.loads(job_fin.resultado)
    assert 'resumen_modal' in datos_job
    assert version_fin.estado == 'procesado'
    assert not version_fin.detalle.startswith('{')
    assert 'aprendices nuevos' in version_fin.detalle or 'juicios' in version_fin.detalle

    # También valida que una ErrorImportacion en worker deja mensaje limpio sin prefijo de clase.
    ver_bad = crear_version(
        FileStorage(BytesIO(b'no-es-excel'), filename='malo.xlsx'),
        contexto.ficha.id,
        contexto.instructor.id,
        TIPO_REPORTE_JUICIOS,
    )
    job_bad = ImportacionJob(
        ficha_id=contexto.ficha.id,
        instructor_id=contexto.instructor.id,
        archivo_version_id=ver_bad.id,
        archivo_path=str(Path(contexto.uploads.name) / ver_bad.ruta_archivo),
        nombre_archivo='malo.xlsx',
        estado='encolado',
    )
    db.session.add(job_bad)
    db.session.commit()
    job_bad_id = job_bad.id
    ver_bad_id = ver_bad.id

    with patch.object(worker, 'app', contexto.app):
        worker._procesar(job_bad_id)

    db.session.expire_all()
    job_bad_fin = db.session.get(ImportacionJob, job_bad_id)
    ver_bad_fin = db.session.get(ArchivoFichaVersion, ver_bad_id)
    assert job_bad_fin.estado == 'error'
    assert not job_bad_fin.error.startswith('ErrorImportacion:')
    assert ver_bad_fin.estado == 'error'
    assert ver_bad_fin.detalle == job_bad_fin.error
