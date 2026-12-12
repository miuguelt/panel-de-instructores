"""Contadores rápidos para las cuatro pestañas del módulo Seguimiento."""

import logging

from sqlalchemy import func

log = logging.getLogger(__name__)


def contadores_seguimiento(ficha_id):
    """Devuelve conteos operativos por pestaña sin romper el render si falla la consulta."""
    ceros = {'casos': 0, 'planes': 0, 'novedades': 0, 'observador': 0, 'comite': 0}
    if not ficha_id:
        return ceros
    try:
        from app import db
        from app.models.alertas import Alerta, PlanMejoramiento
        from app.models.novedades import EtapaProductiva, NovedadAprendiz
        from app.models.observador import NotaObservador

        casos = int(
            db.session.query(func.count(func.distinct(Alerta.aprendiz_id)))
            .filter(
                Alerta.ficha_id == ficha_id,
                Alerta.aprendiz_id.isnot(None),
                Alerta.estado.in_(('activa', 'escalada_comite')),
            )
            .scalar()
            or 0
        )
        from sqlalchemy import or_

        planes = int(
            db.session.query(func.count(PlanMejoramiento.id))
            .filter(
                PlanMejoramiento.ficha_id == ficha_id,
                PlanMejoramiento.anulado_en.is_(None),
                or_(
                    PlanMejoramiento.estado.in_(('pendiente', 'requiere_ajustes')),
                    (PlanMejoramiento.estado == 'vencido') & (PlanMejoramiento.remision_id.is_(None)),
                ),
            )
            .scalar()
            or 0
        )
        novedades_pend = int(
            db.session.query(func.count(NovedadAprendiz.id))
            .filter(
                NovedadAprendiz.ficha_id == ficha_id,
                NovedadAprendiz.estado == 'solicitada',
            )
            .scalar()
            or 0
        )
        etapas_sin_aval = int(
            db.session.query(func.count(EtapaProductiva.id))
            .filter(
                EtapaProductiva.ficha_id == ficha_id,
                EtapaProductiva.planeacion_avalada.is_(False),
            )
            .scalar()
            or 0
        )
        observador = int(
            db.session.query(func.count(NotaObservador.id))
            .filter(NotaObservador.ficha_id == ficha_id)
            .scalar()
            or 0
        )
        from app.models.comite import ESTADOS_ACTIVOS, RemisionComite
        comite = int(
            db.session.query(func.count(RemisionComite.id))
            .filter(RemisionComite.ficha_id == ficha_id, RemisionComite.estado.in_(ESTADOS_ACTIVOS))
            .scalar()
            or 0
        )
        return {
            'comite': comite,
            'casos': casos,
            'planes': planes,
            'novedades': novedades_pend + etapas_sin_aval,
            'observador': observador,
        }
    except Exception:
        log.warning('No se pudieron calcular contadores de seguimiento para ficha %s.', ficha_id, exc_info=True)
        try:
            from app import db
            db.session.rollback()
        except Exception:
            pass
        return ceros
