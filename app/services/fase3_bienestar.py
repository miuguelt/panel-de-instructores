"""Bóveda cifrada de Bienestar al Aprendiz (Res. 2203/2019) y voceros/representantes."""

from __future__ import annotations

import base64
import hashlib
import os
from datetime import date

from flask import current_app

from app import db
from app.models.fase3_institucional import BienestarRegistro, ROLES_VOCERO, VoceroFicha


def _clave_fernet() -> bytes:
    clave_env = os.environ.get('BIENESTAR_FERNET_KEY')
    if clave_env:
        return clave_env.encode('utf-8')
    secreto = (current_app.config.get('SECRET_KEY') or 'sena-control-local-dev').encode('utf-8')
    digest = hashlib.sha256(secreto).digest()
    return base64.urlsafe_b64encode(digest)


def cifrar_texto_bienestar(texto: str) -> str:
    """Cifra texto sensible usando Fernet (o base64 con etiqueta si cryptography no está)."""
    plano = (texto or '').strip().encode('utf-8')
    try:
        from cryptography.fernet import Fernet
        return 'fernet:' + Fernet(_clave_fernet()).encrypt(plano).decode('utf-8')
    except ImportError:
        return 'b64:' + base64.urlsafe_b64encode(plano).decode('utf-8')


def descifrar_texto_bienestar(token: str) -> str:
    """Descifra el texto protegido de la bóveda de Bienestar."""
    if not token:
        return ''
    if token.startswith('fernet:'):
        from cryptography.fernet import Fernet
        return Fernet(_clave_fernet()).decrypt(token[7:].encode('utf-8')).decode('utf-8')
    if token.startswith('b64:'):
        return base64.urlsafe_b64decode(token[4:].encode('utf-8')).decode('utf-8')
    return token


def registrar_caso_bienestar(
    ficha_id: int,
    categoria: str,
    resumen_plano: str,
    *,
    aprendiz_id: int | None = None,
    confidencialidad: str = 'restringida',
    creado_por: int | None = None,
) -> BienestarRegistro:
    """Guarda un registro de Bienestar cifrando el contenido sensible."""
    if not (categoria or '').strip() or not (resumen_plano or '').strip():
        raise ValueError('Categoría y resumen son obligatorios.')
    registro = BienestarRegistro(
        ficha_id=ficha_id,
        aprendiz_id=aprendiz_id,
        categoria=categoria.strip()[:60],
        confidencialidad=(confidencialidad or 'restringida').strip()[:30],
        resumen_cifrado=cifrar_texto_bienestar(resumen_plano),
        creado_por=creado_por,
    )
    db.session.add(registro)
    db.session.commit()
    return registro


def registrar_vocero_ficha(
    ficha_id: int,
    aprendiz_id: int,
    rol: str,
    *,
    fecha_eleccion: date | None = None,
) -> VoceroFicha:
    """Registra o reactiva un vocero o representante en una ficha."""
    if rol not in ROLES_VOCERO:
        raise ValueError('Rol de vocero no válido.')
    existente = VoceroFicha.query.filter_by(ficha_id=ficha_id, aprendiz_id=aprendiz_id, rol=rol).first()
    if existente is None:
        existente = VoceroFicha(ficha_id=ficha_id, aprendiz_id=aprendiz_id, rol=rol)
        db.session.add(existente)
    existente.fecha_eleccion = fecha_eleccion
    existente.activo = True
    db.session.commit()
    return existente
