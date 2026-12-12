"""Pruebas integradas del módulo de Informes y formatos (actas Inicio, Avance y Cierre)."""

from __future__ import annotations

import io
import json
from datetime import date

import docx
import pytest

from app import create_app, db
from app.models.acta import ActaFicha, ESTADO_ACTA_APROBADA, ESTADO_ACTA_BORRADOR
from app.models.alertas import Alerta, PlanMejoramiento
from app.models.aprendiz import Aprendiz
from app.models.archivo_ficha import ArchivoFichaVersion, TIPO_PLANEACION
from app.models.corte import Corte
from app.models.ficha import Ficha
from app.models.instructor import Instructor
from app.models.juicio import JuicioEvaluativo


@pytest.fixture
def entorno_actas(tmp_path):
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
        inst.set_password('ClaveSegura123!')
        otro = Instructor(nombre='Otro Instructor', correo='otro@sena.edu.co', rol='colaborador')
        otro.set_password('ClaveSegura123!')
        db.session.add_all([inst, otro])
        db.session.flush()

        ficha = Ficha(
            codigo='2931558',
            codigo_ficha='2931558',
            codigo_programa='228118',
            nombre_programa='ANÁLISIS Y DESARROLLO DE SOFTWARE',
            instructor_id=inst.id,
            fecha_inicio=date(2025, 2, 1),
            fecha_fin=date(2027, 2, 1),
            duracion_productiva_meses=6,
        )
        db.session.add(ficha)
        db.session.flush()

        corte = Corte(ficha_id=ficha.id, instructor_id=inst.id, nombre='Trimestre 1')
        db.session.add(corte)

        ap1 = Aprendiz(
            ficha_id=ficha.id,
            documento='1001234567',
            tipo_documento='CC',
            nombre='Laura',
            apellidos='Gómez',
            estado='EN FORMACION',
        )
        ap2 = Aprendiz(
            ficha_id=ficha.id,
            documento='1009876543',
            tipo_documento='CC',
            nombre='Carlos',
            apellidos='Pérez',
            estado='CANCELADO',
        )
        db.session.add_all([ap1, ap2])
        db.session.flush()

        db.session.add(JuicioEvaluativo(
            ficha_id=ficha.id,
            aprendiz_id=ap1.id,
            competencia='220501092 - Especificación de requisitos',
            resultado_aprendizaje='01 - Analizar requisitos del cliente',
            juicio='APROBADO',
            funcionario_registro='Miguel Tejedor',
        ))
        db.session.add(JuicioEvaluativo(
            ficha_id=ficha.id,
            aprendiz_id=ap1.id,
            competencia='220501096 - Construcción del software',
            resultado_aprendizaje='02 - Codificar módulos',
            juicio='POR EVALUAR',
            funcionario_registro='Miguel Tejedor',
        ))
        db.session.add(Alerta(
            ficha_id=ficha.id,
            aprendiz_id=ap1.id,
            tipo='inasistencia',
            nivel='amarilla',
            titulo='Seguimiento',
            mensaje='Revisar asistencia.',
            estado='activa',
        ))
        db.session.add(PlanMejoramiento(
            ficha_id=ficha.id,
            aprendiz_id=ap1.id,
            creado_por=inst.id,
            actividades='Completar taller de requisitos.',
            estado='pendiente',
        ))
        db.session.add(ArchivoFichaVersion(
            ficha_id=ficha.id,
            instructor_id=inst.id,
            tipo=TIPO_PLANEACION,
            version=1,
            nombre_archivo='planeacion.xlsx',
            ruta_archivo='planeacion/v1.xlsx',
            estado='procesado',
            contenido_extraido_json={
                'resumen': {'horas_total': 2208, 'horas_directas': 1800, 'horas_independientes': 408},
                'unidades': [{
                    'fase': 'ANÁLISIS',
                    'actividad_proyecto': 'Especificar requisitos',
                    'competencia': '220501092 - Especificación de requisitos',
                    'resultado_aprendizaje': '01 - Analizar requisitos del cliente',
                    'horas_total': 144,
                }],
            },
        ))
        db.session.commit()

        yield {
            'app': app,
            'inst': inst,
            'otro': otro,
            'ficha': ficha,
            'corte': corte,
            'tmp_path': tmp_path,
        }


def _iniciar_sesion(client, correo):
    return client.post('/login', data={'correo': correo, 'password': 'ClaveSegura123!'}, follow_redirects=False)


def _png_bytes() -> io.BytesIO:
    from PIL import Image
    buf = io.BytesIO()
    Image.new('RGB', (120, 40), color=(15, 95, 35)).save(buf, format='PNG')
    buf.seek(0)
    return buf


