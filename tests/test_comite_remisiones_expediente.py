"""Tier 2: ``abrir_expediente_comite`` con base de datos real, sin pasar por las rutas que la invocan.

Las rutas de seguimiento (escalar alerta, remitir plan) ya se prueban de punta a
punta en ``test_remisiones_comite_flujos``; aquí se cubren las tres ramas de la
función compartida: borrador nuevo, remisión en curso reutilizada y regla de
debido proceso que impide abrir el expediente.
"""

from __future__ import annotations

from datetime import date

from flask import get_flashed_messages
from flask_login import login_user

from app import db
from app.models.aprendiz import Aprendiz
from app.models.comite import RemisionComite
from app.models.ficha import Ficha
from app.models.instructor import Instructor
from app.routes.comite_remisiones_expediente import abrir_expediente_comite
from tests import test_remisiones_comite as base

entorno = base.entorno  # fixture compartida con las pruebas del flujo básico


def _abrir(app, ficha_id, aprendiz_id, prefijo='Prueba'):
    """Ejecuta la función como lo haría una ruta autenticada y devuelve (respuesta, mensajes)."""
    with app.test_request_context('/'):
        login_user(Instructor.query.filter_by(correo='miguel@sena.edu.co').one())
        respuesta = abrir_expediente_comite(db.session.get(Ficha, ficha_id), db.session.get(Aprendiz, aprendiz_id),
                                            prefijo)
        return respuesta, get_flashed_messages(with_categories=True)


def test_abrir_expediente_crea_borrador_y_luego_lo_reutiliza(entorno):
    app, ficha_id, laura = entorno['app'], entorno['ficha_id'], entorno['aprendices'][0]
    with app.app_context():
        respuesta, mensajes = _abrir(app, ficha_id, laura, 'El caso quedó escalado')
        remision = RemisionComite.query.filter_by(aprendiz_id=laura).one()
        assert respuesta.status_code == 302
        assert respuesta.location.endswith(f'/instructor/comite/remisiones/{remision.id}')
        assert mensajes == [('success', 'El caso quedó escalado. Se abrió el borrador del informe con las '
                                        'causales detectadas: revíselo y radíquelo.')]
        assert 'desercion_consecutivas' in {c.clave for c in remision.causales}

        otra, avisos = _abrir(app, ficha_id, laura, 'Plan remitido')
        assert otra.location.endswith(f'/instructor/comite/remisiones/{remision.id}')
        assert avisos == [('info', 'Plan remitido. El aprendiz ya tenía una remisión en curso; se abre su '
                                   'expediente.')]
        assert RemisionComite.query.count() == 1


def test_abrir_expediente_respeta_el_debido_proceso(entorno):
    app, ficha_id = entorno['app'], entorno['ficha_id']
    with app.app_context():
        ajena = Ficha(codigo='2999999', codigo_ficha='2999999', codigo_programa='228118',
                      nombre_programa='OTRO PROGRAMA', instructor_id=Instructor.query.first().id,
                      fecha_inicio=date(2025, 2, 1), fecha_fin=date(2027, 2, 1))
        db.session.add(ajena)
        db.session.flush()
        externo = Aprendiz(ficha_id=ajena.id, documento='1007777777', tipo_documento='CC', nombre='Pedro',
                           apellidos='Ajeno', estado='EN_FORMACION')
        db.session.add(externo)
        db.session.commit()

        respuesta, mensajes = _abrir(app, ficha_id, externo.id)
        assert respuesta.status_code == 302
        assert respuesta.location.endswith(f'/instructor/fichas/{ficha_id}/casos-seguimiento')
        assert mensajes == [('error', 'El aprendiz no pertenece a esta ficha.')]
        assert RemisionComite.query.count() == 0
