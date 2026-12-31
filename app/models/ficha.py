import unicodedata

from app import db
from app.helpers import utc_now

NIVELES_FORMACION = {
    'tecnologo': 'Tecnólogo',
    'tecnico': 'Técnico laboral',
    'operario': 'Operario',
    'auxiliar': 'Auxiliar',
    'especializacion': 'Especialización tecnológica',
    'profundizacion': 'Profundización técnica',
    'complementaria': 'Formación complementaria',
}

MODALIDADES_FORMACION = {
    'presencial': 'Presencial',
    'virtual': 'Virtual',
    'a_distancia': 'A distancia',
}

ESTRATEGIAS_FORMACION = {
    'regular': 'Oferta regular',
    'articulacion_media': 'Articulación con la Media',
    'campesena': 'CampeSENA',
    'full_popular': 'Full Popular',
    'dual': 'Formación Dual',
    'fic': 'FIC',
    'aula_movil': 'Aula móvil',
}

REGIMENES_REGLAMENTO = {
    'acuerdo_009_2024': 'Acuerdo 009 de 2024 (y 002/2026)',
    'transicion_007_2012': 'Transición Acuerdo 007 de 2012',
}


def inferir_nivel_formacion(nombre_programa: str | None) -> str:
    """Infiere el nivel SENA desde el nombre del programa; por defecto 'tecnologo'."""
    texto = unicodedata.normalize('NFKD', str(nombre_programa or ''))
    plano = ''.join(c for c in texto if not unicodedata.combining(c)).upper()
    if 'ESPECIALIZAC' in plano:
        return 'especializacion'
    if 'PROFUNDIZAC' in plano:
        return 'profundizacion'
    if 'TECNOL' in plano or 'ADSO' in plano or 'ANALISIS Y DESARROLLO' in plano:
        return 'tecnologo'
    if 'TECNIC' in plano:
        return 'tecnico'
    if 'OPERAR' in plano:
        return 'operario'
    if 'AUXILIAR' in plano:
        return 'auxiliar'
    if 'COMPLEMENTAR' in plano or 'CURSO' in plano:
        return 'complementaria'
    return 'tecnologo'