def test_acceso_y_aislamiento_entre_instructores(entorno_actas):
    app = entorno_actas['app']
    ficha = entorno_actas['ficha']
    client = app.test_client()

    resp_anon = client.get('/instructor/formatos')
    assert resp_anon.status_code == 302

    _iniciar_sesion(client, entorno_actas['otro'].correo)
    resp_otro = client.get(f'/instructor/fichas/{ficha.id}/formatos', follow_redirects=False)
    assert resp_otro.status_code == 302
    assert '/instructor/formatos' in resp_otro.headers['Location']


def test_ciclo_completo_tres_actas_firmas_anexos_y_descarga_separada(entorno_actas):
    app = entorno_actas['app']
    ficha = entorno_actas['ficha']
    corte = entorno_actas['corte']
    client = app.test_client()

    _iniciar_sesion(client, entorno_actas['inst'].correo)

    # 1. Área general de formatos
    resp_idx = client.get('/instructor/formatos')
    assert resp_idx.status_code == 200
    assert '2931558' in resp_idx.get_data(as_text=True)

    # 2. Crear y aprobar las tres actas (Inicio, Avance, Cierre)
    for tipo, extra in (('inicio', {}), ('avance', {'corte_id': corte.id}), ('cierre', {})):
        resp = client.post(
            f'/instructor/fichas/{ficha.id}/formatos/actas/nueva/{tipo}',
            data=extra,
            follow_redirects=False,
        )
        assert resp.status_code == 302

    with app.app_context():
        actas = {a.tipo: a for a in ActaFicha.query.filter_by(ficha_id=ficha.id).all()}
        assert set(actas.keys()) == {'inicio', 'avance', 'cierre'}
        assert actas['inicio'].numero_acta == '01'
        assert actas['avance'].numero_acta == '02'
        assert actas['cierre'].numero_acta == '03'
        assert 'ANÁLISIS' in actas['inicio'].desarrollo
        assert 'Trimestre 1' in actas['avance'].titulo_reunion
        assert any(
            a['nombre'] == 'Laura Gómez'
            for grupo in actas['cierre'].datos_dict.get('aprendices_por_estado', [])
            for a in grupo['aprendices']
        )
        assert actas['inicio'].datos_dict.get('resumen_estados')
        assert 'aprendices_por_estado' not in actas['inicio'].datos_dict
        assert actas['avance'].datos_dict.get('aprendices_por_estado')

        inicio_id = actas['inicio'].id
        avance_id = actas['avance'].id
        cierre_id = actas['cierre'].id

    # 3. Editar borrador de Inicio subiendo firma de asistente e imagen anexa y aprobar
    resp_edit = client.post(
        f'/instructor/fichas/{ficha.id}/formatos/actas/{inicio_id}',
        data={
            'accion': 'aprobar',
            'numero_acta': '01',
            'titulo_reunion': 'ACTA DE INICIO OFICIAL FICHA 2931558',
            'ciudad': 'Vélez, Santander',
            'fecha_reunion': '2026-12-03',
            'hora_inicio': '08:30',
            'hora_fin': '10:30',
            'lugar_enlace': 'Ambiente Software 1',
            'direccion_regional_centro': 'Regional Santander / CGAO',
            'codigo_proyecto': '2795500',
            'modalidad': 'Presencial',
            'materiales_disponibles': 'Sí',
            'ambientes_equipos': 'Sala de cómputo dotada',
            'perfil_instructores': 'Ingeniería de sistemas',
            'agenda': '1. Inducción\n2. Alistamiento',
            'objetivos': '1. Verificar alistamiento',
            'desarrollo': 'Desarrollo verificado.',
            'conclusiones': 'Aprobada por el equipo.',
            'anexos_texto': 'Captura de asistencia.',
            'compromisos_json': json.dumps([
                {'actividad': 'Cargar planeación', 'fecha': '04/12/2026', 'responsable': 'Miguel Tejedor', 'firma_texto': 'Virtual'},
            ]),
            'asistentes_json': json.dumps([
                {'nombre': 'Miguel Tejedor', 'dependencia': 'INSTRUCTOR', 'aprueba': 'SI', 'observacion': 'OK', 'firma_texto': 'Firmado'},
            ]),
            'anexos_imagenes_json': '[]',
            'asistente_firma_0': (_png_bytes(), 'firma_miguel.png'),
            'nuevo_anexo_titulo': ['Asistencia virtual'],
            'nuevos_anexos_imagen': (_png_bytes(), 'captura_reunion.png'),
        },
        content_type='multipart/form-data',
        follow_redirects=False,
    )
    assert resp_edit.status_code == 302

    # Aprobar también Avance y Cierre
    assert client.post(f'/instructor/fichas/{ficha.id}/formatos/actas/{avance_id}/aprobar').status_code == 302
    assert client.post(f'/instructor/fichas/{ficha.id}/formatos/actas/{cierre_id}/aprobar').status_code == 302

    with app.app_context():
        inicio = db.session.get(ActaFicha, inicio_id)
        assert inicio.estado == ESTADO_ACTA_APROBADA
        assert inicio.archivo_docx_ruta
        assert inicio.archivo_docx_hash
        ruta_firma = inicio.asistentes[0]['firma_imagen_ruta']
        ruta_anexo = inicio.anexos_imagenes[0]['ruta']

        # Intentar modificar el acta aprobada no debe alterar el contenido guardado
        resp_bloqueo = client.post(
            f'/instructor/fichas/{ficha.id}/formatos/actas/{inicio_id}',
            data={'titulo_reunion': 'INTENTO DE ALTERACION'},
            follow_redirects=True,
        )
        assert 'ya fue aprobada' in resp_bloqueo.get_data(as_text=True)
        db.session.refresh(inicio)
        assert inicio.titulo_reunion == 'ACTA DE INICIO OFICIAL FICHA 2931558'

    # 4. Previsualizar imagen autorizada de firma/anexo
    resp_img = client.get(f'/instructor/fichas/{ficha.id}/formatos/actas/{inicio_id}/imagen?ruta={ruta_firma}')
    assert resp_img.status_code == 200
    assert resp_img.data.startswith(b'\x89PNG')
    from PIL import Image
    with Image.open(io.BytesIO(resp_img.data)) as firma_img:
        assert firma_img.size == (900, 300)
        assert firma_img.mode == 'RGBA'
    resp_img_anexo = client.get(f'/instructor/fichas/{ficha.id}/formatos/actas/{inicio_id}/imagen?ruta={ruta_anexo}')
    assert resp_img_anexo.status_code == 200

    # 5. Descargar por separado las tres actas oficiales en formato GOR-F-084 V02
    for aid, esperado in (
        (inicio_id, 'ACTA DE INICIO OFICIAL FICHA 2931558'),
        (avance_id, 'SEGUIMIENTO Y AVANCE'),
        (cierre_id, 'CIERRE DE FICHA'),
    ):
        resp_dl = client.get(f'/instructor/fichas/{ficha.id}/formatos/actas/{aid}/descargar')
        assert resp_dl.status_code == 200
        assert resp_dl.headers['Content-Disposition'].startswith('attachment')
        assert resp_dl.data.startswith(b'PK')
        doc = docx.Document(io.BytesIO(resp_dl.data))
        assert esperado in doc.tables[0].rows[1].cells[0].text
        if aid == inicio_id:
            assert len(doc.inline_shapes) == 2

    # 6. Crear nueva versión sobre el acta de inicio aprobada y luego eliminar ese borrador
    resp_nv = client.post(
        f'/instructor/fichas/{ficha.id}/formatos/actas/{inicio_id}/nueva-version',
        follow_redirects=False,
    )
    assert resp_nv.status_code == 302
    with app.app_context():
        v2 = ActaFicha.query.filter_by(ficha_id=ficha.id, tipo='inicio', version=2).first()
        assert v2 is not None
        assert v2.estado == ESTADO_ACTA_BORRADOR
        v2_id = v2.id

    resp_del = client.post(
        f'/instructor/fichas/{ficha.id}/formatos/actas/{v2_id}/eliminar',
        follow_redirects=False,
    )
    assert resp_del.status_code == 302
    with app.app_context():
        assert db.session.get(ActaFicha, v2_id) is None


