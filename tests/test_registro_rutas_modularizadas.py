"""Pruebas del registro de rutas extraídas de los blueprints de aprendiz y autenticación.

Estas funciones se ejecutan al importar la aplicación; aquí se invocan sobre
blueprints nuevos para comprobar exactamente qué URL, métodos y cabeceras aportan.
"""

import unittest

from flask import Blueprint, Flask, Response

from app.routes.aprendiz_acciones import registrar_rutas_acciones
from app.routes.aprendiz_asistencia import registrar_ruta_asistencia_aprendiz
from app.routes.aprendiz_descargas import registrar_rutas_descargas
from app.routes.aprendiz_justificaciones import registrar_rutas_justificaciones
from app.routes.auth_recuperacion import registrar_rutas_recuperacion
from app.routes.seguimiento_planes_rutas import registrar_rutas_planes


def _reglas(registrar, nombre, prefijo):
    blueprint = Blueprint(nombre, __name__)
    registrar(blueprint)
    app = Flask(__name__)
    app.register_blueprint(blueprint, url_prefix=prefijo)
    reglas = {
        regla.endpoint.split('.', 1)[1]: (regla.rule, set(regla.methods) - {'HEAD', 'OPTIONS'})
        for regla in app.url_map.iter_rules() if regla.endpoint.startswith(nombre + '.')
    }
    return app, reglas


class RegistroRutasModularizadasTestCase(unittest.TestCase):
    def test_registrar_rutas_acciones_del_aprendiz(self):
        _, reglas = _reglas(registrar_rutas_acciones, 'aprendiz', '/aprendiz')
        self.assertEqual(reglas, {
            'adjuntar_soporte_inasistencia': ('/aprendiz/<int:ficha_id>/justificar/<int:registro_id>', {'POST'}),
            'pedir_turno': ('/aprendiz/<int:ficha_id>/pedir-turno', {'POST'}),
            'cancelar_turno': ('/aprendiz/<int:ficha_id>/cancelar-turno', {'POST'}),
            'guardar_portafolio': ('/aprendiz/<int:ficha_id>/guardar-portafolio', {'POST'}),
            'presentar_descargos': ('/aprendiz/<int:ficha_id>/llamados/<int:llamado_id>/descargos', {'POST'}),
            'registrar_acuse_plan_aprendiz': ('/aprendiz/<int:ficha_id>/planes/<int:plan_id>/acuse', {'POST'}),
            'actualizar_contacto': ('/aprendiz/<int:ficha_id>/perfil/contacto', {'POST'}),
        })

    def test_registrar_ruta_asistencia_aprendiz(self):
        _, reglas = _reglas(registrar_ruta_asistencia_aprendiz, 'aprendiz', '/aprendiz')
        self.assertEqual(reglas, {
            'asistencia_admin': ('/aprendiz/<int:ficha_id>/asistencia/gestionar', {'GET', 'POST'}),
        })

    def test_registrar_rutas_descargas_solo_lectura(self):
        _, reglas = _reglas(registrar_rutas_descargas, 'aprendiz', '/aprendiz')
        self.assertEqual(reglas, {
            'descargar_archivo': ('/aprendiz/descargar/<path:filename>', {'GET'}),
            'descargar_evidencia': ('/aprendiz/descargar-evidencia/<int:entrega_id>', {'GET'}),
            'descargar_evidencia_plan': ('/aprendiz/descargar-evidencia-plan/<int:plan_id>', {'GET'}),
            'descargar_soporte': ('/aprendiz/descargar-soporte/<int:registro_id>', {'GET'}),
        })

    def test_registrar_rutas_recuperacion_y_cabeceras_protegidas(self):
        app, reglas = _reglas(registrar_rutas_recuperacion, 'auth', '/auth')
        self.assertEqual(reglas, {
            'solicitar_recuperacion': ('/auth/recuperar-contrasena', {'GET', 'POST'}),
            'restablecer_contrasena': ('/auth/restablecer-contrasena', {'GET', 'POST'}),
        })
        (proteger,) = app.after_request_funcs['auth']

        with app.test_request_context('/auth/restablecer-contrasena'):
            protegida = proteger(Response('ok'))
        self.assertEqual(protegida.headers['Cache-Control'], 'no-store, max-age=0')
        self.assertEqual(protegida.headers['Referrer-Policy'], 'same-origin')
        self.assertEqual(protegida.headers['X-Frame-Options'], 'DENY')
        self.assertIn("frame-ancestors 'none'", protegida.headers['Content-Security-Policy'])

        app.add_url_rule('/auth/otra', 'auth.otra', lambda: 'ok')
        with app.test_request_context('/auth/otra'):
            libre = proteger(Response('ok'))
        self.assertNotIn('Content-Security-Policy', libre.headers)
        self.assertNotIn('Pragma', libre.headers)

    def test_registrar_rutas_justificaciones_y_planes(self):
        _, reglas_just = _reglas(registrar_rutas_justificaciones, 'aprendiz', '/aprendiz')
        self.assertIn('reglamento_aprendiz', reglas_just)
        self.assertIn('avisar_inasistencia_programada', reglas_just)
        _, reglas_planes = _reglas(lambda bp: registrar_rutas_planes(bp, lambda _fid: None), 'seguimiento', '/instructor')
        self.assertIn('gestionar_planes', reglas_planes)
        self.assertIn('diagnostico_plan_aprendiz', reglas_planes)


if __name__ == '__main__':
    unittest.main()
