"""Pruebas de integración (Tier 2 / Tier 4) del flujo GFPI-F-134 V05."""

import io
import json
import secrets
import unittest
from datetime import date
from tempfile import TemporaryDirectory

import openpyxl

from app import create_app, db
from app.models import (
    ArchivoFichaVersion,
    Ficha,
    Instructor,
    JuicioEvaluativo,
    Aprendiz,
    PlaneacionPedagogica,
    TIPO_PLANEACION,
    TIPO_PROGRAMA,
)
from app.services.planeacion_fuentes import (
    normalizar_modalidad,
    normalizar_regional_centro,
)
from app.services.versiones_archivos import actualizar_estado, crear_version
from werkzeug.datastructures import FileStorage
from tests.apoyo_programa import crear_programa_pdf


class PlaneacionV05RutasTestCase(unittest.TestCase):
    def setUp(self):
        self.carpeta = TemporaryDirectory()
        self.app = create_app({
            'TESTING': True,
            'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
            'SQLALCHEMY_ENGINE_OPTIONS': {},
            'WTF_CSRF_ENABLED': False,
            'RATELIMIT_ENABLED': False,
            'UPLOAD_FOLDER': self.carpeta.name,
        })
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()

        self.instructor = Instructor(
            nombre='Miguel Ángel Tejedor',
            correo='miguel@sena.edu.co',
            rol='colaborador',
        )
        self.instructor.set_password('ClaveSegura123!')
        self.otro = Instructor(
            nombre='Otro Instructor',
            correo='otro@sena.edu.co',
            rol='colaborador',
        )
        self.otro.set_password('ClaveSegura123!')
        db.session.add_all([self.instructor, self.otro])
        db.session.flush()

        self.ficha = Ficha(
            codigo='3235642',
            codigo_ficha='3235642',
            codigo_programa='228118',
            nombre_programa='ANALISIS Y DESARROLLO DE SOFTWARE.',
            instructor_id=self.instructor.id,
            fecha_inicio=date(2026, 1, 15),
            fecha_fin=date(2027, 10, 15),
        )
        db.session.add(self.ficha)
        db.session.flush()

        ruta_pdf = crear_programa_pdf(self.carpeta.name)
        with open(ruta_pdf, 'rb') as fp:
            storage = FileStorage(stream=io.BytesIO(fp.read()), filename='programa.pdf')
            ver_prog = crear_version(storage, self.ficha.id, self.instructor.id, TIPO_PROGRAMA)
            actualizar_estado(ver_prog, 'procesado', detalle='Cargado en prueba')

        db.session.commit()
        self.client = self.app.test_client()
        with self.client.session_transaction() as sess:
            sess['_user_id'] = str(self.instructor.id)
            sess['_fresh'] = True

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()
        self.carpeta.cleanup()

    def test_normalizadores_institucionales_cgao(self):
        self.assertEqual(
            normalizar_regional_centro('68 - REGIONAL SANTANDER', '9546 - CENTRO DE GESTION AGROEMPRESARIAL DEL ORIENTE'),
            'Regional Santander, Centro de Gestión Agroempresarial del Oriente',
        )
        self.assertEqual(
            normalizar_regional_centro('05 - REGIONAL ANTIOQUIA', '9101 - CENTRO DE SERVICIOS'),
            'Regional Antioquia, Centro De Servicios',
        )
        self.assertEqual(normalizar_modalidad('VIRTUAL'), 'Virtual')
        self.assertEqual(normalizar_modalidad('PRESENCIAL'), 'Presencial')

    def test_editor_guardar_publicar_y_descargar_v05(self):
        resp = self.client.get(f'/instructor/fichas/{self.ficha.id}/formatos/planeacion-v05')
        self.assertEqual(resp.status_code, 200)
        self.assertIn('GFPI-F-134 Versión 05', resp.get_data(as_text=True))

        resp_regen = self.client.post(
            f'/instructor/fichas/{self.ficha.id}/formatos/planeacion-v05/regenerar',
            data={
                'clasificacion_informacion': 'publica',
                'fecha_elaboracion': '2026-12-05',
                'modalidad_formacion': 'Presencial',
                'porcentaje_directo': '80',
                'incluir_etapa_practica': '1',
                'nombre_proyecto': 'Software control de acceso CGAO Vélez',
                'codigo_proyecto': 'PRY-3235642',
            },
            follow_redirects=True,
        )
        self.assertEqual(resp_regen.status_code, 200)
        vigente = PlaneacionPedagogica.query.filter_by(ficha_id=self.ficha.id, es_vigente=True).first()
        self.assertIsNotNone(vigente)
        self.assertEqual(vigente.nombre_proyecto, 'Software control de acceso CGAO Vélez')
        self.assertTrue(len(vigente.filas) >= 4)

        filas_editadas = list(vigente.filas)
        filas_editadas[0]['observaciones'] = 'Validada por equipo pedagógico Vélez'
        resp_pub = self.client.post(
            f'/instructor/fichas/{self.ficha.id}/formatos/planeacion-v05/guardar',
            data={
                'accion': 'publicar',
                'clasificacion_informacion': 'publica',
                'fecha_elaboracion': '2026-12-05',
                'denominacion_programa': vigente.denominacion_programa,
                'modalidad_formacion': 'Presencial',
                'tipo_formacion': 'Titulada',
                'codigo_version_programa': '228118 v 1',
                'codigo_programa_base': '228118',
                'nombre_proyecto': 'Software control de acceso CGAO Vélez',
                'codigo_proyecto': 'PRY-3235642',
                'regional_centro': vigente.regional_centro,
                'porcentaje_directo': '80',
                'incluir_etapa_practica': '1',
                'equipo_curricular_json': json.dumps(vigente.equipo_curricular),
                'filas_json': json.dumps(filas_editadas),
            },
            follow_redirects=True,
        )
        self.assertEqual(resp_pub.status_code, 200)
        db.session.refresh(vigente)
        self.assertTrue(vigente.esta_publicada)
        self.assertEqual(vigente.clasificacion_etiqueta, 'Pública')
        self.assertIn('PlaneacionPedagogica', repr(vigente))
        self.assertIsNotNone(vigente.version_archivo_publicada_id)

        ver_plan = ArchivoFichaVersion.query.filter_by(
            ficha_id=self.ficha.id, tipo=TIPO_PLANEACION, estado='procesado'
        ).first()
        self.assertIsNotNone(ver_plan)

        resp_dl = self.client.get(f'/instructor/fichas/{self.ficha.id}/formatos/planeacion-v05/descargar')
        self.assertEqual(resp_dl.status_code, 200)
        wb = openpyxl.load_workbook(io.BytesIO(resp_dl.data), data_only=False)
        self.assertEqual(wb['PLANEACION']['P2'].value, 'Versión: 05')

        resp_nueva = self.client.post(
            f'/instructor/fichas/{self.ficha.id}/formatos/planeacion-v05/guardar',
            data={
                'accion': 'nueva_version',
                'clasificacion_informacion': 'publica_reservada',
                'fecha_elaboracion': '05/12/2026',
                'denominacion_programa': vigente.denominacion_programa,
                'modalidad_formacion': 'Virtual',
                'tipo_formacion': 'Complementaria',
                'codigo_version_programa': '228118 v 1',
                'codigo_programa_base': '228118',
                'nombre_proyecto': 'No aplica',
                'codigo_proyecto': 'No aplica',
                'regional_centro': vigente.regional_centro,
                'porcentaje_directo': '80',
                'equipo_curricular_json': '[]',
                'filas_json': json.dumps(filas_editadas),
            },
            follow_redirects=True,
        )
        self.assertEqual(resp_nueva.status_code, 200)
        self.assertEqual(self.client.get('/instructor/formatos').status_code, 200)
        self.assertEqual(self.client.get(f'/instructor/fichas/{self.ficha.id}/formatos').status_code, 200)
        resp_plan = self.client.get(f'/instructor/fichas/{self.ficha.id}/planeacion')
        self.assertEqual(resp_plan.status_code, 200)
        html_plan = resp_plan.get_data(as_text=True)
        self.assertIn('Descargar V05 (.xlsx)', html_plan)
        self.assertIn('Generada GFPI-F-134 V05', html_plan)

        # Regenerar conservando ediciones previas y migrar desde la planeación cargada
        resp_cons = self.client.post(
            f'/instructor/fichas/{self.ficha.id}/formatos/planeacion-v05/regenerar',
            data={
                'porcentaje_directo': '80',
                'incluir_etapa_practica': '1',
                'conservar_ediciones': '1',
                'nombre_proyecto': 'Software control de acceso CGAO Vélez',
            },
            follow_redirects=True,
        )
        self.assertEqual(resp_cons.status_code, 200)
        resp_mig = self.client.post(
            f'/instructor/fichas/{self.ficha.id}/formatos/planeacion-v05/migrar-cargada',
            follow_redirects=True,
        )
        self.assertEqual(resp_mig.status_code, 200)
        self.assertIn('Comparación: Planeación cargada vs. GFPI-F-134 V05', resp_mig.get_data(as_text=True))

    def test_reconstruccion_sin_pdf_desde_juicios_y_reutilizacion_hermana(self):
        ficha2 = Ficha(
            codigo='3235999',
            codigo_ficha='3235999',
            codigo_programa='999111',
            nombre_programa='PROGRAMA SIN PDF',
            instructor_id=self.instructor.id,
        )
        db.session.add(ficha2)
        db.session.flush()
        apr = Aprendiz(documento='1001', nombre='Ana', apellidos='Ruiz', ficha_id=ficha2.id)
        db.session.add(apr)
        db.session.flush()
        db.session.add(JuicioEvaluativo(
            ficha_id=ficha2.id,
            aprendiz_id=apr.id,
            competencia='220501046 - Utilizar herramientas informáticas',
            resultado_aprendizaje='01 - Alistar herramientas TIC',
            juicio='POR EVALUAR',
        ))
        db.session.commit()

        resp = self.client.get(f'/instructor/fichas/{ficha2.id}/formatos/planeacion-v05')
        self.assertEqual(resp.status_code, 200)
        self.assertIn('Alistar herramientas TIC', resp.get_data(as_text=True))

        # Reutilización de proyecto desde ficha hermana del mismo código 228118
        self.client.post(
            f'/instructor/fichas/{self.ficha.id}/formatos/planeacion-v05/regenerar',
            data={
                'nombre_proyecto': 'Proyecto Maestro 228118',
                'codigo_proyecto': 'PRY-MAESTRO',
                'porcentaje_directo': '80',
                'incluir_etapa_practica': '1',
            },
        )
        ficha3 = Ficha(
            codigo='3235777',
            codigo_ficha='3235777',
            codigo_programa='228118',
            nombre_programa='ANALISIS Y DESARROLLO DE SOFTWARE.',
            instructor_id=self.instructor.id,
        )
        db.session.add(ficha3)
        db.session.commit()
        resp3 = self.client.get(f'/instructor/fichas/{ficha3.id}/formatos/planeacion-v05')
        self.assertEqual(resp3.status_code, 200)
        self.assertIn('Proyecto Maestro 228118', resp3.get_data(as_text=True))

    def test_acceso_no_autorizado_retorna_404(self):
        with self.client.session_transaction() as sess:
            sess['_user_id'] = str(self.otro.id)
            sess['_fresh'] = True
        resp = self.client.get(f'/instructor/fichas/{self.ficha.id}/formatos/planeacion-v05')
        self.assertEqual(resp.status_code, 404)
