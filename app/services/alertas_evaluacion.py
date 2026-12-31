from datetime import datetime, timedelta

from flask import current_app
from sqlalchemy.orm import joinedload

from app import db
from app.models.alertas import Alerta
from app.models.aprendiz import Aprendiz
from app.models.ficha import Ficha
from app.services.alertas_contexto import (
    ContextoFicha,
    fecha_colombia,
    obtener_config_comite,
    plazo_justificacion_efectivo,
)
from app.services.alertas_notificaciones import _notificar_instructores
from app.services.alertas_reglas import _evaluar_aprendiz


VENTANA_REVISION_FICHAS_TERMINADAS = 400


def actualizar_alertas_ficha(ficha_id, ahora=None):
    ahora = ahora or datetime.utcnow()
    hoy = fecha_colombia(ahora)
    ficha = db.session.get(Ficha, ficha_id)
    if not ficha:
        return []
    from app.services.justificaciones import cerrar_justificaciones_vencidas
    cerrar_justificaciones_vencidas(ficha_id, hoy=hoy)
    config = obtener_config_comite(ficha_id)
    resultados = []
    # Un solo indice para toda la ficha: sin el, cada aprendiz repetia los
    # mismos COUNT de asistencia y SELECT de entregas.
    contexto = ContextoFicha(ficha_id, ahora)
    dias_plazo = plazo_justificacion_efectivo(config)

    for aprendiz in Aprendiz.query_para_seguimiento(ficha_id).all():
        resultados.extend(
            _evaluar_aprendiz(ficha, aprendiz, config, contexto, ahora, hoy, dias_plazo)
        )

    # Reglas que dependen de novedades y etapa productiva: se cargan una vez por ficha.
    from app.services.cierre_lectivo import actualizar_alertas_cierre
    from app.services.comite_productiva import actualizar_alertas_productiva
    from app.services.novedades import actualizar_alertas_reintegro, cargar_datos_ficha
    todos = Aprendiz.query.filter_by(ficha_id=ficha_id).all()
    etapas, novedades = cargar_datos_ficha(ficha_id)
    # Fichas terminadas por fecha: etapa productiva no culminada (Art. 30 num. 2).
    actualizar_alertas_productiva(ficha, ahora, contexto=contexto, aprendices=todos,
                                  etapas=etapas, novedades=novedades)
    # Aplazamientos sin reintegro gestionado (Art. 18 num. 3 y Art. 30 num. 3).
    actualizar_alertas_reintegro(ficha, ahora, todos, novedades, contexto=contexto)
    # Pendientes antes del cierre de la etapa lectiva (prevención del Art. 30 num. 2).
    actualizar_alertas_cierre(ficha, ahora, todos, etapas, contexto=contexto)

    db.session.commit()
    from app.services.cronograma import actualizar_alertas_cronograma
    actualizar_alertas_cronograma(ficha_id, ahora=ahora)
    auto_escalar_casos_pendientes(ficha_id, ahora, contexto=contexto)
    return resultados


def auto_escalar_casos_pendientes(ficha_id, ahora=None, contexto=None):
    """Recuerda al instructor los casos abiertos hace mucho; nunca escala solo.

    Pasar un caso a comité exige el informe del instructor (Art. 51, num. 1):
    el sistema solo avisa, una vez por alerta, y la decisión queda en manos
    de una persona.
    """
    ahora = ahora or datetime.utcnow()
    config = obtener_config_comite(ficha_id)
    ficha = db.session.get(Ficha, ficha_id)
    if not ficha:
        return 0
    alertas = Alerta.query.options(joinedload(Alerta.aprendiz)).filter_by(
        ficha_id=ficha_id, estado='activa'
    ).filter(
        Alerta.aprendiz_id.isnot(None)
    ).all()
    recordadas = 0
    for alerta in alertas:
        dias = (ahora - alerta.fecha_generada).days
        if dias >= config.auto_escalar_dias:
            _notificar_instructores(
                ficha,
                f'El caso de {alerta.aprendiz.nombre_completo} lleva {dias} días abierto '
                f'({alerta.titulo}). Revise si corresponde remitirlo a comité con su informe.',
                'escalamiento',
                f'recordatorio-comite:{alerta.id}',
                f'/instructor/fichas/{ficha.id}/casos-seguimiento',
                contexto=contexto,
            )
            recordadas += 1
    if recordadas:
        db.session.commit()
    return recordadas


def ejecutar_revision_automatica():
    ahora = datetime.utcnow()
    hoy = fecha_colombia(ahora)
    # Se incluyen fichas terminadas hasta poco más de un año atrás: en ese
    # intervalo corren la remisión por etapa productiva (Art. 30 num. 2) y la
    # cancelación administrativa (Art. 47 num. 2 par. 1).
    desde = hoy - timedelta(days=VENTANA_REVISION_FICHAS_TERMINADAS)
    fichas = Ficha.query.filter(
        (Ficha.fecha_fin >= desde) | (Ficha.fecha_fin.is_(None))
    ).all()
    evaluadas = 0
    for ficha in fichas:
        ficha_id = ficha.id
        try:
            actualizar_alertas_ficha(ficha_id, ahora)
            evaluadas += 1
        except Exception:
            db.session.rollback()
            current_app.logger.exception('No se pudieron revisar automáticamente las alertas de la ficha %s.', ficha_id)
    return evaluadas