def test_vistas_borrador_errores_y_respaldo_descarga(entorno_actas):
    from pathlib import Path
    from app.models.archivo_ficha import TIPO_PROGRAMA
    from app.models.ficha_instructor import FichaInstructor

    app = entorno_actas['app']
    inst = entorno_actas['inst']
    otro = entorno_actas['otro']
    client = app.test_client()

    # Vincular colaborador y programa de formación (sin planeación) en una segunda ficha
    with app.app_context():
        ficha2 = Ficha(
            codigo='3535013',
            codigo_ficha='3535013',
            codigo_programa='228118',
            nombre_programa='ADSO SEGUNDA',
            instructor_id=inst.id,
        )
        db.session.add(ficha2)
        db.session.flush()
        db.session.add(FichaInstructor(ficha_id=ficha2.id, instructor_id=otro.id))
        db.session.add(ArchivoFichaVersion(
            ficha_id=ficha2.id,
            instructor_id=inst.id,
            tipo=TIPO_PROGRAMA,
            version=1,
            nombre_archivo='programa.pdf',
            ruta_archivo='programa/v1.pdf',
            estado='procesado',
            contenido_extraido_json={
                'competencias': [{'nombre': '220501092 Requisitos', 'horas': 144}],
            },
        ))
        db.session.commit()
        ficha2_id = ficha2.id

    _iniciar_sesion(client, otro.correo)

    # Renderizar vista de formatos de ficha y tipo inválido
    assert client.get(f'/instructor/fichas/{ficha2_id}/formatos').status_code == 200
    resp_inv = client.post(f'/instructor/fichas/{ficha2_id}/formatos/actas/nueva/invalido', follow_redirects=True)
    assert 'no es válido' in resp_inv.get_data(as_text=True)

    # Crear borrador de inicio con datos desde programa de formación
    client.post(f'/instructor/fichas/{ficha2_id}/formatos/actas/nueva/inicio')
    with app.app_context():
        acta = ActaFicha.query.filter_by(ficha_id=ficha2_id, tipo='inicio').first()
        assert '220501092 Requisitos' in acta.desarrollo
        acta_id = acta.id

    # Ver editor HTML del borrador y descargar versión borrador
    resp_det = client.get(f'/instructor/fichas/{ficha2_id}/formatos/actas/{acta_id}')
    assert resp_det.status_code == 200
    assert 'Guardar y aprobar acta' in resp_det.get_data(as_text=True)

    resp_borr_dl = client.get(f'/instructor/fichas/{ficha2_id}/formatos/actas/{acta_id}/descargar')
    assert resp_borr_dl.status_code == 200
    assert 'BORRADOR_' in resp_borr_dl.headers['Content-Disposition']

    # Guardar borrador con firma de compromiso y luego intentar extensión prohibida (.txt)
    resp_save = client.post(
        f'/instructor/fichas/{ficha2_id}/formatos/actas/{acta_id}',
        data={
            'accion': 'guardar',
            'numero_acta': '01',
            'titulo_reunion': 'Borrador editado',
            'ciudad': 'Vélez',
            'fecha_reunion': '2026-12-03',
            'hora_inicio': '08:00',
            'hora_fin': '10:00',
            'compromisos_json': json.dumps([
                {'actividad': 'Tarea 1', 'fecha': '05/12/2026', 'responsable': 'Equipo', 'firma_texto': 'OK'},
            ]),
            'asistentes_json': json.dumps([
                {'nombre': 'Otro Instructor', 'dependencia': 'SENA', 'aprueba': 'SI', 'observacion': '', 'firma_texto': ''},
            ]),
            'anexos_imagenes_json': '[]',
            'compromiso_firma_0': (_png_bytes(), 'firma_comp.png'),
        },
        content_type='multipart/form-data',
        follow_redirects=True,
    )
    assert 'Borrador guardado correctamente' in resp_save.get_data(as_text=True)

    resp_txt = client.post(
        f'/instructor/fichas/{ficha2_id}/formatos/actas/{acta_id}',
        data={
            'accion': 'guardar',
            'compromisos_json': '[]',
            'asistentes_json': '[]',
            'anexos_imagenes_json': '[]',
            'nuevos_anexos_imagen': (io.BytesIO(b'%PDF-1.4'), 'documento.pdf'),
        },
        content_type='multipart/form-data',
        follow_redirects=True,
    )
    assert 'Formato de imagen no permitido' in resp_txt.get_data(as_text=True)

    # Aprobar, borrar archivo físico en disco y verificar respaldo determinista de descarga
    client.post(f'/instructor/fichas/{ficha2_id}/formatos/actas/{acta_id}/aprobar')
    with app.app_context():
        acta = db.session.get(ActaFicha, acta_id)
        assert 'ActaFicha' in repr(acta)
        assert acta.numero_acta in repr(acta)
        ruta_abs = Path(app.config['UPLOAD_FOLDER']) / acta.archivo_docx_ruta
        assert ruta_abs.is_file()
        ruta_abs.unlink()

    resp_dl_fb = client.get(f'/instructor/fichas/{ficha2_id}/formatos/actas/{acta_id}/descargar')
    assert resp_dl_fb.status_code == 200
    assert resp_dl_fb.data.startswith(b'PK')

    # No se puede eliminar ni re-aprobar un acta aprobada; imagen inexistente devuelve 404
    resp_del_apr = client.post(f'/instructor/fichas/{ficha2_id}/formatos/actas/{acta_id}/eliminar', follow_redirects=True)
    assert 'No es posible eliminar' in resp_del_apr.get_data(as_text=True)
    resp_reapr = client.post(f'/instructor/fichas/{ficha2_id}/formatos/actas/{acta_id}/aprobar', follow_redirects=True)
    assert 'ya se encuentra aprobada' in resp_reapr.get_data(as_text=True)
    assert client.get(f'/instructor/fichas/{ficha2_id}/formatos/actas/{acta_id}/imagen?ruta=no_existe.png').status_code == 404


