from collections import defaultdict
from datetime import datetime, timedelta, timezone

from app import db
from app.models.alertas import Alerta, ConfiguracionAlertas, ConfiguracionAlertasComite, Notificacion
from app.models.asistencia import JustificacionInasistencia, RegistroAsistencia, SesionAsistencia
from app.models.ficha_instructor import FichaInstructor
from app.models.observador import TIPO_NEGATIVA, NotaObservador
from app.models.tarea import Entrega, ProrrogaTarea, Tarea
from app.services.asistencia import contar_sesiones_registradas
from app.services.trabajos_grupales import obtener_destinatarios_y_entregas_grupales


_SIN_CARGAR = object()


def _instructores_ficha(ficha):
    ids = {ficha.instructor_id}
    ids.update(v.instructor_id for v in FichaInstructor.query.filter_by(ficha_id=ficha.id).all())
    return ids


class ContextoFicha:
    """Datos de una ficha cargados de una sola vez para evaluar a todos sus aprendices.

    Las reglas del reglamento se evaluan aprendiz por aprendiz. Consultadas de
    forma individual, una ficha de 30 aprendices con 20 sesiones y 10 tareas
    disparaba cientos de SELECT por peticion (un COUNT de faltas por aprendiz,
    un SELECT de entrega por tarea y aprendiz...). Aqui se traen los mismos
    datos en cuatro consultas y las funciones de calculo leen de estos indices.
    """

    def __init__(self, ficha_id, ahora=None):
        self.ficha_id = ficha_id
        self.ahora = ahora or datetime.utcnow()

        # aprendiz_id -> [(fecha_sesion, estado)] ordenado por fecha ascendente
        self.asistencia = defaultdict(list)
        filas = (
            db.session.query(
                RegistroAsistencia.aprendiz_id,
                SesionAsistencia.fecha,
                RegistroAsistencia.estado,
            )
            .join(SesionAsistencia, RegistroAsistencia.sesion_id == SesionAsistencia.id)
            .filter(SesionAsistencia.ficha_id == ficha_id)
            .order_by(SesionAsistencia.fecha.asc())
            .all()
        )
        for aprendiz_id, fecha, estado in filas:
            self.asistencia[aprendiz_id].append((fecha, estado))

        self.total_sesiones = contar_sesiones_registradas(ficha_id)
        self.tareas = Tarea.query.filter_by(ficha_id=ficha_id).all()

        # aprendiz_id -> {tarea_id: entrega mas reciente}
        self.entregas = defaultdict(dict)
        entregas = (
            Entrega.query
            .join(Tarea, Entrega.tarea_id == Tarea.id)
            .filter(Tarea.ficha_id == ficha_id)
            .order_by(Entrega.fecha_entrega.desc(), Entrega.id.desc())
            .all()
        )
        for entrega in entregas:
            self.entregas[entrega.aprendiz_id].setdefault(entrega.tarea_id, entrega)

        self.destinatarios_grupales, entregas_grupales = (
            obtener_destinatarios_y_entregas_grupales(
                ficha_id, [tarea.id for tarea in self.tareas]
            )
        )
        for tarea in self.tareas:
            if tarea.es_grupal:
                for entregas_aprendiz in self.entregas.values():
                    entregas_aprendiz.pop(tarea.id, None)
        for (tarea_id, aprendiz_id), entrega in entregas_grupales.items():
            self.entregas[aprendiz_id][tarea_id] = entrega

        self.prorrogas = defaultdict(dict)
        prorrogas = (
            ProrrogaTarea.query
            .join(Tarea, ProrrogaTarea.tarea_id == Tarea.id)
            .filter(Tarea.ficha_id == ficha_id)
            .all()
        )
        for p in prorrogas:
            self.prorrogas[p.aprendiz_id][p.tarea_id] = p

        # Se llenan bajo demanda: solo actualizar_alertas_ficha los necesita.
        self._alertas = None
        self._notas_negativas = None
        self._claves_notificacion = None
        self._instructores = None
        self._config_correo = _SIN_CARGAR
        self._en_revision_oportuna = None

    def registros(self, aprendiz_id):
        return self.asistencia.get(aprendiz_id, [])

    def en_revision_oportuna_de(self, aprendiz_id):
        """Fechas con justificación oportuna en revisión del instructor (no consolidan)."""
        if self._en_revision_oportuna is None:
            self._en_revision_oportuna = defaultdict(set)
            filas = (
                db.session.query(JustificacionInasistencia.aprendiz_id, JustificacionInasistencia.fecha_falta)
                .filter(
                    JustificacionInasistencia.ficha_id == self.ficha_id,
                    JustificacionInasistencia.estado == 'en_revision',
                    JustificacionInasistencia.es_extemporanea.is_(False),
                )
                .all()
            )
            for ap_id, fecha_falta in filas:
                self._en_revision_oportuna[ap_id].add(fecha_falta)
        return self._en_revision_oportuna.get(aprendiz_id, set())

    def entregas_de(self, aprendiz_id):
        return self.entregas.get(aprendiz_id, {})

    def prorroga(self, aprendiz_id, tarea_id):
        return self.prorrogas.get(aprendiz_id, {}).get(tarea_id)

    def alertas_de(self, aprendiz_id):
        if self._alertas is None:
            self._alertas = defaultdict(list)
            for alerta in Alerta.query.filter(
                Alerta.ficha_id == self.ficha_id,
                Alerta.aprendiz_id.isnot(None),
            ).order_by(Alerta.fecha_generada.desc()).all():
                self._alertas[alerta.aprendiz_id].append(alerta)
        return self._alertas[aprendiz_id]

    def notas_negativas_de(self, aprendiz_id):
        """Fechas de los llamados de atencion del observador de un aprendiz.

        Solo se necesitan las fechas para contar los de la ventana vigente; una
        consulta por ficha evita un SELECT por aprendiz durante la evaluacion.
        """
        if self._notas_negativas is None:
            self._notas_negativas = defaultdict(list)
            filas = (
                db.session.query(NotaObservador.aprendiz_id, NotaObservador.fecha)
                .filter(
                    NotaObservador.ficha_id == self.ficha_id,
                    NotaObservador.tipo == TIPO_NEGATIVA,
                )
                .all()
            )
            for nota_aprendiz_id, fecha in filas:
                self._notas_negativas[nota_aprendiz_id].append(fecha)
        return self._notas_negativas[aprendiz_id]

    def registrar_alerta(self, alerta):
        """Indexa una alerta recien creada para que el resto del bucle la vea."""
        if self._alertas is not None:
            self._alertas[alerta.aprendiz_id].insert(0, alerta)

    def notificacion_existe(self, destinatario_tipo, destinatario_id, clave):
        if self._claves_notificacion is None:
            self._claves_notificacion = {
                (tipo, destino, clave_existente)
                for tipo, destino, clave_existente in db.session.query(
                    Notificacion.destinatario_tipo,
                    Notificacion.destinatario_id,
                    Notificacion.clave,
                ).filter(Notificacion.ficha_id == self.ficha_id).all()
            }
        return (destinatario_tipo, destinatario_id, clave) in self._claves_notificacion

    def anotar_notificacion(self, destinatario_tipo, destinatario_id, clave):
        if self._claves_notificacion is not None:
            self._claves_notificacion.add((destinatario_tipo, destinatario_id, clave))

    def instructores(self, ficha):
        if self._instructores is None:
            self._instructores = _instructores_ficha(ficha)
        return self._instructores

    def config_correo(self):
        if self._config_correo is _SIN_CARGAR:
            self._config_correo = ConfiguracionAlertasComite.query.filter_by(
                ficha_id=self.ficha_id
            ).first()
        return self._config_correo


