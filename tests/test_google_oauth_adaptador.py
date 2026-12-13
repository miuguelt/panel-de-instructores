"""Tier 3: Google OAuth adapter with a typed fake HTTP session (no network)."""

import base64
import hashlib
import unittest
from urllib.parse import parse_qs, urlparse

import requests

from app.services.google_oauth import (
    AdaptadorGoogleOAuth,
    ErrorAutenticacion,
    ProveedorOAuthGoogle,
    generar_pkce,
)


class RespuestaFalsa:
    def __init__(self, estado: int, cuerpo: dict):
        self.status_code = estado
        self._cuerpo = cuerpo

    def json(self) -> dict:
        return self._cuerpo


class SesionHttpFalsa(requests.Session):
    """Records requests and replays canned token/userinfo responses."""

    def __init__(self, token=None, perfil=None, error: Exception | None = None):
        super().__init__()
        self.token = token or RespuestaFalsa(200, {'access_token': 'tok'})
        self.perfil = perfil or RespuestaFalsa(200, {'sub': '1', 'email': 'A@Gmail.com', 'email_verified': True,
                                                     'name': 'Ana'})
        self.error = error
        self.llamadas = []

    def post(self, url, **kwargs):
        self.llamadas.append(('POST', url, kwargs))
        if self.error:
            raise self.error
        return self.token

    def get(self, url, **kwargs):
        self.llamadas.append(('GET', url, kwargs))
        return self.perfil


def _adaptador(**kwargs):
    return AdaptadorGoogleOAuth(client_id='cid', client_secret='sec', sesion_http=SesionHttpFalsa(**kwargs))


class PkceTest(unittest.TestCase):
    def test_desafio_es_s256_del_verificador(self):
        verificador, desafio = generar_pkce()
        esperado = base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest()).rstrip(b'=').decode()
        self.assertEqual(desafio, esperado)
        self.assertGreaterEqual(len(verificador), 43)


class UrlAutorizacionTest(unittest.TestCase):
    def test_parametros_minimos(self):
        adaptador = _adaptador()
        self.assertIsInstance(adaptador, ProveedorOAuthGoogle)
        url = adaptador.construir_url_autorizacion(state='st', code_challenge='ch', redirect_uri='http://x/cb')
        q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
        self.assertEqual(q['scope'], 'openid email')
        self.assertEqual(q['code_challenge_method'], 'S256')
        self.assertEqual((q['state'], q['code_challenge'], q['redirect_uri']), ('st', 'ch', 'http://x/cb'))
        self.assertEqual(q['prompt'], 'select_account')

    def test_sin_client_id(self):
        with self.assertRaises(ErrorAutenticacion):
            AdaptadorGoogleOAuth(client_id='', client_secret='').construir_url_autorizacion(
                state='s', code_challenge='c', redirect_uri='r')


class IntercambioTest(unittest.TestCase):
    def _intercambiar(self, adaptador):
        return adaptador.intercambiar_codigo(code='c', code_verifier='v', redirect_uri='r')

    def test_identidad_verificada(self):
        adaptador = _adaptador()
        identidad = self._intercambiar(adaptador)
        self.assertEqual((identidad.sub, identidad.correo, identidad.nombre), ('1', 'a@gmail.com', 'Ana'))
        metodo, _url, kwargs = adaptador.sesion_http.llamadas[0]
        self.assertEqual((metodo, kwargs['data']['code_verifier']), ('POST', 'v'))
        self.assertEqual(adaptador.sesion_http.llamadas[1][2]['headers']['Authorization'], 'Bearer tok')

    def test_nombre_por_defecto_desde_correo(self):
        perfil = RespuestaFalsa(200, {'sub': '1', 'email': 'luz@x.co', 'email_verified': True})
        self.assertEqual(self._intercambiar(_adaptador(perfil=perfil)).nombre, 'luz')

    def test_rechazos(self):
        casos = [
            {'token': RespuestaFalsa(400, {})},
            {'token': RespuestaFalsa(200, {})},
            {'perfil': RespuestaFalsa(500, {})},
            {'perfil': RespuestaFalsa(200, {'sub': '', 'email': 'a@x.co', 'email_verified': True})},
            {'perfil': RespuestaFalsa(200, {'sub': '1', 'email': 'a@x.co', 'email_verified': 'true'})},
            {'error': requests.ConnectionError('sin red')},
        ]
        for caso in casos:
            with self.subTest(caso=caso), self.assertRaises(ErrorAutenticacion):
                self._intercambiar(_adaptador(**caso))

    def test_sin_credenciales(self):
        with self.assertRaises(ErrorAutenticacion):
            self._intercambiar(AdaptadorGoogleOAuth(client_id='cid', client_secret=''))