def test_modal_datos_reunion_trazabilidad_y_subgrupos_actas(entorno_actas):
    """Verifica el modal de datos globales, la trazabilidad 1:1 y los 3 subgrupos en cierre."""
    app = entorno_actas['app']
    ficha_id = entorno_actas['ficha'].id
    corte_id = entorno_actas['corte'].id

    client = app.test_client()
    _iniciar_sesion(client, 'miguel@sena.edu.co')

    # Verificar que el modal de datos de reunión está presente en la vista de formatos de la ficha
    resp_ficha = client.get(f'/instructor/fichas/{ficha_id}/formatos')
    html_ficha = resp_ficha.get_data(as_text=True)
    assert 'id="modal-datos-acta"' in html_ficha
    assert 'name="modalidad"' in html_ficha

    # Crear acta de inicio enviando los datos del modal
    client.post(
        f'/instructor/fichas/{ficha_id}/formatos/actas/nueva/inicio',
        data={
            'fecha_reunion': '2026-03-10',
            'hora_inicio': '14:00',
            'hora_fin': '16:30',
            'lugar_enlace': 'Ambiente 204 — CGAO Vélez',
            'modalidad': 'Mixta',
        },
        follow_redirects=True,
    )
    # Crear acta de avance enviando datos del modal y corte
    client.post(
        f'/instructor/fichas/{ficha_id}/formatos/actas/nueva/avance',
        data={
            'corte_id': str(corte_id),
            'fecha_reunion': '2026-05-15',
            'hora_inicio': '09:00',
            'hora_fin': '11:15',
            'lugar_enlace': 'Sala Virtual Teams',
            'modalidad': 'Virtual',
        },
        follow_redirects=True,
    )
    # Crear acta de cierre enviando datos del modal
    client.post(
        f'/instructor/fichas/{ficha_id}/formatos/actas/nueva/cierre',
        data={
            'fecha_reunion': '2026-11-20',
            'hora_inicio': '08:30',
            'hora_fin': '10:45',
            'lugar_enlace': 'Auditorio CGAO Vélez',
            'modalidad': 'Presencial',
        },
        follow_redirects=True,
    )

    with app.app_context():
        inicio = ActaFicha.query.filter_by(ficha_id=ficha_id, tipo='inicio').first()
        avance = ActaFicha.query.filter_by(ficha_id=ficha_id, tipo='avance').first()
        cierre = ActaFicha.query.filter_by(ficha_id=ficha_id, tipo='cierre').first()

        assert inicio is not None
        assert inicio.hora_inicio == '14:00'
        assert inicio.hora_fin == '16:30'
        assert inicio.lugar_enlace == 'Ambiente 204 — CGAO Vélez'
        assert inicio.datos_dict.get('modalidad') == 'Mixta'
        assert '1. Verificación del proceso de inducción' in inicio.desarrollo
        assert '2. Validación de criterios de inicio' in inicio.desarrollo
        assert '3. Alistamiento de actividades de aprendizaje' in inicio.desarrollo
        assert 'Siendo las 16:30 del 10/03/2026' in inicio.conclusiones

        assert avance is not None
        assert avance.datos_dict.get('modalidad') == 'Virtual'
        assert '1. Revisión del avance cronológico' in avance.desarrollo
        assert '2. Aprendices matriculados a la fecha' in avance.desarrollo
        assert '3. Disponibilidad de ambientes, equipos, modalidad y materiales' in avance.desarrollo
        assert '4. Análisis de juicios evaluativos y detalle de competencias' in avance.desarrollo
        assert avance.datos_dict.get('plantilla_modelo_version') == 4
        assert avance.datos_dict.get('docx_layout_version') == 3
        assert len(avance.datos_dict.get('tabla_fases') or []) >= 2
        assert len(avance.datos_dict.get('tabla_competencias') or []) == 2
        assert len(inicio.datos_dict.get('resumen_alistamiento') or []) >= 4
        assert len(avance.datos_dict.get('resumen_indicadores') or []) >= 4
        assert len(cierre.datos_dict.get('resumen_cierre') or []) == 4
        assert sum(g['cantidad'] for g in cierre.datos_dict.get('aprendices_por_estado') or []) == 2
        assert cierre.datos_dict['resumen_estados'][-1] == {'estado': 'Total', 'cantidad': '2', 'porcentaje': '100 %'}
        assert 'Siendo las 11:15 del 15/05/2026' in avance.conclusiones

        for acta_chk in (inicio, avance, cierre):
            for prohibida in ('aprendiz(ces)', 'alerta(s)', 'plan(es)', 'caso(s)', 'competencia(s)', 'RAP(s)'):
                assert prohibida not in acta_chk.desarrollo
                assert prohibida not in acta_chk.conclusiones

        assert cierre is not None
        assert '1. Verificación del reporte oficial' in cierre.desarrollo
        assert '2. Consolidado de competencias desarrolladas' in cierre.desarrollo
        assert '3. Estado final de aprendices' in cierre.desarrollo
        assert 'aprendices sin RAPs pendientes' in cierre.desarrollo
        assert 'aprendices con RAPs pendientes por evaluar' in cierre.desarrollo
        assert 'aprendices con novedad académica' in cierre.desarrollo
        assert 'Siendo las 10:45 del 20/11/2026' in cierre.conclusiones

    # Verificar que las vistas previas HTML muestran las micro-tablas y la nueva jerarquía visual
    for aid, titulo_subtabla in (
        (inicio.id, 'Resumen ejecutivo del alistamiento inicial:'),
        (avance.id, 'Indicadores clave de seguimiento académico:'),
        (cierre.id, 'Resumen de aprendices por estado:'),
        (avance.id, 'En formación (1 aprendiz):'),
        (cierre.id, 'Cancelado (1 aprendiz):'),
    ):
        resp_prev = client.get(f'/instructor/fichas/{ficha_id}/formatos/actas/{aid}')
        assert resp_prev.status_code == 200
        html_prev = resp_prev.get_data(as_text=True)
        assert titulo_subtabla in html_prev
        assert 'gor-rich-block--lista' in html_prev
        assert 'gor-rich-block--seccion' in html_prev

    # Verificar que el DOCX de inicio no duplica el bloque de condiciones verificadas y sí trae resumen + fases
    resp_docx = client.get(f'/instructor/fichas/{ficha_id}/formatos/actas/{inicio.id}/descargar')
    assert resp_docx.status_code == 200
    doc_inicio = docx.Document(io.BytesIO(resp_docx.data))
    celda_des_inicio = doc_inicio.tables[0].rows[7].cells[0]
    texto_desarrollo = celda_des_inicio.text
    assert 'Condiciones verificadas de alistamiento:' not in texto_desarrollo
    # Resumen de alistamiento + resumen por estado + fases.
    assert len(celda_des_inicio.tables) == 3
    assert 'Resumen de aprendices por estado:' in texto_desarrollo


