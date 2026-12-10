"""Pruebas del validador de cobertura de funciones nuevas en Git."""

import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from scripts.verificar_funciones_diff import (
    RUTA_EVIDENCIA_GATE,
    TIEMPO_LIMITE_SEGUNDOS,
    VARIABLE_TIEMPO,
    _resumen_pytest,
    cargar_llamadas,
    declara_marcador_slow,
    ejecutar_pruebas_relacionadas,
    extraer_firmas_eliminadas_diff,
    extraer_funciones_nuevas_diff,
    funciones_sin_evidencia,
    funciones_probadas_por_gate,
    fusionar_llamadas,
    incorporar_evidencia_gate,
    main,
    motivos_evidencia_desactualizada,
    obtener_diff_git,
    pruebas_fallidas_en_salida,
    refrescar_evidencia,
    refrescar_evidencia_completa,
    ruta_evidencia_por_defecto,
    seleccionar_pruebas,
    separar_funciones_movidas,
    tiempo_limite_por_defecto,
    verificar_cobertura_con_llamadas,
    verificar_pruebas_estaticas,
)

DIFF_NUEVA = (
    "diff --git a/app/foo.py b/app/foo.py\n"
    "+++ b/app/foo.py\n"
    "+def nueva():\n"
    "+    pass\n"
)


class VerificarFuncionesDiffTestCase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.raiz = Path(self.temp_dir.name)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_extraer_funciones_nuevas_ignora_tests_y_detecta_fuentes(self):
        diff_ejemplo = (
            "diff --git a/app/servicio.py b/app/servicio.py\n"
            "--- a/app/servicio.py\n"
            "+++ b/app/servicio.py\n"
            "@@ -10,0 +11,6 @@\n"
            "+def nueva_funcion(x, y):\n"
            "+    return x + y\n"
            "+\n"
            "+async def operacion_async():\n"
            "+    pass\n"
            "diff --git a/tests/test_servicio.py b/tests/test_servicio.py\n"
            "--- a/tests/test_servicio.py\n"
            "+++ b/tests/test_servicio.py\n"
            "@@ -20,0 +21,2 @@\n"
            "+def test_algo():\n"
            "+    assert True\n"
        )
        funciones = extraer_funciones_nuevas_diff(diff_ejemplo)
        self.assertEqual(len(funciones), 2)
        self.assertEqual(funciones[0]['nombre'], 'nueva_funcion')
        self.assertEqual(funciones[0]['archivo'], 'app/servicio.py')
        self.assertEqual(funciones[1]['nombre'], 'operacion_async')

    def test_separar_funciones_movidas_excluye_refactor_y_conserva_nuevas(self):
        diff_refactor = (
            "diff --git a/app/services/alertas.py b/app/services/alertas.py\n"
            "--- a/app/services/alertas.py\n"
            "+++ b/app/services/alertas.py\n"
            "@@ -10,4 +9,0 @@\n"
            "-def evaluar_regla(ficha, regla):\n"
            "-    return regla(ficha)\n"
            "-def calcular(a, b):\n"
            "-def viejo_nombre():\n"
            "diff --git a/app/services/alertas_reglas.py b/app/services/alertas_reglas.py\n"
            "new file mode 100644\n"
            "--- /dev/null\n"
            "+++ b/app/services/alertas_reglas.py\n"
            "@@ -0,0 +1,6 @@\n"
            "+def evaluar_regla(ficha, regla):\n"
            "+    return regla(ficha)\n"
            "+def calcular(a, b, c=0):\n"
            "+def nombre_nuevo():\n"
            "+def realmente_nueva():\n"
        )
        funciones = extraer_funciones_nuevas_diff(diff_refactor)
        nuevas, movidas = separar_funciones_movidas(funciones, diff_refactor)

        self.assertEqual([f['nombre'] for f in movidas], ['evaluar_regla'])
        self.assertEqual(
            [f['nombre'] for f in nuevas],
            ['calcular', 'nombre_nuevo', 'realmente_nueva'],
        )

    def test_firmas_eliminadas_ignora_pruebas_y_archivos_borrados_fuera_de_fuente(self):
        diff_texto = (
            "--- a/tests/test_alertas.py\n"
            "+++ b/tests/test_alertas.py\n"
            "-def test_algo():\n"
            "--- a/app/viejo.py\n"
            "+++ /dev/null\n"
            "-async def tarea(x):\n"
            "-    return x\n"
        )
        self.assertEqual(extraer_firmas_eliminadas_diff(diff_texto), {'async def tarea(x):'})

    def test_main_omite_funciones_movidas_sin_ejecutar_pytest(self):
        diff_movido = (
            "--- a/app/a.py\n"
            "+++ b/app/a.py\n"
            "-def mover():\n"
            "--- /dev/null\n"
            "+++ b/app/b.py\n"
            "+def mover():\n"
        )
        salida = StringIO()
        with patch('scripts.verificar_funciones_diff.obtener_diff_git', return_value=diff_movido), \
                patch('scripts.verificar_funciones_diff.refrescar_evidencia_completa') as refrescar, \
                redirect_stdout(salida):
            codigo = main(['--cached', '--raiz', str(self.raiz)])

        self.assertEqual(codigo, 0)
        refrescar.assert_not_called()
        self.assertIn('1 función(es) movida(s)', salida.getvalue())
        self.assertIn('No se detectaron funciones nuevas', salida.getvalue())

    def test_verificar_cobertura_con_llamadas_detecta_aprobadas_y_faltantes(self):
        ruta_llamadas = self.raiz / 'calls.json'
        ruta_llamadas.write_text(
            json.dumps({
                'funciones': [
                    {
                        'archivo': 'app/servicio.py',
                        'nombre': 'probada',
                        'pruebas': ['test_uno', 'test_dos'],
                    }
                ]
            }),
            encoding='utf-8',
        )

        funciones = [
            {'archivo': 'app/servicio.py', 'nombre': 'probada', 'linea_declaracion': 'def probada():'},
            {'archivo': 'app/servicio.py', 'nombre': 'huerfana', 'linea_declaracion': 'def huerfana():'},
        ]

        resultado = verificar_cobertura_con_llamadas(funciones, str(ruta_llamadas))
        self.assertEqual(len(resultado['aprobadas']), 1)
        self.assertEqual(resultado['aprobadas'][0]['nombre'], 'probada')
        self.assertEqual(len(resultado['faltantes']), 1)
        self.assertEqual(resultado['faltantes'][0]['nombre'], 'huerfana')

    def test_verificar_pruebas_estaticas_encuentra_referencias_y_metodos_magicos(self):
        directorio_tests = self.raiz / 'tests'
        directorio_tests.mkdir()
        archivo_test = directorio_tests / 'test_demo.py'
        archivo_test.write_text(
            "from app.modelo import ClaseConMetodos\n"
            "def test_referencia():\n"
            "    resultado = funcion_normal()\n"
            "    assert resultado == 1\n",
            encoding='utf-8',
        )

        funciones = [
            {'archivo': 'app/servicio.py', 'nombre': 'funcion_normal', 'linea_declaracion': 'def funcion_normal():'},
            {'archivo': 'app/modelo.py', 'nombre': '__init__', 'linea_declaracion': 'def __init__(self):'},
            {'archivo': 'app/servicio.py', 'nombre': 'sin_prueba', 'linea_declaracion': 'def sin_prueba():'},
        ]

        resultado = verificar_pruebas_estaticas(funciones, raiz_proyecto=str(self.raiz))
        self.assertEqual(len(resultado['aprobadas']), 2)
        self.assertEqual(len(resultado['faltantes']), 1)
        self.assertEqual(resultado['faltantes'][0]['nombre'], 'sin_prueba')

    def test_obtener_diff_git_captura_salida_y_tolera_errores(self):
        with patch('subprocess.run') as mock_run:
            mock_run.return_value.stdout = 'diff simulado'
            salida = obtener_diff_git(en_stage=True)
            self.assertEqual(salida, 'diff simulado')

        with patch('subprocess.run', side_effect=OSError('Error simulado')):
            salida_error = obtener_diff_git(referencia='HEAD')
            self.assertEqual(salida_error, '')

    def test_main_sin_diff_y_sin_funciones_nuevas(self):
        with patch('scripts.verificar_funciones_diff.obtener_diff_git', return_value=''):
            salida = StringIO()
            with redirect_stdout(salida):
                codigo = main([])
            self.assertEqual(codigo, 0)
            self.assertIn('No se detectaron cambios', salida.getvalue())

        with patch('scripts.verificar_funciones_diff.obtener_diff_git', return_value='diff sin funciones'):
            salida = StringIO()
            with redirect_stdout(salida):
                codigo = main([])
            self.assertEqual(codigo, 0)
            self.assertIn('No se detectaron funciones nuevas', salida.getvalue())

    def test_main_con_faltantes_devuelve_uno_y_con_aprobadas_cero(self):
        diff_simulado = (
            "diff --git a/app/foo.py b/app/foo.py\n"
            "+++ b/app/foo.py\n"
            "+def nueva():\n"
            "+    pass\n"
        )
        with patch('scripts.verificar_funciones_diff.obtener_diff_git', return_value=diff_simulado):
            with patch('scripts.verificar_funciones_diff.verificar_pruebas_estaticas') as mock_verif:
                mock_verif.return_value = {
                    'aprobadas': [],
                    'faltantes': [{'archivo': 'app/foo.py', 'nombre': 'nueva', 'linea_declaracion': 'def nueva():'}],
                }
                salida = StringIO()
                with redirect_stdout(salida):
                    codigo_fallo = main(['--raiz', str(self.raiz)])
                self.assertEqual(codigo_fallo, 1)
                self.assertIn('REGLA 5.0 DE DEVBRAIN INCUMPLIDA', salida.getvalue())

                mock_verif.return_value = {
                    'aprobadas': [{'archivo': 'app/foo.py', 'nombre': 'nueva', 'linea_declaracion': 'def nueva():', 'pruebas': ['t']}],
                    'faltantes': [],
                }
                salida_ok = StringIO()
                with redirect_stdout(salida_ok):
                    codigo_exito = main(['--raiz', str(self.raiz)])
                self.assertEqual(codigo_exito, 0)
                self.assertIn('Todas las funciones nuevas cuentan con pruebas', salida_ok.getvalue())