def _contexto(ficha_id, contexto=None, ahora=None):
    """Devuelve el contexto recibido o construye uno para un uso aislado."""
    return contexto if contexto is not None else ContextoFicha(ficha_id, ahora)


def obtener_config_comite(ficha_id, crear=True):
    config = ConfiguracionAlertasComite.query.filter_by(ficha_id=ficha_id).first()
    if not config and crear:
        config = ConfiguracionAlertasComite(ficha_id=ficha_id)
        db.session.add(config)
        db.session.flush()
    return config


def obtener_config_asistencia(ficha_id, crear=True):
    config = ConfiguracionAlertas.query.filter_by(ficha_id=ficha_id).first()
    if not config and crear:
        config = ConfiguracionAlertas(ficha_id=ficha_id)
        db.session.add(config)
        db.session.flush()
    return config


def fecha_colombia(ahora):
    """Fecha civil en Colombia (UTC-5, sin horario de verano) de un instante UTC.

    Las reglas cuentan días de formación: con la fecha UTC, desde las 7 p. m.
    el sistema ya creía estar en el día siguiente.
    """
    if isinstance(ahora, datetime):
        if ahora.tzinfo is not None:
            ahora = ahora.astimezone(timezone.utc).replace(tzinfo=None)
        return (ahora - timedelta(hours=5)).date()
    return ahora


def plazo_justificacion_efectivo(config):
    """Días hábiles para justificar: nunca menos de los 5 del Art. 28, par. 3."""
    from app.services.debido_proceso import DIAS_HABILES_JUSTIFICACION
    return max(DIAS_HABILES_JUSTIFICACION, int(config.dias_plazo_justificacion or 0))
