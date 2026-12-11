"""Las descargas avisan al navegador para liberar el indicador de carga."""

import io
import unittest

from flask import Response, send_file

from app import create_app, db
from app.startup_infra import COOKIE_DESCARGA


class AvisoDescargasTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app({
            'TESTING': True, 'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
            'SQLALCHEMY_ENGINE_OPTIONS': {}, 'WTF_CSRF_ENABLED': False,
            'RATELIMIT_ENABLED': False,
        })

        @self.app.get('/prueba/adjunto')
        def adjunto():
            return send_file(io.BytesIO(b'hola'), as_attachment=True,
                             download_name='reporte.xlsx')

        @self.app.get('/prueba/en-linea')
        def en_linea():
            return send_file(io.BytesIO(b'%PDF'), mimetype='application/pdf',
                             download_name='vista.pdf')

        @self.app.get('/prueba/adjunto-fallido')
        def adjunto_fallido():
            return Response('error', status=500,
                            headers={'Content-Disposition': 'attachment; filename=x.txt'})

        self.cliente = self.app.test_client()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()

    def _cookie(self, respuesta):
        return [c for c in respuesta.headers.getlist('Set-Cookie')
                if c.startswith(f'{COOKIE_DESCARGA}=')]

    def test_un_adjunto_fija_una_cookie_legible_y_breve(self):
        primera = self._cookie(self.cliente.get('/prueba/adjunto'))
        self.assertEqual(len(primera), 1)
        cabecera = primera[0]
        self.assertNotIn('HttpOnly', cabecera)
        self.assertIn('Max-Age=60', cabecera)
        self.assertIn('Path=/', cabecera)
        self.assertIn('SameSite=Lax', cabecera)

        segunda = self._cookie(self.cliente.get('/prueba/adjunto'))
        self.assertNotEqual(primera[0].split(';')[0], segunda[0].split(';')[0],
                            'cada descarga debe cambiar el valor de la cookie')

    def test_respuestas_en_linea_o_fallidas_no_fijan_la_cookie(self):
        self.assertEqual(self._cookie(self.cliente.get('/prueba/en-linea')), [])
        self.assertEqual(self._cookie(self.cliente.get('/prueba/adjunto-fallido')), [])
        self.assertEqual(self._cookie(self.cliente.get('/auth/login')), [])

    def test_la_cookie_respeta_la_configuracion_segura(self):
        self.app.config['SESSION_COOKIE_SECURE'] = True
        cabecera = self._cookie(self.cliente.get('/prueba/adjunto'))[0]
        self.assertIn('Secure', cabecera)


if __name__ == '__main__':
    unittest.main()
