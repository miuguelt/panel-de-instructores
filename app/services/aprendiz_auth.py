"""Autenticación personal del aprendiz (documento + PIN) y consentimiento Ley 1581."""

from __future__ import annotations

from app import db
from app.helpers import utc_now
from app.models.aprendiz import Aprendiz
from app.models.ficha import Ficha

MIN_LONGITUD_PIN = 4
MAX_LONGITUD_PIN = 32


def validar_pin_nuevo(pin: str | None, confirmacion: str | None) -> tuple[str | None, str | None]:
    """Valida un PIN o clave nueva para el aprendiz; retorna (pin_limpio, error)."""
    valor = (pin or '').strip()
    conf = (confirmacion or '').strip()
    if len(valor) < MIN_LONGITUD_PIN:
        return None, f'El PIN o clave debe tener al menos {MIN_LONGITUD_PIN} caracteres.'
    if len(valor) > MAX_LONGITUD_PIN:
        return None, f'El PIN o clave no puede superar los {MAX_LONGITUD_PIN} caracteres.'
    if valor != conf:
        return None, 'El PIN y su confirmación no coinciden.'
    return valor, None


def verificar_credenciales_aprendiz(
    ficha_id: int,
    documento: str | None,
    pin: str | None = '',
) -> tuple[Ficha | None, Aprendiz | None, str | None, bool]:
    """Verifica documento y PIN; indica si el aprendiz requiere activación inicial."""
    ficha = db.session.get(Ficha, ficha_id)
    if not ficha:
        return None, None, 'Ficha no encontrada.', False

    doc = (documento or '').strip()
    aprendiz = Aprendiz.query.filter_by(documento=doc, ficha_id=ficha_id).first()
    if not aprendiz:
        return ficha, None, 'No te encontramos en esta ficha. Verifica tu número de documento.', False

    if not aprendiz.tiene_pin:
        return ficha, aprendiz, None, True

    clave = (pin or '').strip()
    if not clave:
        return ficha, None, 'Ingresa tu PIN o clave personal para continuar.', False
    if not aprendiz.check_pin(clave):
        return (
            ficha,
            None,
            'El PIN no coincide. Si lo olvidaste, pide a tu instructor que lo restablezca.',
            False,
        )
    return ficha, aprendiz, None, False


def activar_acceso_aprendiz(
    aprendiz: Aprendiz,
    pin: str | None,
    confirmacion: str | None,
    acepto_habeas_data: bool,
    acudiente_nombre: str | None = '',
    acudiente_documento: str | None = '',
) -> list[str]:
    """Activa PIN y consentimiento Ley 1581 (incluyendo acudiente si es TI)."""
    errores: list[str] = []
    pin_valido, err_pin = validar_pin_nuevo(pin, confirmacion)
    if err_pin:
        errores.append(err_pin)
    if not acepto_habeas_data:
        errores.append(
            'Debes aceptar el aviso de protección de datos personales (Ley 1581 de 2012) para continuar.'
        )

    nombre_ac = ' '.join((acudiente_nombre or '').split())[:150]
    doc_ac = (acudiente_documento or '').strip()[:30]
    if aprendiz.es_menor_edad:
        if len(nombre_ac) < 3 or len(doc_ac) < 3:
            errores.append(
                'Al ser menor de edad (TI), debes indicar el nombre y documento de tu madre, padre o acudiente.'
            )

    if errores:
        return errores

    ahora = utc_now()
    aprendiz.set_pin(pin_valido)
    aprendiz.acepto_habeas_data_en = ahora
    if aprendiz.es_menor_edad:
        aprendiz.acudiente_nombre = nombre_ac
        aprendiz.acudiente_documento = doc_ac
        aprendiz.acudiente_autorizacion_en = ahora
    return []


def restablecer_pin_aprendiz(aprendiz: Aprendiz) -> None:
    """Limpia el PIN para que el aprendiz vuelva a configurarlo en su próximo ingreso."""
    aprendiz.pin_hash = None
    aprendiz.pin_actualizado_en = None