def test_actualizacion_automatica_borrador_antiguo_y_regeneracion(entorno_actas):
    app = entorno_actas['app']
    ficha_id = entorno_actas['ficha'].id
    inst_id = entorno_actas['inst'].id
    client = app.test_client()
    _iniciar_sesion(client, 'miguel@sena.edu.co')

    with app.app_context():
        borrador_v1 = ActaFicha(
            ficha_id=ficha_id,
            creado_por_id=inst_id,
            tipo='avance',
            version=1,
            es_vigente=True,
            estado=ESTADO_ACTA_BORRADOR,
            numero_acta='99',
            titulo_reunion='ACTA ANTIGUA',
            ciudad='Vélez, Santander',
            fecha_reunion=date(2026, 6, 1),
            hora_inicio='08:00',
            hora_fin='10:00',
            lugar_enlace='Sede Vélez',
            direccion_regional_centro='Regional Santander',
            agenda='1. Viejo',
            objetivos='1. Viejo',
            desarrollo='Texto plano sin tablas.',
            conclusiones='Viejo.',
            anexos_texto='Viejo.',
            datos_especificos_json={'modalidad': 'Presencial'},
        )
        db.session.add(borrador_v1)
        db.session.commit()
        acta_id = borrador_v1.id

    resp_get = client.get(f'/instructor/fichas/{ficha_id}/formatos/actas/{acta_id}')
    assert resp_get.status_code == 200
    html = resp_get.get_data(as_text=True)
    assert 'Fases del proyecto formativo' in html
    assert '220501092 - Especificación de requisitos' in html

    with app.app_context():
        actualizada = db.session.get(ActaFicha, acta_id)
        assert actualizada.datos_dict.get('plantilla_modelo_version') == 4
        assert actualizada.datos_dict.get('docx_layout_version') == 3
        assert len(actualizada.datos_dict.get('tabla_competencias') or []) == 2

    resp_regen = client.post(
        f'/instructor/fichas/{ficha_id}/formatos/actas/{acta_id}/regenerar',
        follow_redirects=True,
    )
    assert resp_regen.status_code == 200
    assert 'Borrador actualizado con el modelo predefinido' in resp_regen.get_data(as_text=True)