class RefrescoEvidenciaTestCase(unittest.TestCase):
    """La caché de ejecución se refresca sola en vez de bloquear con datos viejos."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.raiz = Path(self.temp_dir.name)
        (self.raiz / 'app').mkdir()
        (self.raiz / 'app' / 'foo.py').write_text('def nueva():\n    return 1\n', encoding='utf-8')
        (self.raiz / 'tests').mkdir()
        (self.raiz / 'tests' / 'test_foo.py').write_text(
            'def test_nueva():\n    assert True\n', encoding='utf-8'
        )
        self.evidencia = self.raiz / 'test-results' / 'function-calls.json'
        self.funciones = [
            {'archivo': 'app/foo.py', 'nombre': 'nueva', 'linea_declaracion': 'def nueva():'},
        ]

    def tearDown(self):
        self.temp_dir.cleanup()

    @staticmethod
    def _registro_fresco(destino, pruebas=('tests/test_foo.py::test_nueva',)):
        destino = Path(destino)
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(
            json.dumps({'funciones': [{
                'archivo': 'app/foo.py', 'nombre': 'nueva',
                'linea_inicio': 1, 'pruebas': list(pruebas),
            }]}),
            encoding='utf-8',
        )

    def _ejecutar_falso(self, codigo=0, salida=''):
        def falso(archivos, destino, raiz, tiempo_limite):
            if codigo == 0:
                self._registro_fresco(destino)
            return {'codigo': codigo, 'salida': salida, 'segundos': 0.1,
                    'error': None, 'archivos': archivos}
        return falso

    def test_seleccionar_pruebas_elige_por_modulo_importacion_y_nombre(self):
        (self.raiz / 'tests' / 'test_aseo_extra.py').write_text(
            'def test_x():\n    assert True\n', encoding='utf-8'
        )
        (self.raiz / 'tests' / 'test_importa.py').write_text(
            'from app.services.aseo import cargas_pendientes\n', encoding='utf-8'
        )
        (self.raiz / 'tests' / 'test_ajeno.py').write_text(
            'def test_y():\n    assert True\n', encoding='utf-8'
        )
        funciones = [{'archivo': 'app/services/aseo.py', 'nombre': '_cargas_totales',
                      'linea_declaracion': 'def _cargas_totales('}]

        elegidos = seleccionar_pruebas(funciones, self.raiz)

        self.assertIn('tests/test_aseo_extra.py', elegidos)
        self.assertNotIn('tests/test_ajeno.py', elegidos)
        self.assertNotIn('tests/test_importa.py', elegidos, 'la primera pasada no arrastra suites ajenas')

        ampliados = seleccionar_pruebas(funciones, self.raiz, ampliar=True)
        self.assertIn('tests/test_importa.py', ampliados)

        (self.raiz / 'tests' / 'test_referencia.py').write_text(
            'def test_z():\n    valor = cargas_pendientes\n', encoding='utf-8'
        )
        elegidos_por_nombre = seleccionar_pruebas(
            [{'archivo': 'app/otro.py', 'nombre': 'cargas_pendientes',
              'linea_declaracion': 'def cargas_pendientes('}],
            self.raiz,
        )
        self.assertIn('tests/test_referencia.py', elegidos_por_nombre)

    def test_seleccionar_pruebas_sin_candidatas_devuelve_vacio(self):
        self.assertEqual(seleccionar_pruebas([], self.raiz), [])
        self.assertEqual(
            seleccionar_pruebas([{'archivo': 'worker.py', 'nombre': 'inexistente',
                                  'linea_declaracion': 'def inexistente():'}], self.raiz),
            [],
        )

    def test_motivos_evidencia_desactualizada_detecta_ausencia_y_antiguedad(self):
        self.assertEqual(
            motivos_evidencia_desactualizada(self.funciones, self.evidencia, self.raiz),
            ['no hay registro de ejecución de pruebas'],
        )

        self.evidencia.parent.mkdir(parents=True)
        self.evidencia.write_text(
            json.dumps({'funciones': [{'archivo': 'app/foo.py', 'nombre': 'otra', 'pruebas': ['t']}]}),
            encoding='utf-8',
        )
        self.assertIn(
            'sin invocación registrada',
            motivos_evidencia_desactualizada(self.funciones, self.evidencia, self.raiz)[0],
        )

        self._registro_fresco(self.evidencia)
        self.assertEqual(motivos_evidencia_desactualizada(self.funciones, self.evidencia, self.raiz), [])

        atrasado = (self.raiz / 'app' / 'foo.py').stat().st_mtime - 120
        os.utime(self.evidencia, (atrasado, atrasado))
        self.assertIn(
            'anterior al último cambio',
            motivos_evidencia_desactualizada(self.funciones, self.evidencia, self.raiz)[0],
        )

    def test_cargar_llamadas_tolera_archivo_ausente_o_corrupto(self):
        self.assertEqual(cargar_llamadas(self.raiz / 'nada.json'), {'funciones': []})
        roto = self.raiz / 'roto.json'
        roto.write_text('{no es json', encoding='utf-8')
        self.assertEqual(cargar_llamadas(roto), {'funciones': []})

    def test_fusionar_llamadas_acumula_pruebas_y_actualiza_la_linea(self):
        previas = {'funciones': [
            {'archivo': 'app/a.py', 'nombre': 'f', 'linea_inicio': 10, 'pruebas': ['t1']},
            {'archivo': 'app/a.py', 'nombre': 'fuera', 'linea_inicio': 5, 'pruebas': ['t9']},
        ]}
        nuevas = {'pruebas_aprobadas': 2, 'funciones': [
            {'archivo': 'app/a.py', 'nombre': 'f', 'linea_inicio': 12, 'pruebas': ['t2']},
            {'archivo': 'app/a.py', 'nombre': 'g', 'linea_inicio': 20, 'pruebas': ['t3']},
        ]}

        fusion = fusionar_llamadas(previas, nuevas)
        por_nombre = {entrada['nombre']: entrada for entrada in fusion['funciones']}

        self.assertEqual(por_nombre['f']['pruebas'], ['t1', 't2'])
        self.assertEqual(por_nombre['f']['linea_inicio'], 12)
        self.assertEqual(por_nombre['g']['pruebas'], ['t3'])
        self.assertEqual(por_nombre['fuera']['pruebas'], ['t9'])
        self.assertEqual(fusion['pruebas_aprobadas'], 2)

    def test_ruta_evidencia_por_defecto_prefiere_el_registro_existente(self):
        self.assertEqual(
            ruta_evidencia_por_defecto(self.raiz),
            self.raiz / 'test-results' / 'function-calls.json',
        )
        alternativa = self.raiz / 'test-results' / 'calls.json'
        alternativa.parent.mkdir(parents=True)
        alternativa.write_text('{}', encoding='utf-8')
        self.assertEqual(ruta_evidencia_por_defecto(self.raiz), alternativa)

    def test_resumen_pytest_recorta_a_las_ultimas_lineas_utiles(self):
        self.assertEqual(_resumen_pytest(''), '')
        self.assertEqual(_resumen_pytest('a\n\n  \nb\n'), 'a\nb')
        self.assertEqual(len(_resumen_pytest('\n'.join(str(i) for i in range(40))).splitlines()), 12)

    def test_ejecutar_pruebas_relacionadas_invoca_pytest_con_el_registro(self):
        destino = self.raiz / 'test-results' / 'fresco.json'
        with patch('scripts.verificar_funciones_diff.subprocess.run') as mock_run:
            mock_run.return_value.returncode = 0
            mock_run.return_value.stdout = 'ok'
            mock_run.return_value.stderr = ''
            resultado = ejecutar_pruebas_relacionadas(['tests/test_foo.py'], destino, self.raiz, 60)

        comando = mock_run.call_args[0][0]
        self.assertIn('tests/test_foo.py', comando)
        self.assertIn(f'--function-calls-json={destino}', comando)
        self.assertEqual(mock_run.call_args[1]['cwd'], str(self.raiz))
        self.assertEqual(resultado['codigo'], 0)
        self.assertTrue(destino.parent.exists())

    def test_ejecutar_pruebas_relacionadas_excluye_slow_si_esta_declarado(self):
        (self.raiz / 'pytest.ini').write_text(
            '[pytest]\nmarkers =\n    slow: prueba lenta\n', encoding='utf-8'
        )
        destino = self.raiz / 'test-results' / 'fresco.json'
        with patch('scripts.verificar_funciones_diff.subprocess.run') as mock_run:
            mock_run.return_value.returncode = 0
            mock_run.return_value.stdout = 'ok'
            mock_run.return_value.stderr = ''
            ejecutar_pruebas_relacionadas(['tests/test_foo.py'], destino, self.raiz, 60)

        comando = mock_run.call_args[0][0]
        self.assertEqual(comando[-3:-1], ['-m', 'not slow'])

    def test_ejecutar_pruebas_relacionadas_no_excluye_slow_sin_declaracion(self):
        destino = self.raiz / 'test-results' / 'fresco.json'
        with patch('scripts.verificar_funciones_diff.subprocess.run') as mock_run:
            mock_run.return_value.returncode = 0
            mock_run.return_value.stdout = 'ok'
            mock_run.return_value.stderr = ''
            ejecutar_pruebas_relacionadas(['tests/test_foo.py'], destino, self.raiz, 60)

        self.assertNotIn('not slow', mock_run.call_args[0][0])

    def test_declara_marcador_slow_lee_ini_y_toml(self):
        self.assertFalse(declara_marcador_slow(self.raiz))
        (self.raiz / 'pytest.ini').write_text(
            '[pytest]\nmarkers =\n    slow: lenta\n', encoding='utf-8'
        )
        self.assertTrue(declara_marcador_slow(self.raiz))

    def test_declara_marcador_slow_detecta_pyproject(self):
        (self.raiz / 'pyproject.toml').write_text(
            '[tool.pytest.ini_options]\nmarkers = [\n  "slow: lenta",\n]\n', encoding='utf-8'
        )
        self.assertTrue(declara_marcador_slow(self.raiz))

    def test_ejecutar_pruebas_relacionadas_usa_xdist_con_varios_archivos(self):
        destino = self.raiz / 'test-results' / 'fresco.json'
        archivos = [f'tests/test_{i}.py' for i in range(4)]
        with patch('scripts.verificar_funciones_diff._tiene_xdist', return_value=True), \
                patch('scripts.verificar_funciones_diff.subprocess.run') as mock_run:
            mock_run.return_value.returncode = 0
            mock_run.return_value.stdout = 'ok'
            mock_run.return_value.stderr = ''
            ejecutar_pruebas_relacionadas(archivos, destino, self.raiz, 60)

        self.assertEqual(mock_run.call_args[0][0][-3:-1], ['-n', '4'])

    def test_ejecutar_pruebas_relacionadas_no_usa_xdist_sin_libreria(self):
        destino = self.raiz / 'test-results' / 'fresco.json'
        archivos = [f'tests/test_{i}.py' for i in range(4)]
        with patch('scripts.verificar_funciones_diff._tiene_xdist', return_value=False), \
                patch('scripts.verificar_funciones_diff.subprocess.run') as mock_run:
            mock_run.return_value.returncode = 0
            mock_run.return_value.stdout = 'ok'
            mock_run.return_value.stderr = ''
            ejecutar_pruebas_relacionadas(archivos, destino, self.raiz, 60)

        self.assertNotIn('-n', mock_run.call_args[0][0])

    def test_ejecutar_pruebas_relacionadas_reporta_tiempo_agotado(self):
        destino = self.raiz / 'test-results' / 'fresco.json'
        with patch(
            'scripts.verificar_funciones_diff.subprocess.run',
            side_effect=subprocess.TimeoutExpired(cmd='pytest', timeout=1),
        ):
            resultado = ejecutar_pruebas_relacionadas(['tests/test_foo.py'], destino, self.raiz, 1)

        self.assertIsNone(resultado['codigo'])
        self.assertIn('tiempo agotado', resultado['error'])

    def test_refrescar_evidencia_fusiona_y_limpia_el_temporal(self):
        with patch(
            'scripts.verificar_funciones_diff.ejecutar_pruebas_relacionadas',
            side_effect=self._ejecutar_falso(),
        ):
            resultado = refrescar_evidencia(self.funciones, self.raiz, self.evidencia)

        self.assertEqual(resultado['estado'], 'actualizada')
        guardado = json.loads(self.evidencia.read_text(encoding='utf-8'))
        self.assertEqual(guardado['funciones'][0]['nombre'], 'nueva')
        self.assertFalse((self.evidencia.parent / '.function-calls-fresco.json').exists())

    def test_refrescar_evidencia_sin_pruebas_relacionadas_no_ejecuta(self):
        with patch('scripts.verificar_funciones_diff.ejecutar_pruebas_relacionadas') as mock_run:
            resultado = refrescar_evidencia([], self.raiz, self.evidencia)
        self.assertEqual(resultado['estado'], 'sin_pruebas')
        mock_run.assert_not_called()

    def test_refrescar_evidencia_reporta_pruebas_fallidas_y_sin_recoleccion(self):
        with patch(
            'scripts.verificar_funciones_diff.ejecutar_pruebas_relacionadas',
            side_effect=self._ejecutar_falso(codigo=1, salida='FAILED test_nueva'),
        ):
            fallidas = refrescar_evidencia(self.funciones, self.raiz, self.evidencia)
        self.assertEqual(fallidas['estado'], 'pruebas_fallidas')

        with patch(
            'scripts.verificar_funciones_diff.ejecutar_pruebas_relacionadas',
            side_effect=self._ejecutar_falso(codigo=5),
        ):
            vacia = refrescar_evidencia(self.funciones, self.raiz, self.evidencia)
        self.assertEqual(vacia['estado'], 'sin_pruebas')

    def test_funciones_sin_evidencia_ignora_registros_sin_pruebas(self):
        self.evidencia.parent.mkdir(parents=True)
        self.evidencia.write_text(json.dumps({'funciones': [
            {'archivo': 'app/foo.py', 'nombre': 'nueva', 'linea_inicio': 1, 'pruebas': []},
        ]}), encoding='utf-8')

        self.assertEqual(
            [item['nombre'] for item in funciones_sin_evidencia(self.funciones, self.evidencia)],
            ['nueva'],
        )
        self._registro_fresco(self.evidencia)
        self.assertEqual(funciones_sin_evidencia(self.funciones, self.evidencia), [])

    def test_seleccionar_pruebas_respeta_los_archivos_ya_ejecutados(self):
        elegidos = seleccionar_pruebas(self.funciones, self.raiz, excluir=('tests/test_foo.py',))
        self.assertNotIn('tests/test_foo.py', elegidos)

    def test_refrescar_evidencia_completa_amplia_solo_si_falta_una_funcion(self):
        segunda = {'archivo': 'app/foo.py', 'nombre': 'otra', 'linea_declaracion': 'def otra():'}
        llamadas = []

        def falso(funciones, raiz, ruta, tiempo_limite, ampliar=False, excluir=()):
            llamadas.append({'nombres': [f['nombre'] for f in funciones],
                             'ampliar': ampliar, 'excluir': tuple(excluir)})
            entradas = [
                {'archivo': f['archivo'], 'nombre': f['nombre'], 'linea_inicio': 1,
                 'pruebas': ['tests/test_foo.py::t']}
                for f in funciones if ampliar or f['nombre'] == 'nueva'
            ]
            ruta = Path(ruta)
            ruta.parent.mkdir(parents=True, exist_ok=True)
            ruta.write_text(
                json.dumps(fusionar_llamadas(cargar_llamadas(ruta), {'funciones': entradas})),
                encoding='utf-8',
            )
            return {'estado': 'actualizada', 'archivos': ['tests/test_foo.py'],
                    'segundos': 0.1, 'salida': '', 'error': None}

        with patch('scripts.verificar_funciones_diff.refrescar_evidencia', side_effect=falso):
            pasos = refrescar_evidencia_completa(self.funciones + [segunda], self.raiz, self.evidencia)

        self.assertEqual(len(pasos), 2)
        self.assertFalse(llamadas[0]['ampliar'])
        self.assertTrue(llamadas[1]['ampliar'])
        self.assertEqual(llamadas[1]['nombres'], ['otra'])
        self.assertEqual(llamadas[1]['excluir'], ('tests/test_foo.py',))

    def test_refrescar_evidencia_completa_se_detiene_si_la_primera_paso_cubre(self):
        def falso(funciones, raiz, ruta, tiempo_limite, ampliar=False, excluir=()):
            ruta = Path(ruta)
            ruta.parent.mkdir(parents=True, exist_ok=True)
            ruta.write_text(json.dumps({'funciones': [
                {'archivo': f['archivo'], 'nombre': f['nombre'], 'linea_inicio': 1, 'pruebas': ['t']}
                for f in funciones
            ]}), encoding='utf-8')
            return {'estado': 'actualizada', 'archivos': ['tests/test_foo.py'],
                    'segundos': 0.1, 'salida': '', 'error': None}

        with patch('scripts.verificar_funciones_diff.refrescar_evidencia',
                   side_effect=falso) as mock_refresco:
            pasos = refrescar_evidencia_completa(self.funciones, self.raiz, self.evidencia)

        self.assertEqual(len(pasos), 1)
        self.assertEqual(mock_refresco.call_count, 1)

    def test_main_refresca_la_evidencia_y_certifica_sin_usar_el_estatico(self):
        with patch('scripts.verificar_funciones_diff.obtener_diff_git', return_value=DIFF_NUEVA), \
             patch('scripts.verificar_funciones_diff.ejecutar_pruebas_relacionadas',
                   side_effect=self._ejecutar_falso()), \
             patch('scripts.verificar_funciones_diff.verificar_pruebas_estaticas',
                   side_effect=AssertionError('no debía usarse el respaldo estático')):
            salida = StringIO()
            with redirect_stdout(salida):
                codigo = main(['--raiz', str(self.raiz)])

        self.assertEqual(codigo, 0)
        self.assertIn('Registro actualizado', salida.getvalue())
        self.assertIn('Todas las funciones nuevas cuentan con pruebas', salida.getvalue())
        self.assertTrue(self.evidencia.exists())

    def test_main_bloquea_cuando_las_pruebas_relacionadas_fallan(self):
        with patch('scripts.verificar_funciones_diff.obtener_diff_git', return_value=DIFF_NUEVA), \
             patch('scripts.verificar_funciones_diff.ejecutar_pruebas_relacionadas',
                   side_effect=self._ejecutar_falso(codigo=1, salida='FAILED tests/test_foo.py::test_nueva')):
            salida = StringIO()
            with redirect_stdout(salida):
                codigo = main(['--raiz', str(self.raiz)])

        self.assertEqual(codigo, 1)
        self.assertIn('Las pruebas relacionadas fallaron', salida.getvalue())
        self.assertIn('FAILED tests/test_foo.py::test_nueva', salida.getvalue())

    def test_main_degrada_a_referencias_estaticas_si_pytest_no_arranca(self):
        aprobadas = {
            'aprobadas': [{'archivo': 'app/foo.py', 'nombre': 'nueva',
                           'linea_declaracion': 'def nueva():', 'pruebas': ['tests/test_foo.py']}],
            'faltantes': [],
        }
        with patch('scripts.verificar_funciones_diff.obtener_diff_git', return_value=DIFF_NUEVA), \
             patch('scripts.verificar_funciones_diff.ejecutar_pruebas_relacionadas',
                   return_value={'codigo': None, 'salida': '', 'segundos': 1.0,
                                 'error': 'tiempo agotado tras 1s'}), \
             patch('scripts.verificar_funciones_diff.verificar_pruebas_estaticas',
                   return_value=aprobadas):
            salida = StringIO()
            with redirect_stdout(salida):
                codigo = main(['--raiz', str(self.raiz)])

        self.assertEqual(codigo, 0)
        self.assertIn('No se pudo ejecutar pytest', salida.getvalue())
        self.assertIn('referencias en archivos de prueba', salida.getvalue())

    def test_main_sin_auto_juzga_con_el_registro_tal_cual(self):
        self.evidencia.parent.mkdir(parents=True)
        self.evidencia.write_text(json.dumps({'funciones': []}), encoding='utf-8')

        with patch('scripts.verificar_funciones_diff.obtener_diff_git', return_value=DIFF_NUEVA), \
             patch('scripts.verificar_funciones_diff.ejecutar_pruebas_relacionadas',
                   side_effect=AssertionError('--sin-auto no debe refrescar')):
            salida = StringIO()
            with redirect_stdout(salida):
                codigo = main(['--raiz', str(self.raiz), '--sin-auto'])

        self.assertEqual(codigo, 1)
        self.assertIn('REGLA 5.0 DE DEVBRAIN INCUMPLIDA', salida.getvalue())


class CompuertaPorLotesTestCase(unittest.TestCase):
    """Selección enfocada, lotes con fusión incremental y mensajes veraces."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.raiz = Path(self.temp_dir.name)
        (self.raiz / 'app').mkdir()
        (self.raiz / 'app' / 'foo.py').write_text('def nueva():\n    return 1\n', encoding='utf-8')
        self.tests = self.raiz / 'tests'
        self.tests.mkdir()
        self.evidencia = self.raiz / 'test-results' / 'function-calls.json'
        self.nueva = {'archivo': 'app/foo.py', 'nombre': 'nueva', 'linea_declaracion': 'def nueva():'}
        self.otra = {'archivo': 'app/foo.py', 'nombre': 'otra', 'linea_declaracion': 'def otra():'}

    def tearDown(self):
        self.temp_dir.cleanup()

    def _prueba(self, nombre, texto='def test_x():\n    assert True\n'):
        (self.tests / nombre).write_text(texto, encoding='utf-8')
        return f'tests/{nombre}'

    def _ejecutor(self, cubre_por_archivo, codigos=None):
        """Doble de pytest: registra qué lotes corrieron y escribe la evidencia de cada uno."""
        lotes = []
        codigos = list(codigos or [])

        def falso(archivos, destino, raiz, tiempo_limite):
            lotes.append({'archivos': list(archivos), 'tiempo_limite': tiempo_limite})
            codigo = codigos.pop(0) if codigos else 0
            if codigo is None:
                return {'codigo': None, 'salida': '', 'segundos': 5.0,
                        'error': f'tiempo agotado tras {tiempo_limite}s'}
            nombres = [n for archivo in archivos for n in cubre_por_archivo.get(archivo, [])]
            destino = Path(destino)
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(json.dumps({'funciones': [
                {'archivo': 'app/foo.py', 'nombre': n, 'linea_inicio': 1, 'pruebas': [f'{archivos[0]}::t']}
                for n in nombres
            ]}), encoding='utf-8')
            salida = 'FAILED tests/test_b.py::test_rota - AssertionError' if codigo == 1 else ''
            return {'codigo': codigo, 'salida': salida, 'segundos': 5.0, 'error': None}

        return falso, lotes

    def test_seleccion_prefiere_pruebas_que_nombran_la_funcion_sobre_el_prefijo(self):
        por_nombre = self._prueba('test_servicios.py', 'from app.services.foo_vistas import nueva\n')
        por_prefijo = self._prueba('test_foo_pesada.py')
        funcion = {'archivo': 'app/services/foo_vistas.py', 'nombre': 'nueva',
                   'linea_declaracion': 'def nueva():'}

        self.assertEqual(seleccionar_pruebas([funcion], self.raiz), [por_nombre])

        ampliada = seleccionar_pruebas([funcion], self.raiz, ampliar=True)
        self.assertEqual(ampliada, [por_nombre, por_prefijo])

    def test_seleccion_homonima_va_primero_y_sin_evidencia_fuerte_usa_el_prefijo(self):
        homonima = self._prueba('test_foo_vistas.py')
        por_prefijo = self._prueba('test_foo_extra.py')
        funcion = {'archivo': 'app/services/foo_vistas.py', 'nombre': 'sin_referencias',
                   'linea_declaracion': 'def sin_referencias():'}

        self.assertEqual(seleccionar_pruebas([funcion], self.raiz), [homonima])
        (self.tests / 'test_foo_vistas.py').unlink()
        self.assertEqual(seleccionar_pruebas([funcion], self.raiz), [por_prefijo])

    def test_lotes_se_detienen_al_cubrir_todas_las_funciones(self):
        archivos = [self._prueba(f'test_nueva_{i}.py', 'nueva\n') for i in range(5)]
        falso, lotes = self._ejecutor({archivos[0]: ['nueva']})

        with patch('scripts.verificar_funciones_diff.ejecutar_pruebas_relacionadas', side_effect=falso):
            resultado = refrescar_evidencia([self.nueva], self.raiz, self.evidencia, 100, tamano_lote=2)

        self.assertEqual(resultado['estado'], 'actualizada')
        self.assertEqual(len(lotes), 1, 'no debe correr más lotes cuando ya hay evidencia')
        self.assertEqual(resultado['ejecutados'], archivos[:2])
        self.assertEqual(funciones_sin_evidencia([self.nueva], self.evidencia), [])

    def test_lote_agotado_conserva_la_evidencia_de_los_lotes_previos(self):
        archivos = [self._prueba(f'test_{i}.py', 'nueva otra\n') for i in range(4)]
        falso, lotes = self._ejecutor({archivos[0]: ['nueva']}, codigos=[0, None])

        with patch('scripts.verificar_funciones_diff.ejecutar_pruebas_relacionadas', side_effect=falso):
            resultado = refrescar_evidencia([self.nueva, self.otra], self.raiz, self.evidencia, 100, tamano_lote=2)

        self.assertEqual(resultado['estado'], 'no_ejecutable')
        self.assertIn('tiempo agotado', resultado['error'])
        self.assertEqual(len(lotes), 2)
        self.assertEqual(lotes[1]['tiempo_limite'], 95.0, 'cada lote recibe solo el tiempo restante')
        self.assertEqual(
            [f['nombre'] for f in funciones_sin_evidencia([self.nueva, self.otra], self.evidencia)],
            ['otra'],
        )
        self.assertFalse((self.evidencia.parent / '.function-calls-fresco.json').exists())

    def test_presupuesto_consumido_detiene_los_lotes_sin_llamar_a_pytest(self):
        archivos = [self._prueba(f'test_{i}.py', 'otra\n') for i in range(4)]
        falso, lotes = self._ejecutor({})

        with patch('scripts.verificar_funciones_diff.ejecutar_pruebas_relacionadas', side_effect=falso):
            resultado = refrescar_evidencia([self.otra], self.raiz, self.evidencia, 5, tamano_lote=2)

        self.assertEqual(len(lotes), 1)
        self.assertEqual(resultado['ejecutados'], archivos[:2])
        self.assertEqual(resultado['estado'], 'no_ejecutable')
        self.assertEqual(resultado['error'], 'tiempo agotado tras 5.0s')

    def test_falla_de_pytest_fusiona_lo_aprobado_y_bloquea(self):
        archivo = self._prueba('test_b.py', 'nueva\n')
        falso, _ = self._ejecutor({archivo: ['nueva']}, codigos=[1])

        with patch('scripts.verificar_funciones_diff.ejecutar_pruebas_relacionadas', side_effect=falso):
            resultado = refrescar_evidencia([self.nueva], self.raiz, self.evidencia, 100)

        self.assertEqual(resultado['estado'], 'pruebas_fallidas')
        self.assertEqual(funciones_sin_evidencia([self.nueva], self.evidencia), [])

    def test_temporal_bloqueado_no_impide_fusionar_la_evidencia(self):
        archivo = self._prueba('test_b.py', 'nueva\n')
        falso, _ = self._ejecutor({archivo: ['nueva']})

        with patch('scripts.verificar_funciones_diff.ejecutar_pruebas_relacionadas', side_effect=falso), \
             patch('scripts.verificar_funciones_diff.Path.unlink', side_effect=OSError('archivo en uso')):
            resultado = refrescar_evidencia([self.nueva], self.raiz, self.evidencia, 100)

        self.assertEqual(resultado['estado'], 'actualizada')
        self.assertEqual(funciones_sin_evidencia([self.nueva], self.evidencia), [])

    def test_pytest_sin_registro_se_reporta_como_no_ejecutable(self):
        self._prueba('test_b.py', 'nueva\n')

        def sin_registro(archivos, destino, raiz, tiempo_limite):
            return {'codigo': 0, 'salida': '', 'segundos': 1.0, 'error': None}

        with patch('scripts.verificar_funciones_diff.ejecutar_pruebas_relacionadas', side_effect=sin_registro):
            resultado = refrescar_evidencia([self.nueva], self.raiz, self.evidencia, 100)

        self.assertEqual(resultado['estado'], 'no_ejecutable')
        self.assertIn('no generó el registro', resultado['error'])

    def test_lote_sin_pruebas_recolectadas_sigue_con_el_siguiente(self):
        archivos = [self._prueba(f'test_{i}.py', 'nueva\n') for i in range(2)]
        falso, lotes = self._ejecutor({archivos[1]: ['nueva']}, codigos=[5, 0])

        with patch('scripts.verificar_funciones_diff.ejecutar_pruebas_relacionadas', side_effect=falso):
            resultado = refrescar_evidencia([self.nueva], self.raiz, self.evidencia, 100, tamano_lote=1)

        self.assertEqual(len(lotes), 2)
        self.assertEqual(resultado['estado'], 'actualizada')

    def test_segunda_pasada_usa_solo_el_tiempo_restante(self):
        recibidos = []

        def falso(funciones, raiz, ruta, tiempo_limite, ampliar=False, excluir=()):
            recibidos.append(tiempo_limite)
            if not ampliar:
                Path(ruta).parent.mkdir(parents=True, exist_ok=True)
                Path(ruta).write_text(json.dumps({'funciones': []}), encoding='utf-8')
            return {'estado': 'actualizada', 'archivos': ['tests/test_a.py'],
                    'segundos': 70.0, 'salida': '', 'error': None}

        with patch('scripts.verificar_funciones_diff.refrescar_evidencia', side_effect=falso):
            pasos = refrescar_evidencia_completa([self.nueva], self.raiz, self.evidencia, 100)

        self.assertEqual(len(pasos), 2)
        self.assertEqual(recibidos, [100, 30.0])

        recibidos.clear()
        with patch('scripts.verificar_funciones_diff.refrescar_evidencia', side_effect=falso):
            sin_tiempo = refrescar_evidencia_completa([self.nueva], self.raiz, self.evidencia, 70)
        self.assertEqual(len(sin_tiempo), 1, 'sin presupuesto no se intenta la pasada ampliada')

    def test_tiempo_limite_lee_la_variable_de_entorno(self):
        self.assertEqual(tiempo_limite_por_defecto({}), TIEMPO_LIMITE_SEGUNDOS)
        self.assertEqual(tiempo_limite_por_defecto({VARIABLE_TIEMPO: ' 900 '}), 900)
        self.assertEqual(tiempo_limite_por_defecto({VARIABLE_TIEMPO: 'mucho'}), TIEMPO_LIMITE_SEGUNDOS)
        self.assertEqual(tiempo_limite_por_defecto({VARIABLE_TIEMPO: '0'}), TIEMPO_LIMITE_SEGUNDOS)

    def test_pruebas_fallidas_en_salida_extrae_nodeid_sin_repetir(self):
        salida = (
            'algo\n'
            'FAILED tests/test_a.py::T::test_x - AssertionError: 405 != 302\n'
            'SUBFAILED(ruta=\'/x\') tests/test_a.py::T::test_y - AssertionError\n'
            'ERROR tests/test_b.py::test_z\n'
            'FAILED tests/test_a.py::T::test_x - repetida\n'
        )
        self.assertEqual(pruebas_fallidas_en_salida(salida), [
            'tests/test_a.py::T::test_x', 'tests/test_a.py::T::test_y', 'tests/test_b.py::test_z',
        ])
        self.assertEqual(pruebas_fallidas_en_salida(''), [])

    def _main_con_registro_viejo(self, argumentos, ejecutor):
        self.evidencia.parent.mkdir(parents=True)
        self.evidencia.write_text(json.dumps({'funciones': []}), encoding='utf-8')
        self._prueba('test_foo.py', 'nueva\n')
        with patch('scripts.verificar_funciones_diff.obtener_diff_git', return_value=DIFF_NUEVA), \
             patch('scripts.verificar_funciones_diff.ejecutar_pruebas_relacionadas', side_effect=ejecutor):
            salida = StringIO()
            with redirect_stdout(salida):
                codigo = main(['--raiz', str(self.raiz), *argumentos])
        return codigo, salida.getvalue()

    def test_main_con_tiempo_agotado_explica_que_la_evidencia_no_esta_al_dia(self):
        falso, lotes = self._ejecutor({}, codigos=[None])

        codigo, salida = self._main_con_registro_viejo(['--tiempo-limite', '42'], falso)

        self.assertEqual(codigo, 1)
        self.assertEqual(lotes[0]['tiempo_limite'], 42)
        self.assertIn('se juzga con la evidencia parcial', salida)
        self.assertIn('La evidencia NO está actualizada (tiempo agotado tras 42.0s)', salida)
        self.assertIn('--function-calls-json=test-results/function-calls.json', salida)
        self.assertNotIn('Escribe inmediatamente', salida)

    def test_main_con_pruebas_fallidas_lista_los_nodeid(self):
        falso, _ = self._ejecutor({'tests/test_foo.py': ['nueva']}, codigos=[1])

        with patch.dict(os.environ, {VARIABLE_TIEMPO: '77'}):
            codigo, salida = self._main_con_registro_viejo([], falso)

        self.assertEqual(codigo, 1)
        self.assertIn('Pruebas fallidas:\n  - tests/test_b.py::test_rota', salida)
        self.assertIn('Las pruebas relacionadas fallaron', salida)

    def test_main_con_falla_sin_nodeid_no_imprime_lista_vacia(self):
        def falla_sin_detalle(archivos, destino, raiz, tiempo_limite):
            return {'codigo': 1, 'salida': 'error de importación', 'segundos': 1.0, 'error': None}

        codigo, salida = self._main_con_registro_viejo([], falla_sin_detalle)

        self.assertEqual(codigo, 1)
        self.assertIn('error de importación', salida)
        self.assertNotIn('Pruebas fallidas:', salida)


