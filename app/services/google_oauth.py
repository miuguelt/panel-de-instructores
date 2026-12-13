"""Google OAuth 2.0 / OIDC client with PKCE (S256).

Port of the DevBrain reference adapter (Supervision de contratos, ADR-010) to this
Flask app. Sessions are issued by Flask-Login, so only the OAuth client lives here.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable
from urllib.parse import urlencode

import requests


class ErrorAutenticacion(RuntimeError):
    """The OAuth flow or the identity verification failed."""


@dataclass(frozen=True)
class IdentidadGoogle:
    sub: str
    correo: str
    nombre: str
    correo_verificado: bool


@runtime_checkable
class ProveedorOAuthGoogle(Protocol):
    def construir_url_autorizacion(self, *, state: str, code_challenge: str, redirect_uri: str) -> str: ...

    def intercambiar_codigo(self, *, code: str, code_verifier: str, redirect_uri: str) -> IdentidadGoogle: ...


def generar_pkce() -> tuple[str, str]:
    """Return (code_verifier, code_challenge S256) as defined in RFC 7636."""
    verificador = secrets.token_urlsafe(48)
    resumen = hashlib.sha256(verificador.encode('ascii')).digest()
    desafio = base64.urlsafe_b64encode(resumen).rstrip(b'=').decode('ascii')
    return verificador, desafio


@dataclass
class AdaptadorGoogleOAuth:
    client_id: str
    client_secret: str
    tiempo_espera: float = 10.0
    sesion_http: requests.Session = field(default_factory=requests.Session)

    URL_AUTORIZACION = 'https://accounts.google.com/o/oauth2/v2/auth'
    URL_TOKEN = 'https://oauth2.googleapis.com/token'
    URL_USERINFO = 'https://openidconnect.googleapis.com/v1/userinfo'

    def construir_url_autorizacion(self, *, state: str, code_challenge: str, redirect_uri: str) -> str:
        if not self.client_id:
            raise ErrorAutenticacion('Falta configurar GOOGLE_CLIENT_ID.')
        parametros = {
            'client_id': self.client_id,
            'redirect_uri': redirect_uri,
            'response_type': 'code',
            'scope': 'openid email',
            'state': state,
            'code_challenge': code_challenge,
            'code_challenge_method': 'S256',
            'prompt': 'select_account',
        }
        return f'{self.URL_AUTORIZACION}?{urlencode(parametros)}'

    def intercambiar_codigo(self, *, code: str, code_verifier: str, redirect_uri: str) -> IdentidadGoogle:
        if not self.client_id or not self.client_secret:
            raise ErrorAutenticacion('Faltan las credenciales de Google OAuth en la configuración.')
        try:
            resp_token = self.sesion_http.post(self.URL_TOKEN, timeout=self.tiempo_espera, data={
                'code': code,
                'client_id': self.client_id,
                'client_secret': self.client_secret,
                'redirect_uri': redirect_uri,
                'grant_type': 'authorization_code',
                'code_verifier': code_verifier,
            })
            if resp_token.status_code != 200:
                raise ErrorAutenticacion(f'Google rechazó el intercambio del código ({resp_token.status_code}).')
            access_token = str(resp_token.json().get('access_token') or '')
            if not access_token:
                raise ErrorAutenticacion('Google no devolvió un token de acceso válido.')
            resp_info = self.sesion_http.get(self.URL_USERINFO, timeout=self.tiempo_espera,
                                             headers={'Authorization': f'Bearer {access_token}'})
            if resp_info.status_code != 200:
                raise ErrorAutenticacion(f'No se pudo consultar el perfil en Google ({resp_info.status_code}).')
            perfil = resp_info.json()
        except requests.RequestException as error:
            raise ErrorAutenticacion('No fue posible comunicarse con Google OAuth.') from error

        sub = str(perfil.get('sub') or '').strip()
        correo = str(perfil.get('email') or '').strip().lower()
        nombre = str(perfil.get('name') or '').strip() or correo.split('@')[0]
        verificado = perfil.get('email_verified') is True
        if not sub or not correo:
            raise ErrorAutenticacion('El perfil de Google no contiene identificador ni correo.')
        if not verificado:
            raise ErrorAutenticacion('La cuenta de Google debe tener el correo verificado.')
        return IdentidadGoogle(sub=sub, correo=correo, nombre=nombre, correo_verificado=True)
