"""Modelos de ambientes de formación, reservas puntuales y novedades de infraestructura."""

from __future__ import annotations

from app import db
from app.helpers import utc_now
from app.models.programacion import JORNADAS

TIPOS_AMBIENTE = {
    'aula': 'Aula',
    'sala_sistemas': 'Sala de sistemas',
    'laboratorio': 'Laboratorio',
    'taller': 'Taller',
    'auditorio': 'Auditorio',
    'biblioteca': 'Biblioteca',
    'externo': 'Espacio externo',
    'virtual': 'Virtual',
}

ESTADOS_AMBIENTE = {
    'disponible': 'Disponible',
    'mantenimiento': 'En mantenimiento',
    'inactivo': 'Inactivo',
}

TIPOS_RESERVA_AMBIENTE = {
    'comite': 'Comité',
    'reunion': 'Reunión',
    'tyt': 'Prueba Saber TyT',
    'nivelacion': 'Nivelación / apoyo',
    'evento': 'Evento institucional',
    'otra': 'Otra actividad',
}

CATEGORIAS_NOVEDAD_AMBIENTE = {
    'equipos': 'Equipos de cómputo',
    'red': 'Conectividad / red',
    'proyector': 'Proyector / audiovisual',
    'infraestructura': 'Infraestructura / climatización',
    'aseo_mobiliario': 'Mobiliario / aseo',
    'electrico': 'Fluido eléctrico',
    'otra': 'Otra novedad',
}

SEVERIDADES_NOVEDAD = {
    'baja': 'Baja',
    'media': 'Media',
    'alta': 'Alta',
}

ESTADOS_NOVEDAD_AMBIENTE = {
    'abierta': 'Abierta',
    'en_atencion': 'En atención',
    'resuelta': 'Resuelta',
}


class Ambiente(db.Model):
    """Espacio físico o virtual donde se imparte formación o se realizan actividades del centro."""

    __tablename__ = 'ambientes'

    id = db.Column(db.Integer, primary_key=True)
    codigo = db.Column(db.String(40), nullable=True, index=True)
    nombre = db.Column(db.String(120), nullable=False)
    sede = db.Column(db.String(120), nullable=True)
    bloque = db.Column(db.String(80), nullable=True)
    piso = db.Column(db.String(40), nullable=True)
    tipo = db.Column(db.String(30), nullable=False, default='aula', server_default='aula')
    capacidad = db.Column(db.Integer, nullable=True)
    dotacion = db.Column(db.String(300), nullable=True)
    estado = db.Column(db.String(20), nullable=False, default='disponible', server_default='disponible')
    observaciones = db.Column(db.String(400), nullable=True)
    creado_por_id = db.Column(
        db.Integer,
        db.ForeignKey('instructores.id', ondelete='SET NULL', name='fk_ambiente_creado_por'),
        nullable=True,
    )
    creado_en = db.Column(db.DateTime, nullable=False, default=utc_now)
    actualizado_en = db.Column(db.DateTime, nullable=False, default=utc_now, onupdate=utc_now)

    creado_por = db.relationship('Instructor', foreign_keys=[creado_por_id])

    __table_args__ = (
        db.CheckConstraint(
            "tipo IN ('aula', 'sala_sistemas', 'laboratorio', 'taller', 'auditorio', 'biblioteca', 'externo', 'virtual')",
            name='ck_ambiente_tipo',
        ),
        db.CheckConstraint(
            "estado IN ('disponible', 'mantenimiento', 'inactivo')",
            name='ck_ambiente_estado',
        ),
        db.CheckConstraint(
            'capacidad IS NULL OR capacidad > 0',
            name='ck_ambiente_capacidad',
        ),
        db.Index('ix_ambientes_estado_sede_nombre', 'estado', 'sede', 'nombre'),
    )

    @property
    def tipo_etiqueta(self) -> str:
        return TIPOS_AMBIENTE.get(self.tipo, self.tipo)

    @property
    def estado_etiqueta(self) -> str:
        return ESTADOS_AMBIENTE.get(self.estado, self.estado)

    @property
    def ubicacion_resumen(self) -> str:
        partes = [p.strip() for p in (self.sede, self.bloque, self.piso) if p and p.strip()]
        return ' · '.join(partes)

    @property
    def etiqueta_completa(self) -> str:
        if self.codigo and self.codigo.strip():
            codigo = self.codigo.strip()
            if codigo.lower() not in (self.nombre or '').lower():
                return f'{codigo} - {self.nombre}'
        return self.nombre

    @property
    def esta_disponible(self) -> bool:
        return self.estado == 'disponible'

    def __repr__(self) -> str:
        return f'<Ambiente {self.etiqueta_completa}>'