if __name__ == '__main__':
    unittest.main()


class EvidenciaDelGateTestCase(unittest.TestCase):
    """La corrida de FastVerify se reutiliza para no repetir pytest en el mismo commit."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.raiz = Path(self.temp_dir.name)
        (self.raiz / 'app').mkdir()
        self.fuente = self.raiz / 'app' / 'foo.py'
        self.fuente.write_text('def nueva():\n    return 1\n', encoding='utf-8')
        self.gate = self.raiz / RUTA_EVIDENCIA_GATE
        self.evidencia = self.raiz / 'test-results' / 'function-calls.json'

    def tearDown(self):
        self.temp_dir.cleanup()

    def _escribir_gate(self, pruebas=('tests/test_foo.py::test_nueva',)):
        self.gate.parent.mkdir(parents=True, exist_ok=True)
        self.gate.write_text(json.dumps({'pruebas_aprobadas': 1, 'funciones': [{
            'archivo': 'app/foo.py', 'nombre': 'nueva', 'linea_inicio': 1, 'pruebas': list(pruebas),
        }]}), encoding='utf-8')

    def test_sin_archivo_del_gate_no_aporta_nada(self):
        self.assertEqual(funciones_probadas_por_gate(self.raiz), set())
        self.assertFalse(incorporar_evidencia_gate(self.raiz, self.evidencia))
        self.assertFalse(self.evidencia.exists())

    def test_reconoce_funciones_probadas_por_el_gate(self):
        self._escribir_gate()
        self.assertEqual(funciones_probadas_por_gate(self.raiz), {('app/foo.py', 'nueva')})

    def test_ignora_entradas_sin_pruebas_o_sin_fuente(self):
        self._escribir_gate(pruebas=())
        self.assertEqual(funciones_probadas_por_gate(self.raiz), set())
        self.fuente.unlink()
        self._escribir_gate()
        self.assertEqual(funciones_probadas_por_gate(self.raiz), set())

    def test_fuente_editado_despues_del_gate_invalida_la_evidencia(self):
        self._escribir_gate()
        posterior = self.gate.stat().st_mtime + 60
        os.utime(self.fuente, (posterior, posterior))
        self.assertEqual(funciones_probadas_por_gate(self.raiz), set())

    def test_incorporar_fusiona_y_consume_el_archivo_del_gate(self):
        self._escribir_gate()
        self.assertTrue(incorporar_evidencia_gate(self.raiz, self.evidencia))
        self.assertFalse(self.gate.exists())
        registro = cargar_llamadas(self.evidencia)
        self.assertEqual(registro['funciones'][0]['pruebas'], ['tests/test_foo.py::test_nueva'])

    def test_main_no_repite_pytest_si_el_gate_ya_probo_la_funcion(self):
        self._escribir_gate()
        with patch('scripts.verificar_funciones_diff.obtener_diff_git', return_value=DIFF_NUEVA), \
             patch('scripts.verificar_funciones_diff.ejecutar_pruebas_relacionadas',
                   side_effect=AssertionError('no debía volver a ejecutar pytest')):
            salida = StringIO()
            with redirect_stdout(salida):
                codigo = main(['--raiz', str(self.raiz)])

        self.assertEqual(codigo, 0)
        self.assertIn('ya probadas por el gate', salida.getvalue())
        self.assertFalse(self.gate.exists())


class MetodosDeClaseTestCase(unittest.TestCase):
    """Los métodos nuevos se buscan por su clase: __init__ no aparece por nombre en las pruebas."""

    DIFF_CLASE_NUEVA = (
        "diff --git a/app/cache.py b/app/cache.py\n"
        "+++ b/app/cache.py\n"
        "@@ -1,0 +2,8 @@ import os\n"
        "+class CacheMemoria(Base):\n"
        "+    def __init__(self):\n"
        "+        self.datos = {}\n"
        "+\n"
        "+def suelta():\n"
        "+    return 1\n"
    )
    DIFF_METODO_EN_CLASE_EXISTENTE = (
        "diff --git a/app/cache.py b/app/cache.py\n"
        "+++ b/app/cache.py\n"
        "@@ -20,0 +21,2 @@ class CacheMemoria(Base):\n"
        "+    def guardar(self):\n"
        "+        return None\n"
    )

    def test_registra_la_clase_de_un_metodo_nuevo(self):
        funciones = extraer_funciones_nuevas_diff(self.DIFF_CLASE_NUEVA)
        self.assertEqual([(f['nombre'], f.get('clase')) for f in funciones],
                         [('__init__', 'CacheMemoria'), ('suelta', None)])

    def test_toma_la_clase_de_la_cabecera_del_bloque(self):
        funciones = extraer_funciones_nuevas_diff(self.DIFF_METODO_EN_CLASE_EXISTENTE)
        self.assertEqual(funciones[0]['clase'], 'CacheMemoria')

    def test_selecciona_pruebas_que_nombran_la_clase_del_metodo(self):
        with tempfile.TemporaryDirectory() as temporal:
            raiz = Path(temporal)
            (raiz / 'tests').mkdir()
            (raiz / 'tests' / 'test_memoria.py').write_text(
                'from app.cache import CacheMemoria\n\ndef test_x():\n    CacheMemoria()\n', encoding='utf-8')
            (raiz / 'tests' / 'test_ajeno.py').write_text(
                'class X:\n    def __init__(self):\n        pass\n', encoding='utf-8')
            funciones = extraer_funciones_nuevas_diff(self.DIFF_CLASE_NUEVA)[:1]
            self.assertEqual(seleccionar_pruebas(funciones, raiz), ['tests/test_memoria.py'])