def test_cierre_sin_juicios_y_grupos_vacios(entorno_actas):
    """Verifica el prellenado de cierre cuando una ficha no tiene juicios ni aprendices activos."""
    from app.services.actas_datos import construir_borrador_prellenado

    app = entorno_actas['app']
    inst = entorno_actas['inst']
    with app.app_context():
        ficha_vacia = Ficha(
            codigo='9998881',
            codigo_ficha='9998881',
            codigo_programa='228118',
            nombre_programa='PROGRAMA SIN JUICIOS',
            instructor_id=inst.id,
        )
        db.session.add(ficha_vacia)
        db.session.commit()

        borrador = construir_borrador_prellenado(ficha_vacia, 'cierre', hoy=date(2026, 12, 5))
        assert 'Sin competencias registradas' in borrador['desarrollo']
        assert 'Sin aprendices registrados' in borrador['desarrollo']
        assert borrador['datos_especificos']['aprendices_por_estado'] == []
        assert borrador['datos_especificos']['resumen_estados'] == []
        assert len(borrador['datos_especificos']['resumen_cierre']) == 4


def test_regeneracion_automatica_acta_aprobada_con_layout_antiguo(entorno_actas):
    """Si un acta aprobada tiene docx_layout_version < 3, al descargar se regenera el DOCX preservando sus textos."""
    from pathlib import Path

    app = entorno_actas['app']
    ficha_id = entorno_actas['ficha'].id
    client = app.test_client()
    _iniciar_sesion(client, 'miguel@sena.edu.co')

    client.post(f'/instructor/fichas/{ficha_id}/formatos/actas/nueva/inicio')
    with app.app_context():
        acta = ActaFicha.query.filter_by(ficha_id=ficha_id, tipo='inicio').first()
        acta_id = acta.id

    client.post(
        f'/instructor/fichas/{ficha_id}/formatos/actas/{acta_id}',
        data={
            'accion': 'aprobar',
            'numero_acta': '01',
            'titulo_reunion': 'ACTA APROBADA HEREDADA',
            'ciudad': 'Vélez, Santander',
            'fecha_reunion': '2026-12-03',
            'hora_inicio': '08:00',
            'hora_fin': '10:00',
            'lugar_enlace': 'Sede Vélez',
            'direccion_regional_centro': 'Regional Santander',
            'agenda': '1. Agenda fija aprobada',
            'objetivos': '1. Objetivo fijo aprobado',
            'desarrollo': '1. Desarrollo aprobado manualmente.\nContenido intocable.',
            'conclusiones': '1. Conclusión aprobada.',
            'anexos_texto': 'Anexo aprobado.',
            'compromisos_json': '[]',
            'asistentes_json': '[]',
            'anexos_imagenes_json': '[]',
        },
        follow_redirects=False,
    )

    with app.app_context():
        acta = db.session.get(ActaFicha, acta_id)
        ruta_vieja = Path(app.config['UPLOAD_FOLDER']) / acta.archivo_docx_ruta
        ruta_vieja.write_bytes(b'DOCX-LEGACY-SIMULADO')
        datos = dict(acta.datos_dict)
        datos['docx_layout_version'] = 1
        acta.datos_especificos_json = datos
        acta.archivo_docx_hash = 'hash_viejo'
        db.session.commit()

    resp_dl = client.get(f'/instructor/fichas/{ficha_id}/formatos/actas/{acta_id}/descargar')
    assert resp_dl.status_code == 200
    assert resp_dl.data.startswith(b'PK')

    doc = docx.Document(io.BytesIO(resp_dl.data))
    assert len(doc.sections) == 1
    assert 'GOR-F-084 V02' in ''.join(doc.sections[0].footer._element.itertext())
    tbl = doc.tables[0]
    assert tbl.rows[4].cells[0].paragraphs[0].paragraph_format.keep_with_next is not True
    assert 'ACTA APROBADA HEREDADA' in tbl.rows[1].cells[0].text
    assert 'Contenido intocable.' in tbl.rows[7].cells[0].text

    with app.app_context():
        refrescada = db.session.get(ActaFicha, acta_id)
        assert refrescada.datos_dict.get('docx_layout_version') == 3
        assert refrescada.archivo_docx_hash != 'hash_viejo'
        assert refrescada.titulo_reunion == 'ACTA APROBADA HEREDADA'