class ReservaAmbiente(db.Model):
    """Reserva puntual de un ambiente libre para comité, reunión, prueba o evento."""

    __tablename__ = 'reservas_ambientes'

    id = db.Column(db.Integer, primary_key=True)
    ambiente_id = db.Column(
        db.Integer,
        db.ForeignKey('ambientes.id', ondelete='CASCADE', name='fk_reserva_ambiente'),
        nullable=False,
        index=True,
    )
    fecha = db.Column(db.Date, nullable=False, index=True)
    jornada = db.Column(db.String(10), nullable=False)
    tipo_actividad = db.Column(db.String(30), nullable=False, default='reunion', server_default='reunion')
    titulo = db.Column(db.String(160), nullable=False)
    motivo = db.Column(db.String(300), nullable=True)
    ficha_id = db.Column(
        db.Integer,
        db.ForeignKey('fichas.id', ondelete='SET NULL', name='fk_reserva_ficha'),
        nullable=True,
        index=True,
    )
    solicitante_id = db.Column(
        db.Integer,
        db.ForeignKey('instructores.id', ondelete='SET NULL', name='fk_reserva_solicitante'),
        nullable=True,
        index=True,
    )
    estado = db.Column(db.String(20), nullable=False, default='activa', server_default='activa')
    cancelada_por_id = db.Column(
        db.Integer,
        db.ForeignKey('instructores.id', ondelete='SET NULL', name='fk_reserva_cancelada_por'),
        nullable=True,
    )
    cancelada_en = db.Column(db.DateTime, nullable=True)
    motivo_cancelacion = db.Column(db.String(300), nullable=True)
    creado_en = db.Column(db.DateTime, nullable=False, default=utc_now)
    actualizado_en = db.Column(db.DateTime, nullable=False, default=utc_now, onupdate=utc_now)

    ambiente = db.relationship(
        'Ambiente',
        foreign_keys=[ambiente_id],
        backref=db.backref('reservas', lazy='dynamic', cascade='all, delete-orphan'),
    )
    ficha = db.relationship('Ficha', foreign_keys=[ficha_id])
    solicitante = db.relationship('Instructor', foreign_keys=[solicitante_id])
    cancelada_por = db.relationship('Instructor', foreign_keys=[cancelada_por_id])

    __table_args__ = (
        db.CheckConstraint("jornada IN ('manana', 'tarde', 'noche')", name='ck_reserva_jornada'),
        db.CheckConstraint("estado IN ('activa', 'cancelada')", name='ck_reserva_estado'),
        db.Index('ix_reserva_amb_fecha_jornada', 'ambiente_id', 'fecha', 'jornada', 'estado'),
    )

    @property
    def jornada_etiqueta(self) -> str:
        return JORNADAS.get(self.jornada, self.jornada)

    @property
    def tipo_etiqueta(self) -> str:
        return TIPOS_RESERVA_AMBIENTE.get(self.tipo_actividad, self.tipo_actividad)

    @property
    def esta_activa(self) -> bool:
        return self.estado == 'activa'

    def __repr__(self) -> str:
        return f'<ReservaAmbiente {self.ambiente_id} {self.fecha} {self.jornada}>'


class NovedadAmbiente(db.Model):
    """Reporte de falla o novedad de infraestructura y dotación en un ambiente."""

    __tablename__ = 'novedades_ambientes'

    id = db.Column(db.Integer, primary_key=True)
    ambiente_id = db.Column(
        db.Integer,
        db.ForeignKey('ambientes.id', ondelete='CASCADE', name='fk_novedad_ambiente'),
        nullable=False,
        index=True,
    )
    reportado_por_id = db.Column(
        db.Integer,
        db.ForeignKey('instructores.id', ondelete='SET NULL', name='fk_novedad_reportado_por'),
        nullable=True,
        index=True,
    )
    categoria = db.Column(db.String(30), nullable=False, default='equipos', server_default='equipos')
    severidad = db.Column(db.String(20), nullable=False, default='media', server_default='media')
    descripcion = db.Column(db.String(500), nullable=False)
    estado = db.Column(db.String(20), nullable=False, default='abierta', server_default='abierta')
    resolucion = db.Column(db.String(400), nullable=True)
    resuelto_por_id = db.Column(
        db.Integer,
        db.ForeignKey('instructores.id', ondelete='SET NULL', name='fk_novedad_resuelto_por'),
        nullable=True,
    )
    creado_en = db.Column(db.DateTime, nullable=False, default=utc_now, index=True)
    resuelto_en = db.Column(db.DateTime, nullable=True)

    ambiente = db.relationship(
        'Ambiente',
        foreign_keys=[ambiente_id],
        backref=db.backref('novedades', lazy='dynamic', cascade='all, delete-orphan'),
    )
    reportado_por = db.relationship('Instructor', foreign_keys=[reportado_por_id])
    resuelto_por = db.relationship('Instructor', foreign_keys=[resuelto_por_id])

    __table_args__ = (
        db.CheckConstraint("severidad IN ('baja', 'media', 'alta')", name='ck_novedad_amb_severidad'),
        db.CheckConstraint("estado IN ('abierta', 'en_atencion', 'resuelta')", name='ck_novedad_amb_estado'),
        db.Index('ix_novedad_amb_estado', 'ambiente_id', 'estado', 'severidad'),
    )

    @property
    def categoria_etiqueta(self) -> str:
        return CATEGORIAS_NOVEDAD_AMBIENTE.get(self.categoria, self.categoria)

    @property
    def severidad_etiqueta(self) -> str:
        return SEVERIDADES_NOVEDAD.get(self.severidad, self.severidad)

    @property
    def estado_etiqueta(self) -> str:
        return ESTADOS_NOVEDAD_AMBIENTE.get(self.estado, self.estado)

    def __repr__(self) -> str:
        return f'<NovedadAmbiente {self.ambiente_id} {self.estado}>'


__all__ = [
    'Ambiente',
    'ReservaAmbiente',
    'NovedadAmbiente',
    'TIPOS_AMBIENTE',
    'ESTADOS_AMBIENTE',
    'TIPOS_RESERVA_AMBIENTE',
    'CATEGORIAS_NOVEDAD_AMBIENTE',
    'SEVERIDADES_NOVEDAD',
    'ESTADOS_NOVEDAD_AMBIENTE',
]
