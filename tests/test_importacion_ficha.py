import unittest
from datetime import date
from io import BytesIO
from tempfile import TemporaryDirectory

import openpyxl
from openpyxl.utils.datetime import to_excel
from werkzeug.datastructures import FileStorage

from app import create_app, db
from app.models import (
    Aprendiz,
    ConfiguracionAlertas,
    ConfiguracionAseo,
    ConfiguracionRanking,
    Ficha,
    FichaInstructor,
    Instructor,
    JuicioEvaluativo,
    JuicioEvaluativoInstructor,
    Notificacion,
)
from app.services.importacion_ficha import (
    ErrorImportacion,
    es_reporte_oficial,
    importar_archivo,
    validar_reporte_ficha,
    _leer_archivo,
)
from app.services.alertas import notificar_juicios_importados


class ImportacionFichaTestCase(unittest.TestCase):
    def setUp(self):
        self.uploads = TemporaryDirectory()
        self.app = create_app({
            'TESTING': True,
            'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
            'SQLALCHEMY_ENGINE_OPTIONS': {},
            'WTF_CSRF_ENABLED': False,
            'RATELIMIT_ENABLED': False,
            'UPLOAD_FOLDER': self.uploads.name,
        })
        self.contexto = self.app.app_context()
        self.contexto.push()
        db.create_all()
        self.a = Instructor(nombre='Uno', correo='uno@sena.edu.co')
        self.a.set_password('x')
        self.b = Instructor(nombre='Dos', correo='dos@sena.edu.co')
        self.b.set_password('x')
        db.session.add_all([self.a, self.b])
        db.session.flush()
        self.ficha = Ficha(
            codigo='2672089',
            codigo_programa='228117',
            nombre_programa='Programa',
            instructor_id=self.a.id,
        )
        db.session.add(self.ficha)
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.contexto.pop()
        self.uploads.cleanup()

    def _archivo(self):
        libro = openpyxl.Workbook()
        hoja = libro.active
        hoja.append(['Ficha de Caracterización:', '', 2672089])
        hoja.append(['Cógigo:', '', '228117'])
        hoja.append(['Denominación:', '', 'Programa'])
        for _ in range(10):
            hoja.append([])
        hoja.append(['Tipo de Documento', 'Número de Documento', 'Nombre', 'Apellidos', 'Estado',
                     'Competencia', 'Resultado de Aprendizaje', 'Juicio de Evaluación',
                     'Fecha y Hora del Juicio Evaluativo', 'Funcionario que registro el juicio evaluativo'])
        fila = ['CC', '1001', 'Ana', 'Pérez', 'EN_FORMACION', 'Competencia 1', 'Resultado 1',
                'APROBADO', '14/03/2023', 'Instructor anterior']
        hoja.append(fila)
        hoja.append(fila)
        salida = BytesIO()
        libro.save(salida)
        salida.seek(0)
        return FileStorage(stream=salida, filename='reporte.xlsx')

    def _archivo_con_estado(self, juicio, fecha='14/03/2023', funcionario='Instructor anterior'):
        return self._archivo_con_estados((juicio, fecha, funcionario))

    def _archivo_con_estados(self, *estados):
        libro = openpyxl.Workbook()
        hoja = libro.active
        hoja.append(['Ficha de Caracterización:', '', 2672089])
        hoja.append(['Cógigo:', '', '228117'])
        hoja.append(['Denominación:', '', 'Programa'])
        for _ in range(10):
            hoja.append([])
        hoja.append([
            'Tipo de Documento', 'Número de Documento', 'Nombre', 'Apellidos', 'Estado',
            'Competencia', 'Resultado de Aprendizaje', 'Juicio de Evaluación',
            'Fecha y Hora del Juicio Evaluativo', 'Funcionario que registro el juicio evaluativo',
        ])
        for juicio, fecha, funcionario in estados:
            hoja.append([
                'CC', '1001', 'Ana', 'Pérez', 'EN_FORMACION', 'Competencia 1', 'Resultado 1',
                juicio, fecha, funcionario,
            ])
        salida = BytesIO()
        libro.save(salida)
        salida.seek(0)
        return FileStorage(stream=salida, filename='reporte.xlsx')

    def _reporte_para_crear(self):
        libro = openpyxl.Workbook()
        hoja = libro.active
        hoja.append(['Reporte de Juicios de Evaluación'])
        hoja.append(['Fecha del Reporte:', '24/06/2026'])
        hoja.append(['Ficha de Caracterización:', 3336360])
        hoja.append(['Código:', 133100])
        hoja.append(['Versión:', 2])
        hoja.append(['Denominación:', 'CONTABILIZACIÓN DE OPERACIONES COMERCIALES Y FINANCIERAS.'])
        hoja.append(['Estado de la Ficha de Caracterización:', 'EN EJECUCIÓN'])
        hoja.append(['Fecha Inicio:', to_excel(date(2025, 9, 29))])
        hoja.append(['Fecha Fin:', '28/12/2026'])
        hoja.append(['Modalidad de Formación:', 'VIRTUAL'])
        hoja.append(['Regional:', '68 - REGIONAL SANTANDER'])
        hoja.append(['Centro de Formación:', 'CENTRO DE GESTIÓN AGROEMPRESARIAL DEL ORIENTE'])
        hoja.append([
            'Tipo de Documento',
            'Número de Documento',
            'Nombre',
            'Apellidos',
            'Estado',
            'Competencia',
            'Resultado de Aprendizaje',
            'Juicio de Evaluación',
            'Fecha y Hora del Juicio Evaluativo',
            'Funcionario que registro el juicio evaluativo',
        ])
        hoja.append([
            'CC',
            1000271292,
            'MARIO ANDRÉS',
            'CASTILLO MAESTRE',
            'EN FORMACION',
            '2 - RESULTADOS DE APRENDIZAJE ETAPA PRÁCTICA',
            '601427 - APLICAR EN LA RESOLUCIÓN DE PROBLEMAS',
            'APROBADO',
            '24/06/2026 08:15',
            'Instructor anterior',
        ])
        salida = BytesIO()
        libro.save(salida)
        salida.seek(0)
        return FileStorage(stream=salida, filename='Reporte de Juicios Evaluativos.xlsx')

    def test_reporte_compartido_vincula_y_actualiza_ficha_para_todos(self):
        # El primero crea la ficha; el segundo se vincula sin duplicarla y actualiza sus datos.
        importar_archivo(self._reporte_para_crear(), None, self.a.id, crear_ficha=True)
        db.session.commit()
        ficha = Ficha.query.filter_by(codigo='3336360').one()
        aprendiz = Aprendiz.query.filter_by(ficha_id=ficha.id).one()
        ficha.fecha_fin = date(2027, 3, 31)
        aprendiz.estado = 'CONDICIONADO'
        db.session.commit()

        resultado = importar_archivo(self._reporte_para_crear(), None, self.b.id, crear_ficha=True)
        db.session.commit()
        self.assertFalse(resultado['ficha_creada'])
        self.assertFalse(resultado['solo_agregar'])
        self.assertEqual(Ficha.query.filter_by(codigo='3336360').count(), 1)
        self.assertEqual(resultado['actualizados'], 1)
        db.session.refresh(ficha)
        db.session.refresh(aprendiz)
        self.assertEqual(ficha.fecha_fin, date(2026, 12, 28))
        self.assertEqual(aprendiz.estado, 'EN_FORMACION')
        self.assertIsNotNone(FichaInstructor.query.filter_by(
            ficha_id=ficha.id, instructor_id=self.b.id).first())

    def test_reporte_consolida_aprendiz_y_juicio(self):
        resultado = importar_archivo(self._archivo(), self.ficha, self.a.id)
        db.session.commit()
        self.assertEqual(resultado['nuevos'], 1)
        self.assertEqual(resultado['juicios_nuevos'], 1)
        self.assertEqual(Aprendiz.query.count(), 1)
        self.assertEqual(JuicioEvaluativo.query.count(), 1)
        self.assertEqual(JuicioEvaluativoInstructor.query.count(), 1)
        self.assertEqual(len(resultado['aprendices_juicios_modificados']), 1)
        self.assertTrue(resultado['carga_inicial_juicios'])
        self.assertEqual(notificar_juicios_importados(resultado), 0)
        db.session.commit()
        self.assertEqual(Notificacion.query.filter_by(tipo='juicio_evaluativo').count(), 0)

        resultado2 = importar_archivo(self._archivo(), self.ficha, self.b.id)
        self.assertEqual(resultado2['aprendices_juicios_modificados'], set())
        self.assertEqual(notificar_juicios_importados(resultado2), 0)
        db.session.commit()
        self.assertEqual(resultado2['juicios_nuevos'], 0)
        self.assertEqual(resultado2['juicios_repetidos'], 2)
        self.assertEqual(JuicioEvaluativo.query.count(), 1)
        self.assertEqual(FichaInstructor.query.count(), 2)
        self.assertEqual(JuicioEvaluativoInstructor.query.count(), 2)

    def test_primera_carga_en_ficha_existente_no_notifica_aprendices(self):
        resultado = importar_archivo(self._archivo(), self.ficha, self.a.id)

        self.assertTrue(resultado.get('carga_inicial_juicios'))
        db.session.commit()
        self.assertEqual(notificar_juicios_importados(resultado), 0)
        db.session.commit()
        self.assertEqual(Notificacion.query.filter_by(tipo='juicio_evaluativo').count(), 0)

    def test_estado_final_evaluado_en_filas_repetidas_genera_un_aviso(self):
        inicial = importar_archivo(
            self._archivo_con_estado('POR EVALUAR'), self.ficha, self.a.id,
        )
        self.assertTrue(inicial['carga_inicial_juicios'])
        self.assertEqual(notificar_juicios_importados(inicial), 0)
        db.session.commit()

        resultado = importar_archivo(
            self._archivo_con_estados(
                ('POR EVALUAR', '14/03/2023', 'Instructor anterior'),
                ('APROBADO', '15/03/2023', 'Instructor actual'),
            ),
            self.ficha,
            self.a.id,
        )

        db.session.commit()
        juicio = JuicioEvaluativo.query.one()
        self.assertEqual(juicio.juicio, 'APROBADO')
        self.assertFalse(resultado['carga_inicial_juicios'])
        self.assertEqual(resultado['aprendices_juicios_modificados'], {juicio.aprendiz_id})
        self.assertEqual(notificar_juicios_importados(resultado), 1)
        db.session.commit()
        self.assertEqual(Notificacion.query.filter_by(tipo='juicio_evaluativo').count(), 1)

    def test_estado_final_pendiente_no_genera_aviso_aunque_antes_fuera_evaluado(self):
        inicial = importar_archivo(
            self._archivo_con_estado('APROBADO'), self.ficha, self.a.id,
        )
        self.assertTrue(inicial['carga_inicial_juicios'])
        self.assertEqual(notificar_juicios_importados(inicial), 0)
        db.session.commit()

        resultado = importar_archivo(
            self._archivo_con_estados(
                ('APROBADO', '14/03/2023', 'Instructor anterior'),
                ('POR EVALUAR', '15/03/2023', 'Instructor actual'),
            ),
            self.ficha,
            self.a.id,
        )

        db.session.commit()
        juicio = JuicioEvaluativo.query.one()
        self.assertEqual(juicio.juicio, 'POR EVALUAR')
        self.assertFalse(resultado['carga_inicial_juicios'])
        self.assertEqual(resultado['aprendices_juicios_modificados'], set())
        self.assertEqual(notificar_juicios_importados(resultado), 0)
        db.session.commit()
        self.assertEqual(Notificacion.query.filter_by(tipo='juicio_evaluativo').count(), 0)

    def test_cambio_de_estado_actualiza_el_juicio_sin_crear_duplicado(self):
        inicial = importar_archivo(
            self._archivo_con_estado('POR EVALUAR'),
            self.ficha,
            self.a.id,
        )
        self.assertEqual(inicial['aprendices_juicios_modificados'], set())
        db.session.commit()

        resultado = importar_archivo(
            self._archivo_con_estado(
                'APROBADO',
                fecha='20/03/2023',
                funcionario='Instructor actualizado',
            ),
            self.ficha,
            self.a.id,
        )
        db.session.commit()

        juicio = JuicioEvaluativo.query.one()
        self.assertEqual(resultado['juicios_nuevos'], 0)
        self.assertEqual(resultado['juicios_actualizados'], 1)
        self.assertEqual(JuicioEvaluativo.query.count(), 1)
        self.assertEqual(juicio.juicio, 'APROBADO')
        self.assertEqual(juicio.funcionario_registro, 'Instructor actualizado')
        self.assertEqual(resultado['aprendices_juicios_modificados'], {juicio.aprendiz_id})
        self.assertEqual(notificar_juicios_importados(resultado), 1)
        db.session.commit()
        self.assertEqual(Notificacion.query.filter_by(tipo='juicio_evaluativo').count(), 1)

    def test_crea_ficha_completa_desde_reporte(self):
        resultado = importar_archivo(
            self._reporte_para_crear(),
            ficha_actual=None,
            instructor_id=self.a.id,
            crear_ficha=True,
        )
        db.session.commit()

        ficha = resultado['ficha']
        aprendiz = Aprendiz.query.filter_by(ficha_id=ficha.id).one()
        self.assertTrue(resultado['ficha_creada'])
        self.assertEqual(ficha.codigo, '3336360')
        self.assertEqual(ficha.codigo_ficha, '3336360')
        self.assertEqual(ficha.codigo_programa, '133100')
        self.assertEqual(
            ficha.nombre_programa,
            'CONTABILIZACIÓN DE OPERACIONES COMERCIALES Y FINANCIERAS.',
        )
        self.assertEqual(ficha.fecha_inicio, date(2025, 9, 29))
        self.assertEqual(ficha.fecha_fin, date(2026, 12, 28))
        self.assertEqual(aprendiz.documento, '1000271292')
        self.assertEqual(aprendiz.estado, 'EN_FORMACION')
        self.assertEqual(ConfiguracionAlertas.query.filter_by(ficha_id=ficha.id).count(), 1)
        self.assertEqual(ConfiguracionRanking.query.filter_by(ficha_id=ficha.id).count(), 1)
        self.assertEqual(ConfiguracionAseo.query.filter_by(ficha_id=ficha.id).count(), 1)
        self.assertEqual(resultado['metadata']['fecha_reporte'], date(2026, 6, 24))
        self.assertEqual(notificar_juicios_importados(resultado), 0)

    def test_ruta_crea_ficha_y_redirige_a_aprendices(self):
        cliente = self.app.test_client()
        cliente.post('/login', data={'correo': self.a.correo, 'password': 'x'})
        pagina = cliente.get('/instructor/fichas', follow_redirects=True)
        self.assertIn('Importar ficha'.encode(), pagina.data)
        self.assertNotIn('Crear la ficha manualmente'.encode(), pagina.data)
        self.assertIn(b'name="archivo"', pagina.data)
        reporte = self._reporte_para_crear()

        respuesta = cliente.post(
            '/instructor/fichas/importar-reporte',
            data={'archivo': (reporte.stream, reporte.filename)},
            content_type='multipart/form-data',
            follow_redirects=True,
        )

        ficha = Ficha.query.filter_by(codigo='3336360').one()
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.request.path, f'/instructor/fichas/{ficha.id}/aprendices')
        self.assertIn(b'creada autom', respuesta.data)
        self.assertEqual(Aprendiz.query.filter_by(ficha_id=ficha.id).count(), 1)

    def test_no_crea_ficha_desde_excel_sin_metadatos_oficiales(self):
        libro = openpyxl.Workbook()
        libro.active.append(['Documento', 'Nombre', 'Apellidos'])
        libro.active.append(['1001', 'Ana', 'Pérez'])
        salida = BytesIO()
        libro.save(salida)
        salida.seek(0)
        archivo = FileStorage(stream=salida, filename='lista.xlsx')

        with self.assertRaisesRegex(ErrorImportacion, 'Ficha de Caracterizaci'):
            importar_archivo(
                archivo,
                ficha_actual=None,
                instructor_id=self.a.id,
                crear_ficha=True,
            )
        self.assertEqual(Ficha.query.count(), 1)

    def test_excel_es_fuente_de_verdad_en_ficha_creada_previamente_sin_codigo_programa(self):
        ficha_previa = Ficha(
            codigo='3336360',
            codigo_ficha='3336360',
            codigo_programa=None,
            nombre_programa='Nombre manual incompleto',
            instructor_id=self.a.id,
        )
        db.session.add(ficha_previa)
        db.session.commit()

        resultado = importar_archivo(
            self._reporte_para_crear(),
            ficha_actual=None,
            instructor_id=self.a.id,
            crear_ficha=True,
        )
        db.session.commit()

        db.session.refresh(ficha_previa)
        self.assertFalse(resultado['ficha_creada'])
        self.assertEqual(resultado['ficha'].id, ficha_previa.id)
        self.assertEqual(ficha_previa.codigo_programa, '133100')
        self.assertEqual(
            ficha_previa.nombre_programa,
            'CONTABILIZACIÓN DE OPERACIONES COMERCIALES Y FINANCIERAS.',
        )
        self.assertEqual(ficha_previa.fecha_inicio, date(2025, 9, 29))
        self.assertEqual(ficha_previa.fecha_fin, date(2026, 12, 28))
        self.assertEqual(Aprendiz.query.filter_by(ficha_id=ficha_previa.id).count(), 1)

    def test_excel_actualiza_programa_cuando_coincide_la_misma_ficha(self):
        ficha = Ficha(
            codigo='2672089',
            codigo_ficha='2672089',
            codigo_programa='228118',
            nombre_programa='Nombre anterior',
            instructor_id=self.a.id,
        )

        metadata = validar_reporte_ficha(
            ficha,
            {
                'codigo_ficha': '2672089',
                'codigo_programa': '133100',
                'nombre_programa': 'Programa Oficial Excel',
            },
        )
        self.assertEqual(metadata['codigo_programa'], '133100')
        self.assertEqual(metadata['nombre_programa'], 'Programa Oficial Excel')

    def test_bloquea_reporte_de_otra_ficha(self):
        with self.assertRaisesRegex(ErrorImportacion, 'corresponde a la ficha 9999999'):
            validar_reporte_ficha(
                self.ficha,
                {
                    'codigo_ficha': '9999999',
                    'codigo_programa': '228117',
                    'nombre_programa': 'Programa',
                },
            )

    def test_bloquea_reporte_sin_codigo_de_programa(self):
        with self.assertRaisesRegex(ErrorImportacion, 'no contiene el código del programa'):
            validar_reporte_ficha(
                self.ficha,
                {
                    'codigo_ficha': '2672089',
                    'nombre_programa': 'Programa',
                },
            )

    def test_es_reporte_oficial_identifica_metadatos(self):
        self.assertTrue(es_reporte_oficial({'codigo_ficha': '12345'}))
        self.assertTrue(es_reporte_oficial({'codigo_programa': '228118'}))
        self.assertTrue(es_reporte_oficial({'nombre_programa': 'ADSO'}))
        self.assertFalse(es_reporte_oficial({}))
        self.assertFalse(es_reporte_oficial(None))

    def test_permite_importar_plantilla_simple_en_ficha_existente(self):
        libro = openpyxl.Workbook()
        hoja = libro.active
        hoja.append(['Documento', 'Nombre', 'Apellidos', 'Tipo', 'Estado'])
        hoja.append(['1098765432', 'Carlos', 'Gomez', 'CC', 'EN_FORMACION'])
        salida = BytesIO()
        libro.save(salida)
        salida.seek(0)
        archivo = FileStorage(stream=salida, filename='plantilla_aprendices.xlsx')

        resultado = importar_archivo(
            archivo,
            ficha_actual=self.ficha,
            instructor_id=self.a.id,
            crear_ficha=False,
        )
        self.assertEqual(resultado['nuevos'], 1)
        aprendiz = Aprendiz.query.filter_by(documento='1098765432', ficha_id=self.ficha.id).one()
        self.assertEqual(aprendiz.nombre, 'Carlos')
        self.assertEqual(aprendiz.apellidos, 'Gomez')

    def test_leer_archivo_fallback_extension_cruzada(self):
        # Crear un archivo formato OpenXML (openpyxl) pero con extension .xls
        libro = openpyxl.Workbook()
        hoja = libro.active
        hoja.append(['Documento', 'Nombre', 'Apellidos'])
        hoja.append(['11223344', 'Diana', 'Ruiz'])
        salida = BytesIO()
        libro.save(salida)
        salida.seek(0)
        archivo = FileStorage(stream=salida, filename='archivo_con_extension_falsa.xls')

        metadata, registros = _leer_archivo(archivo)
        self.assertEqual(len(registros), 1)
        self.assertEqual(registros[0]['documento'], '11223344')
        self.assertEqual(registros[0]['nombre'], 'Diana')

    def test_leer_archivo_fallback_xls_con_extension_xlsx(self):
        from pathlib import Path
        contenido = (Path(__file__).parent / 'fixtures/rendimiento_metadatos.xls').read_bytes()
        archivo = FileStorage(stream=BytesIO(contenido), filename='reporte_con_extension_falsa.xlsx')
        metadata, registros = _leer_archivo(archivo)
        self.assertEqual(metadata['codigo_ficha'], '3999999')
        self.assertEqual(len(registros), 35)

    def test_ruta_cargar_excel_retorno_juicios_muestra_modal_y_ultima_carga(self):
        cliente = self.app.test_client()
        cliente.post('/login', data={'correo': self.a.correo, 'password': 'x'})
        reporte = self._archivo()

        respuesta = cliente.post(
            f'/instructor/fichas/{self.ficha.id}/cargar-excel',
            data={'archivo': (reporte.stream, reporte.filename), 'retorno': 'juicios'},
            content_type='multipart/form-data',
            follow_redirects=False,
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn(f'/instructor/fichas/{self.ficha.id}/juicios', respuesta.headers['Location'])

        vista = cliente.get(respuesta.headers['Location'])
        html = vista.get_data(as_text=True)
        self.assertEqual(vista.status_code, 200)
        self.assertIn('Última carga de juicios:', html)
        self.assertIn('modal-resumen-importacion', html)
        self.assertIn('window.mostrarResumenImportacion(', html)

    def test_cambio_nombre_archivo_no_marca_juicios_como_actualizados(self):
        primero = self._archivo_con_estado('POR EVALUAR')
        primero.filename = 'Reporte (1).xlsx'
        r1 = importar_archivo(primero, self.ficha, self.a.id)
        db.session.commit()
        self.assertEqual(r1['juicios_nuevos'], 1)

        segundo = self._archivo_con_estado('POR EVALUAR')
        segundo.filename = 'Reporte (2).xlsx'
        r2 = importar_archivo(segundo, self.ficha, self.b.id)
        db.session.commit()
        self.assertEqual(r2['juicios_nuevos'], 0)
        self.assertEqual(r2['juicios_actualizados'], 0)
        self.assertEqual(r2['juicios_repetidos'], 1)

    def test_resumen_modal_incluye_raps_evaluados_cambios_estado_y_pendientes_activos(self):
        libro_inicial = openpyxl.Workbook()
        hoja_ini = libro_inicial.active
        hoja_ini.append(['Ficha de Caracterización:', self.ficha.codigo])
        hoja_ini.append(['Código:', self.ficha.codigo_programa or '228118'])
        hoja_ini.append(['Denominación:', self.ficha.nombre_programa])
        hoja_ini.append(['Documento', 'Nombre', 'Apellidos', 'Estado', 'Competencia', 'Resultado de Aprendizaje', 'Juicio de Evaluación', 'Fecha y Hora del Juicio', 'Funcionario que registro el juicio evaluativo'])
        hoja_ini.append(['101', 'Ana', 'Zapata', 'EN FORMACION', 'Comp 1', 'RAP 1', 'POR EVALUAR', '', ''])
        hoja_ini.append(['102', 'Luis', 'Alvarez', 'EN FORMACION', 'Comp 1', 'RAP 1', 'POR EVALUAR', '', ''])
        hoja_ini.append(['103', 'Pedro', 'Retirado', 'EN FORMACION', 'Comp 1', 'RAP 1', 'POR EVALUAR', '', ''])
        s1 = BytesIO()
        libro_inicial.save(s1)
        s1.seek(0)
        importar_archivo(FileStorage(stream=s1, filename='rep1.xlsx'), self.ficha, self.a.id)
        db.session.commit()

        libro_act = openpyxl.Workbook()
        hoja_act = libro_act.active
        hoja_act.append(['Ficha de Caracterización:', self.ficha.codigo])
        hoja_act.append(['Código:', self.ficha.codigo_programa or '228118'])
        hoja_act.append(['Denominación:', self.ficha.nombre_programa])
        hoja_act.append(['Documento', 'Nombre', 'Apellidos', 'Estado', 'Competencia', 'Resultado de Aprendizaje', 'Juicio de Evaluación', 'Fecha y Hora del Juicio', 'Funcionario que registro el juicio evaluativo'])
        hoja_act.append(['101', 'Ana', 'Zapata', 'EN FORMACION', 'Comp 1', 'RAP 1', 'APROBADO', '20/04/2026 10:00', 'CC 9988 - Laura Gómez'])
        hoja_act.append(['102', 'Luis', 'Alvarez', 'CONDICIONADO', 'Comp 1', 'RAP 1', 'POR EVALUAR', '', ''])
        hoja_act.append(['103', 'Pedro', 'Retirado', 'CANCELADO', 'Comp 1', 'RAP 1', 'POR EVALUAR', '', ''])
        s2 = BytesIO()
        libro_act.save(s2)
        s2.seek(0)
        r2 = importar_archivo(FileStorage(stream=s2, filename='rep2.xlsx'), self.ficha, self.b.id)
        db.session.commit()

        modal = r2['resumen_modal']
        self.assertEqual(len(modal['cambios_estado_aprendices']), 2)
        self.assertEqual(len(modal['raps_evaluados']), 1)
        self.assertEqual(modal['raps_evaluados'][0]['competencia'], 'Comp 1')
        self.assertEqual(modal['raps_evaluados'][0]['raps'][0]['evaluador'], 'Laura Gómez')
        self.assertEqual(modal['raps_evaluados'][0]['raps'][0]['aprobados'], 1)
        # Solo Luis Alvarez (CONDICIONADO) queda pendiente; Pedro (CANCELADO) se excluye y Ana ya aprobó.
        self.assertEqual(len(modal['aprendices_pendientes']), 1)
        self.assertEqual(modal['aprendices_pendientes'][0]['documento'], '102')
        self.assertEqual(modal['aprendices_pendientes'][0]['pendientes'], 1)

    def test_resumen_importacion_texto_y_formatear_detalle_archivo(self):
        from app.services.importacion_ficha import formatear_detalle_archivo, resumen_importacion_texto

        resumen = resumen_importacion_texto({
            'nuevos': 2,
            'juicios_nuevos': 5,
            'juicios_repetidos': 10,
        })
        self.assertEqual(
            resumen,
            '2 aprendices nuevos · 5 juicios evaluativos incorporados · 10 juicios ya estaban en el historial.',
        )
        json_legado = (
            '{"nuevos": 0, "actualizados": 0, "juicios_nuevos": 0, '
            '"juicios_actualizados": 0, "juicios_repetidos": 2025, "sesiones_creadas": 0, '
            '"resumen_modal": {"aprendices_pendientes": [{"documento": "123"}]}}'
        )
        self.assertEqual(
            formatear_detalle_archivo(json_legado),
            '2025 juicios evaluativos verificados y conservados al día.',
        )
        self.assertEqual(formatear_detalle_archivo('Carga manual verificada'), 'Carga manual verificada')
        self.assertEqual(formatear_detalle_archivo(''), '')

    def test_encabezado_nombres_plural_y_reporte_html_xls(self):
        html = (
            '<html><body><table>'
            f'<tr><td>Ficha de Caracterización:</td><td>{self.ficha.codigo}</td></tr>'
            f'<tr><td>Código:</td><td>{self.ficha.codigo_programa or "228118"}</td></tr>'
            f'<tr><td>Denominación:</td><td>{self.ficha.nombre_programa}</td></tr>'
            '<tr><th>Tipo de Documento</th><th>Número de Documento</th><th>Nombres</th>'
            '<th>Apellidos</th><th>Estado</th><th>Competencia</th>'
            '<th>Resultado de Aprendizaje</th><th>Juicio de Evaluación</th>'
            '<th>Fecha y Hora del Juicio Evaluativo</th><th>Funcionario</th></tr>'
            '<tr><td>CC</td><td>1099001122</td><td>Laura</td><td>Martínez</td>'
            '<td>EN FORMACION</td><td>Comp 1</td><td>RAP 1</td><td>APROBADO</td>'
            '<td>20/04/2026 10:00</td><td>CC 123 - Docente</td></tr>'
            '</table></body></html>'
        ).encode('utf-8')
        archivo = FileStorage(stream=BytesIO(html), filename='Reporte_HTML.xls')
        resultado = importar_archivo(archivo, self.ficha, self.a.id)
        db.session.commit()
        self.assertEqual(resultado['nuevos'], 1)
        self.assertEqual(resultado['juicios_nuevos'], 1)
        aprendiz = Aprendiz.query.filter_by(documento='1099001122', ficha_id=self.ficha.id).one()
        self.assertEqual(aprendiz.nombre, 'Laura')

    def test_nombres_programa_compatibles(self):
        from app.services.importacion_texto import _nombres_programa_compatibles

        self.assertTrue(_nombres_programa_compatibles('', 'ADSO'))
        self.assertTrue(_nombres_programa_compatibles('ADSO', 'Tecnólogo en ADSO'))
        self.assertTrue(_nombres_programa_compatibles('Análisis y Desarrollo de Software', 'Analisis y Desarrollo de Software'))
        self.assertFalse(_nombres_programa_compatibles('Cocina Internacional', 'Contabilidad y Finanzas'))


if __name__ == '__main__':
    unittest.main()