def _firma_con_fondo(formato: str) -> io.BytesIO:
    from PIL import Image, ImageDraw
    img = Image.new('RGB', (640, 480), 'white')
    ImageDraw.Draw(img).line((80, 260, 520, 220), fill=(10, 20, 90), width=10)
    buf = io.BytesIO()
    img.save(buf, format=formato)
    buf.seek(0)
    return buf


def test_firma_webp_se_normaliza_y_firma_invalida_se_rechaza(entorno_actas):
    """Una firma WEBP con fondo blanco se guarda como PNG 900×300 transparente; un falso PNG se rechaza."""
    from PIL import Image

    app = entorno_actas['app']
    ficha = entorno_actas['ficha']
    client = app.test_client()
    _iniciar_sesion(client, entorno_actas['inst'].correo)

    client.post(f'/instructor/fichas/{ficha.id}/formatos/actas/nueva/inicio', data={})
    with app.app_context():
        acta_id = ActaFicha.query.filter_by(ficha_id=ficha.id, tipo='inicio').one().id

    asistentes = json.dumps([
        {'nombre': 'Miguel Tejedor', 'dependencia': 'INSTRUCTOR', 'aprueba': 'SI', 'observacion': 'OK', 'firma_texto': ''},
    ])
    resp = client.post(
        f'/instructor/fichas/{ficha.id}/formatos/actas/{acta_id}',
        data={
            'accion': 'guardar',
            'compromisos_json': '[]',
            'asistentes_json': asistentes,
            'anexos_imagenes_json': '[]',
            'asistente_firma_0': (_firma_con_fondo('WEBP'), 'firma_movil.webp'),
        },
        content_type='multipart/form-data',
        follow_redirects=True,
    )
    assert 'Borrador guardado correctamente' in resp.get_data(as_text=True)

    with app.app_context():
        acta = db.session.get(ActaFicha, acta_id)
        ruta = acta.asistentes[0]['firma_imagen_ruta']
        assert ruta.endswith('.png')
        from pathlib import Path
        with Image.open(Path(app.config['UPLOAD_FOLDER']) / ruta) as img:
            assert img.size == (900, 300)
            assert img.getpixel((0, 0))[3] == 0
            assert img.getpixel((450, 150))[3] == 255

    resp_falsa = client.post(
        f'/instructor/fichas/{ficha.id}/formatos/actas/{acta_id}',
        data={
            'accion': 'guardar',
            'compromisos_json': '[]',
            'asistentes_json': asistentes,
            'anexos_imagenes_json': '[]',
            'asistente_firma_0': (io.BytesIO(b'no soy una imagen'), 'firma.png'),
        },
        content_type='multipart/form-data',
        follow_redirects=True,
    )
    assert 'no es una imagen válida' in resp_falsa.get_data(as_text=True)
    with app.app_context():
        assert db.session.get(ActaFicha, acta_id).asistentes[0]['firma_imagen_ruta'] == ruta


