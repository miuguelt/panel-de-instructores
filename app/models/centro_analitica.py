"""Modelos de analítica histórica (instantáneas periódicas) y metas institucionales del centro."""

from __future__ import annotations

from app import db
from app.helpers import utc_now

INDICADORES_META = (
    'retencion',
    'avance_raps',
    'asistencia',
    'ocupacion_ambientes',
    'ejecucion_horas',
    'certificacion',
    'documental',
)

ETIQUETAS_INDICADOR_META = {
    'retencion': 'Tasa de retención',
    'avance_raps': 'Avance de RAPs aprobados',
    'asistencia': 'Asistencia promedio',
    'ocupacion_ambientes': 'Ocupación de ambientes',
    'ejecucion_horas': 'Ejecución de horas docentes',
    'certificacion': 'Avance de certificación',
    'documental': 'Cumplimiento documental',
}


class InstantaneaCentro(db.Model):
    """Snapshot periódico de KPIs panorámicos (global, por estrategia o por equipo)."""

    __tablename__ = 'instantaneas_centro'

    id = db.Column(db.Integer, primary_key=True)
    fecha_corte = db.Column(db.Date, nullable=False, index=True)
    periodicidad = db.Column(db.String(15), nullable=False, default='semanal')
    equipo_id = db.Column(
        db.Integer,
        db.ForeignKey('equipos_ejecutores.id', ondelete='SET NULL', name='fk_instantanea_equipo'),
        nullable=True,
        index=True,
    )
    sede = db.Column(db.String(120), nullable=True)
    estrategia = db.Column(db.String(30), nullable=True)
    fichas_activas = db.Column(db.Integer, nullable=False, default=0)
    aprendices_activos = db.Column(db.Integer, nullable=False, default=0)
    tasa_retencion = db.Column(db.Float, nullable=True)
    tasa_desercion = db.Column(db.Float, nullable=True)
    avance_raps_pct = db.Column(db.Float, nullable=True)
    asistencia_pct = db.Column(db.Float, nullable=True)
    ocupacion_ambientes_pct = db.Column(db.Float, nullable=True)
    ejecucion_horas_pct = db.Column(db.Float, nullable=True)
    alertas_rojas = db.Column(db.Integer, nullable=False, default=0)
    fichas_sofia_al_dia_pct = db.Column(db.Float, nullable=True)
    cumplimiento_documental_pct = db.Column(db.Float, nullable=True)
    creado_en = db.Column(db.DateTime, nullable=False, default=utc_now)


class MetaCentro(db.Model):
    """Meta institucional por vigencia, trimestre, estrategia y alcance."""

    __tablename__ = 'metas_centro'

    id = db.Column(db.Integer, primary_key=True)
    vigencia = db.Column(db.Integer, nullable=False, index=True)
    trimestre = db.Column(db.Integer, nullable=False, default=0)
    estrategia = db.Column(db.String(30), nullable=False, default='todas')
    equipo_id = db.Column(
        db.Integer,
        db.ForeignKey('equipos_ejecutores.id', ondelete='SET NULL', name='fk_meta_equipo'),
        nullable=True,
    )
    sede = db.Column(db.String(120), nullable=True)
    indicador = db.Column(db.String(40), nullable=False)
    valor_meta = db.Column(db.Float, nullable=False)
    unidad = db.Column(db.String(20), nullable=False, default='%')
    observacion = db.Column(db.String(300), nullable=True)
    actualizado_por_id = db.Column(
        db.Integer,
        db.ForeignKey('instructores.id', ondelete='SET NULL', name='fk_meta_actor'),
        nullable=True,
    )
    actualizado_en = db.Column(db.DateTime, nullable=False, default=utc_now, onupdate=utc_now)

    @property
    def etiqueta_indicador(self) -> str:
        return ETIQUETAS_INDICADOR_META.get(self.indicador, self.indicador)
