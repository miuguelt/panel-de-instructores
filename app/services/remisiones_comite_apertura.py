"""Abre (o reutiliza) el expediente de comité desde otros flujos del seguimiento.

«Escalar a comité» en Casos y «Remitir plan a comité» en Planes llevan al mismo
expediente que el botón «Enviar a comité»: borrador con las causales que
superan el umbral ya marcadas y el relato sugerido.
"""

from app.services.causales_comite_datos import causales_de_ficha, configuradas
from app.services.redaccion_queja import relato_sugerido
from app.services.remisiones_comite import crear_borrador, remision_activa_de


def abrir_borrador_para(ficha, aprendiz, actor_id):
    """(remisión, creada): la remisión en curso del aprendiz o un borrador nuevo."""
    existente = remision_activa_de(aprendiz.id)
    if existente:
        return existente, False
    causales, hechos = causales_de_ficha(ficha, [aprendiz])
    propias = configuradas(causales.get(aprendiz.id, []))
    datos = hechos.get(aprendiz.id, {})
    relato = relato_sugerido(aprendiz.nombre_completo, propias, ficha.nombre_programa, ficha.codigo,
                             datos.get('fase'))
    return crear_borrador(ficha, aprendiz, actor_id, propias, relato=relato), True