class Ficha(db.Model):
    __tablename__ = 'fichas'

    id = db.Column(db.Integer, primary_key=True)
    codigo = db.Column(db.String(30), nullable=False, index=True)
    codigo_ficha = db.Column(db.String(30), nullable=True, index=True)
    codigo_programa = db.Column(db.String(30), nullable=True, index=True)
    nombre_programa = db.Column(db.String(200), nullable=False)
    nivel_formacion = db.Column(db.String(30), nullable=True, index=True)
    modalidad = db.Column(
        db.String(20), nullable=False, default='presencial', server_default='presencial', index=True,
    )
    estrategia = db.Column(
        db.String(30), nullable=False, default='regular', server_default='regular', index=True,
    )
    regimen_reglamento = db.Column(
        db.String(25), nullable=False, default='acuerdo_009_2024', server_default='acuerdo_009_2024',
    )
    instructor_id = db.Column(db.Integer, db.ForeignKey('instructores.id'), nullable=False)
    # Equipo ejecutor que orienta la ficha; entre equipos solo se programan transversales.
    equipo_id = db.Column(db.Integer, db.ForeignKey('equipos_ejecutores.id', ondelete='SET NULL'),
                          nullable=True, index=True)
    ambiente_id = db.Column(
        db.Integer,
        db.ForeignKey('ambientes.id', ondelete='SET NULL', name='fk_ficha_ambiente'),
        nullable=True,
        index=True,
    )
    fecha_inicio = db.Column(db.Date, nullable=True)
    fecha_fin = db.Column(db.Date, nullable=True)
    duracion_productiva_meses = db.Column(db.Integer, nullable=False, default=6)
    revision_calculos = db.Column(db.Integer, nullable=False, default=1, server_default='1')
    creada_en = db.Column(db.DateTime, default=utc_now)

    __table_args__ = (
        db.Index('uq_ficha_codigo_ficha', 'codigo_ficha', unique=True,
                 postgresql_where=db.text("codigo_ficha IS NOT NULL")),
    )

    equipo = db.relationship('EquipoEjecutor', foreign_keys=[equipo_id])
    ambiente = db.relationship(
        'Ambiente',
        foreign_keys=[ambiente_id],
        backref=db.backref('fichas_habituales', lazy='dynamic'),
    )
    aprendices = db.relationship('Aprendiz', backref='ficha', lazy='dynamic',
                                 cascade='all, delete-orphan')
    sesiones = db.relationship('SesionAsistencia', backref='ficha', lazy='dynamic',
                               cascade='all, delete-orphan')
    tareas = db.relationship('Tarea', backref='ficha', lazy='dynamic',
                             cascade='all, delete-orphan')
    configuracion_alertas = db.relationship('ConfiguracionAlertas', backref='ficha',
                                            uselist=False, cascade='all, delete-orphan')
    configuracion_ranking = db.relationship('ConfiguracionRanking', backref='ficha',
                                            uselist=False, cascade='all, delete-orphan')
    insignias = db.relationship('Insignia', backref='ficha', lazy='dynamic',
                                cascade='all, delete-orphan')
    puntajes_historicos = db.relationship('PuntajeHistorico', back_populates='ficha',
                                          lazy='dynamic', cascade='all, delete-orphan')
    turnos_aseo = db.relationship('TurnoAseo', backref='ficha', lazy='dynamic',
                                  cascade='all, delete-orphan')
    contadores_aseo = db.relationship('ContadorAseo', backref='ficha', lazy='dynamic',
                                      cascade='all, delete-orphan')
    configuracion_aseo = db.relationship('ConfiguracionAseo', backref='ficha',
                                         uselist=False, cascade='all, delete-orphan')
    instructores_asociados = db.relationship('FichaInstructor', back_populates='ficha',
                                              lazy='dynamic', cascade='all, delete-orphan')
    juicios_evaluativos = db.relationship('JuicioEvaluativo', back_populates='ficha',
                                          lazy='dynamic', cascade='all, delete-orphan')
    materiales = db.relationship('MaterialFicha', backref='ficha', lazy='dynamic',
                                 cascade='all, delete-orphan')
    cortes = db.relationship('Corte', back_populates='ficha', lazy='dynamic',
                             cascade='all, delete-orphan')
    archivos_versionados = db.relationship('ArchivoFichaVersion', back_populates='ficha',
                                           lazy='dynamic', cascade='all, delete-orphan')
    actas = db.relationship('ActaFicha', back_populates='ficha',
                            lazy='dynamic', cascade='all, delete-orphan')
    planeaciones_pedagogicas = db.relationship(
        'PlaneacionPedagogica',
        back_populates='ficha',
        lazy='dynamic',
        cascade='all, delete-orphan',
    )

    @property
    def nivel_efectivo(self) -> str:
        return self.nivel_formacion or inferir_nivel_formacion(self.nombre_programa)

    @property
    def es_tecnologo(self) -> bool:
        return self.nivel_efectivo == 'tecnologo'

    @property
    def etiqueta_nivel(self) -> str:
        return NIVELES_FORMACION.get(self.nivel_efectivo, self.nivel_efectivo.title())

    @property
    def etiqueta_modalidad(self) -> str:
        clave = self.modalidad or 'presencial'
        return MODALIDADES_FORMACION.get(clave, clave.replace('_', ' ').title())

    @property
    def etiqueta_estrategia(self) -> str:
        clave = self.estrategia or 'regular'
        return ESTRATEGIAS_FORMACION.get(clave, clave.replace('_', ' ').title())

    def __repr__(self):
        return f'<Ficha {self.codigo} - {self.nombre_programa}>'


@db.event.listens_for(Ficha, 'before_insert')
def asignar_equipo_del_responsable(_mapper, connection, ficha):
    """Una ficha nueva toma el equipo del área de su programa o, si no, el de su responsable."""
    if ficha.nivel_formacion is None and ficha.nombre_programa:
        ficha.nivel_formacion = inferir_nivel_formacion(ficha.nombre_programa)
    if ficha.equipo_id is None and (ficha.codigo_programa or ficha.nombre_programa):
        from app.services.catalogo_formacion import equipo_para_programa
        ficha.equipo_id = equipo_para_programa(connection, ficha.codigo_programa, ficha.nombre_programa)
    if ficha.equipo_id is None and ficha.instructor_id:
        from app.models.instructor import Instructor
        ficha.equipo_id = connection.execute(
            db.select(Instructor.equipo_id).where(Instructor.id == ficha.instructor_id)
        ).scalar()