def test_formulario_acta_no_usa_carga_reanudable_y_acepta_todos_los_formatos(entorno_actas):
    """Regresión: la carga reanudable rechazaba los campos de firma con
    «Este formulario no admite el archivo seleccionado». El formulario del acta
    se excluye con data-sin-progreso y cada formato de imagen llega al servidor."""
    import re

    from PIL import Image

    from app.services.cargas_acceso import resolver_destino
    from app.services.cargas_errores import ErrorCarga

    app = entorno_actas['app']
    ficha = entorno_actas['ficha']
    client = app.test_client()
    _iniciar_sesion(client, entorno_actas['inst'].correo)
    client.post(f'/instructor/fichas/{ficha.id}/formatos/actas/nueva/inicio', data={})
    with app.app_context():
        acta_id = ActaFicha.query.filter_by(ficha_id=ficha.id, tipo='inicio').one().id

    url = f'/instructor/fichas/{ficha.id}/formatos/actas/{acta_id}'
    html = client.get(url).get_data(as_text=True)
    etiqueta_form = re.search(r'<form id="form-acta"[^>]*>', html).group(0)
    assert 'data-sin-progreso' in etiqueta_form

    # Causa documentada: la carga reanudable no conoce los campos dinámicos de firma.
    with app.test_request_context():
        with pytest.raises(ErrorCarga, match='no admite el archivo seleccionado'):
            resolver_destino(url, 'asistente_firma_0')

    asistentes = json.dumps([
        {'nombre': 'Miguel Tejedor', 'dependencia': 'INSTRUCTOR', 'aprueba': 'SI', 'observacion': 'OK', 'firma_texto': ''},
    ])
    for formato, nombre in (('PNG', 'f.png'), ('JPEG', 'f.jpg'), ('GIF', 'f.gif'), ('BMP', 'f.bmp'), ('TIFF', 'f.tiff')):
        resp = client.post(
            url,
            data={
                'accion': 'guardar',
                'compromisos_json': '[]',
                'asistentes_json': asistentes,
                'anexos_imagenes_json': '[]',
                'asistente_firma_0': (_firma_con_fondo(formato), nombre),
            },
            content_type='multipart/form-data',
            follow_redirects=True,
        )
        assert 'Borrador guardado correctamente' in resp.get_data(as_text=True), formato
        with app.app_context():
            from pathlib import Path
            ruta = db.session.get(ActaFicha, acta_id).asistentes[0]['firma_imagen_ruta']
            with Image.open(Path(app.config['UPLOAD_FOLDER']) / ruta) as img:
                assert img.size == (900, 300), formato


def test_rampa_fondo_firma_calcula_alfa_en_extremos_y_transicion():
    from app.services.actas_firmas import _rampa_fondo

    assert _rampa_fondo(0) == 255
    assert _rampa_fondo(255) == 0
    assert 0 < _rampa_fondo(225) < 255
