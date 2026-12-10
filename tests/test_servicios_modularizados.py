"""Pruebas de servicios extraídos en la modularización: archivos, correo directo y filtros."""

import hashlib
import hmac
import os
import ssl
import tempfile
import unittest
from unittest.mock import patch

from app import create_app
from app.services.archivos import ArchivoService
from app.services.archivos_almacenamiento import guardar_bytes
from app.services.archivos_envio import ruta_absoluta
from app.services.archivos_validacion import ErrorArchivoVacio
from app.services.auth_recuperacion import clave_limite_por_correo
from app.services.correos import enviar_smtp_directo


class ServidorSmtpFalso:
    """Doble de prueba de smtplib: registra la conversación sin abrir sockets."""

    instancias = []

    def __init__(self, host, puerto, timeout=None, context=None):
        self.host, self.puerto, self.timeout, self.context = host, puerto, timeout, context
        self.starttls_llamado = False
        self.credenciales = None
        self.mensajes = []
        ServidorSmtpFalso.instancias.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def starttls(self, context=None):
        self.starttls_llamado = isinstance(context, ssl.SSLContext)

    def login(self, usuario, clave):
        self.credenciales = (usuario, clave)

    def send_message(self, mensaje):
        self.mensajes.append(mensaje)


class ServiciosModularizadosTestCase(unittest.TestCase):
    def setUp(self):
        self.uploads = tempfile.TemporaryDirectory()
        self.app = create_app({
            'TESTING': True,
            'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
            'SQLALCHEMY_ENGINE_OPTIONS': {},
            'UPLOAD_FOLDER': self.uploads.name,
            'WTF_CSRF_ENABLED': False,
            'RATELIMIT_ENABLED': False,
            'SECRET_KEY': 'clave-de-prueba-para-hmac',
        })
        ServidorSmtpFalso.instancias = []

    def tearDown(self):
        self.uploads.cleanup()

    def test_guardar_bytes_escribe_atomico_y_devuelve_url_relativa(self):
        with self.app.app_context():
            resultado = guardar_bytes(b'%PDF-1.4 acta', 'Acta final ñ.pdf', 'actas', subcarpeta='7',
                                      prefijo_extra='ficha')
        self.assertEqual(resultado.nombre_original, 'Acta_final_n.pdf')
        self.assertTrue(resultado.nombre_archivo.startswith('ficha_'))
        self.assertTrue(resultado.nombre_archivo.endswith('_Acta_final_n.pdf'))
        self.assertEqual(resultado.url, f'actas/7/{resultado.nombre_archivo}')
        self.assertEqual(resultado.tamano, len(b'%PDF-1.4 acta'))
        with open(resultado.ruta, 'rb') as handle:
            self.assertEqual(handle.read(), b'%PDF-1.4 acta')
        self.assertEqual(os.listdir(os.path.dirname(resultado.ruta)), [resultado.nombre_archivo])

    def test_guardar_bytes_rechaza_contenido_vacio_y_nombre_inseguro(self):
        with self.app.app_context():
            with self.assertRaises(ErrorArchivoVacio):
                guardar_bytes(b'', 'vacio.pdf', 'actas')
            resultado = ArchivoService.guardar_bytes(b'x', '../..', 'actas')
        self.assertTrue(resultado.nombre_archivo.endswith('_documento.bin'))
        self.assertTrue(os.path.realpath(resultado.ruta).startswith(os.path.realpath(self.uploads.name)))

    def test_ruta_absoluta_resuelve_dentro_de_upload_folder(self):
        with self.app.app_context():
            self.assertEqual(ruta_absoluta('actas/7/a.pdf'), os.path.join(self.uploads.name, 'actas/7/a.pdf'))
            self.assertEqual(ArchivoService.ruta_absoluta('x.pdf'), os.path.join(self.uploads.name, 'x.pdf'))

    def test_clave_limite_por_correo_normaliza_y_no_expone_el_correo(self):
        esperado = hmac.new(b'clave-de-prueba-para-hmac', b'ana@sena.edu.co', hashlib.sha256).hexdigest()
        with self.app.test_request_context('/', method='POST', data={'correo': '  Ana@SENA.edu.co '}):
            clave = clave_limite_por_correo()
        self.assertEqual(clave, f'recuperacion:{esperado}')
        self.assertNotIn('ana', clave)
        with self.app.test_request_context('/', method='POST', data={}):
            vacia = clave_limite_por_correo()
        self.assertEqual(vacia, 'recuperacion:' + hmac.new(b'clave-de-prueba-para-hmac', b'', hashlib.sha256).hexdigest())

    def test_enviar_smtp_directo_starttls_con_credenciales(self):
        self.app.config.update(SMTP_HOST='smtp.prueba.local', SMTP_PORT=587, SMTP_USER='bot@sena.edu.co',
                               SMTP_PASSWORD='clave-falsa', SMTP_FROM='')
        with self.app.app_context(), patch('app.services.correos.smtplib.SMTP', ServidorSmtpFalso):
            self.assertTrue(enviar_smtp_directo('ana@sena.edu.co', 'Asunto', 'Cuerpo'))
        servidor = ServidorSmtpFalso.instancias[0]
        self.assertEqual((servidor.host, servidor.puerto, servidor.timeout), ('smtp.prueba.local', 587, 8))
        self.assertTrue(servidor.starttls_llamado)
        self.assertEqual(servidor.credenciales, ('bot@sena.edu.co', 'clave-falsa'))
        mensaje = servidor.mensajes[0]
        self.assertEqual((mensaje['To'], mensaje['From'], mensaje['Subject']),
                         ('ana@sena.edu.co', 'bot@sena.edu.co', 'Asunto'))
        self.assertEqual(mensaje.get_content().strip(), 'Cuerpo')

    def test_enviar_smtp_directo_ssl_sin_credenciales(self):
        self.app.config.update(SMTP_HOST='smtp.prueba.local', SMTP_PORT=465, SMTP_USER='', SMTP_PASSWORD='',
                               SMTP_FROM='')
        with self.app.app_context(), patch('app.services.correos.smtplib.SMTP_SSL', ServidorSmtpFalso):
            self.assertTrue(enviar_smtp_directo('ana@sena.edu.co', 'Asunto', 'Cuerpo'))
        servidor = ServidorSmtpFalso.instancias[0]
        self.assertIsInstance(servidor.context, ssl.SSLContext)
        self.assertFalse(servidor.starttls_llamado)
        self.assertIsNone(servidor.credenciales)
        self.assertEqual(servidor.mensajes[0]['From'], 'no-reply@sena.edu.co')

    def test_enviar_smtp_directo_rechaza_configuracion_incompleta(self):
        with self.app.app_context():
            self.app.config.update(SMTP_HOST='  ')
            with self.assertRaisesRegex(RuntimeError, 'SMTP_HOST'):
                enviar_smtp_directo('a@b.co', 's', 'c')
            self.app.config.update(SMTP_HOST='smtp.prueba.local', SMTP_USER='bot', SMTP_PASSWORD='')
            with self.assertRaisesRegex(RuntimeError, 'incompletas'):
                enviar_smtp_directo('a@b.co', 's', 'c')

    def test_filtro_detalle_archivo_legible_en_plantillas(self):
        filtro = self.app.jinja_env.filters['detalle_archivo_legible']
        self.assertEqual(filtro.__name__, 'filtro_detalle_archivo_legible')
        self.assertEqual(filtro(None), '')
        self.assertEqual(filtro('  Archivo procesado  '), 'Archivo procesado')
        self.assertEqual(filtro('{"otro": 1}'), '{"otro": 1}')
        legible = filtro('{"nuevos": 2, "actualizados": 1}')
        self.assertTrue(legible)
        self.assertFalse(legible.startswith('{'))
        with self.app.app_context():
            renderizado = self.app.jinja_env.from_string('{{ d | detalle_archivo_legible }}').render(d='  listo ')
        self.assertEqual(renderizado, 'listo')


if __name__ == '__main__':
    unittest.main()
