"""Pruebas directas de los servicios extraídos de las vistas del instructor.

Las rutas HTTP ya ejercitan estos servicios de forma indirecta; aquí se invocan por
su nombre para fijar su contrato y para que la compuerta de la Regla 5.0 encuentre
la evidencia sin depender de suites HTTP pesadas.
"""

import io
import zipfile
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

from flask_login import login_user
from werkzeug.datastructures import MultiDict

import app.routes.instructor as paquete_instructor
from app import db
from app.models import ArchivoFichaVersion, Entrega, RegistroAsistencia, SesionAsistencia
from app.services.asistencia_vistas import (
    construir_contexto_modal_asistencia,
    procesar_post_asistencia,
)
from app.services.entregas_instructor import aplicar_evaluacion_bloque
from app.services.evaluacion_evidencias import validar_calificacion
from app.services.planeacion_cargas import construir_zip_fuentes
from app.services.tareas_tablero import construir_contexto_tablero_tareas
from tests.test_flujos_web import FlujosWebBase


def _falla(*_args, **_kwargs):
    raise RuntimeError('servicio secundario no disponible')


class ProcesarPostAsistenciaTestCase(FlujosWebBase):
    def _formulario(self, fecha, estado_aprendiz='FALTA'):
        return {
            'fecha': fecha.isoformat(),
            f'asistencia_{self.aprendiz.id}': estado_aprendiz,
            f'asistencia_{self.otro_aprendiz.id}': 'ASISTE',
        }

    def test_guarda_la_sesion_y_reporta_exito(self):
        fecha = date.today() - timedelta(days=1)
        resultado = procesar_post_asistencia(
            self.ficha.id, None, self._formulario(fecha), paquete_instructor, self.instructor.id,
        )

        self.assertEqual(resultado[0], fecha)
        self.assertEqual(resultado[2], 'success')
        self.assertIn('Asistencia guardada correctamente', resultado[1])
        sesion = SesionAsistencia.query.filter_by(ficha_id=self.ficha.id, fecha=fecha).one()
        estados = {r.aprendiz_id: r.estado for r in RegistroAsistencia.query.filter_by(sesion_id=sesion.id)}
        self.assertEqual(estados, {self.aprendiz.id: 'FALTA', self.otro_aprendiz.id: 'ASISTE'})

    def test_rechaza_fecha_ausente_o_invalida_sin_escribir(self):
        sesiones_antes = SesionAsistencia.query.count()

        self.assertEqual(
            procesar_post_asistencia(self.ficha.id, None, {}, paquete_instructor, self.instructor.id),
            (None, 'Debes indicar la fecha de la sesión.', 'error'),
        )
        self.assertEqual(
            procesar_post_asistencia(self.ficha.id, None, {'fecha': '31-02-2026'}, paquete_instructor, self.instructor.id),
            (None, 'La fecha de la sesión no tiene un formato válido.', 'error'),
        )
        self.assertEqual(SesionAsistencia.query.count(), sesiones_antes)

    def test_exige_causal_valida_en_falta_justificada(self):
        fecha = date.today() - timedelta(days=2)
        formulario = self._formulario(fecha, estado_aprendiz='FALTA_JUSTIFICADA')

        _, mensaje, categoria = procesar_post_asistencia(
            self.ficha.id, None, formulario, paquete_instructor, self.instructor.id,
        )

        self.assertEqual(categoria, 'error')
        self.assertIn('causal válida', mensaje)
        self.assertIsNone(SesionAsistencia.query.filter_by(ficha_id=self.ficha.id, fecha=fecha).first())

    def test_conserva_la_asistencia_si_fallan_los_servicios_secundarios(self):
        fecha = date.today() - timedelta(days=3)
        paquete_caido = SimpleNamespace(
            ajustar_turno_por_asistencia=_falla,
            actualizar_alertas_ficha=_falla,
            actualizar_participacion_ficha=_falla,
        )

        _, mensaje, categoria = procesar_post_asistencia(
            self.ficha.id, None, self._formulario(fecha), paquete_caido, self.instructor.id,
        )

        self.assertEqual(categoria, 'success')
        self.assertIn('turnos de aseo, alertas, ranking', mensaje)
        self.assertIsNotNone(SesionAsistencia.query.filter_by(ficha_id=self.ficha.id, fecha=fecha).first())


class ContextoModalAsistenciaTestCase(FlujosWebBase):
    def test_resume_faltas_racha_y_porcentaje_del_aprendiz(self):
        ayer = date.today() - timedelta(days=1)
        sesion_ayer = SesionAsistencia(ficha_id=self.ficha.id, fecha=ayer)
        db.session.add(sesion_ayer)
        db.session.flush()
        db.session.add(RegistroAsistencia(sesion_id=sesion_ayer.id, aprendiz_id=self.aprendiz.id, estado='FALTA'))
        db.session.commit()

        contexto = construir_contexto_modal_asistencia(self.ficha, self.aprendiz, None)

        self.assertEqual(contexto['aprendiz'], self.aprendiz)
        self.assertEqual(contexto['total_sesiones'], 2)
        self.assertEqual(contexto['total_asistencias'], 1)
        self.assertEqual(contexto['total_faltas_nj'], 1)
        self.assertEqual(contexto['total_faltas_j'], 0)
        self.assertEqual(contexto['racha_actual'], 1)
        self.assertEqual(list(contexto['faltas']), [ayer.isoformat()])
        self.assertEqual(contexto['faltas_detalladas'][0]['estado'], 'FALTA')
        self.assertEqual(contexto['max_faltas_dia'], 1)
        self.assertLess(contexto['pct_asistencia'], 100)
        self.assertIsNotNone(contexto['config_alertas'])


class EvaluacionBloqueTestCase(FlujosWebBase):
    def test_califica_todas_las_entregas_seleccionadas(self):
        formulario = MultiDict([
            ('entrega_ids', str(self.entrega.id)),
            ('entrega_ids', 'no-numerico'),
            ('calificacion_general', 'A'),
            ('feedback_general', '  Buen trabajo  '),
            ('estado_revision_general', 'otro'),
        ])

        ok, mensaje, categoria, total = aplicar_evaluacion_bloque(
            self.tarea, self.ficha, formulario, self.instructor.id, validar_calificacion,
        )

        self.assertEqual((ok, categoria, total), (True, 'success', 1))
        self.assertEqual(mensaje, 'Se evaluaron 1 entrega(s) correctamente.')
        entrega = db.session.get(Entrega, self.entrega.id)
        self.assertTrue(entrega.calificada)
        self.assertEqual(entrega.feedback, 'Buen trabajo')
        self.assertEqual(entrega.estado_revision, 'aprobada')
        self.assertEqual(entrega.revisada_por_id, self.instructor.id)

    def test_rechaza_seleccion_vacia_calificacion_invalida_o_entrega_ajena(self):
        def rechazar(_valor, obligatoria=False):
            return None, 'Calificación inválida.'

        sin_seleccion = aplicar_evaluacion_bloque(
            self.tarea, self.ficha, MultiDict([('calificacion_general', 'A')]), self.instructor.id, validar_calificacion,
        )
        invalida = aplicar_evaluacion_bloque(
            self.tarea, self.ficha, MultiDict([('entrega_ids', str(self.entrega.id))]), self.instructor.id, rechazar,
        )
        ajena = aplicar_evaluacion_bloque(
            self.tarea, self.ficha,
            MultiDict([('entrega_ids', '999999'), ('calificacion_general', 'A')]),
            self.instructor.id, validar_calificacion,
        )

        self.assertEqual(sin_seleccion, (False, 'Selecciona al menos una entrega para evaluar.', 'error', 0))
        self.assertEqual(invalida, (False, 'Calificación inválida.', 'error', 0))
        self.assertFalse(ajena[0])
        self.assertIn('no pertenecen a esta tarea', ajena[1])
        self.assertFalse(db.session.get(Entrega, self.entrega.id).calificada)


class ZipFuentesTestCase(FlujosWebBase):
    def _registrar_version(self, nombre, crear_archivo=True):
        relativa = f'fichas/{self.ficha.id}/planeacion/v1_{nombre}'
        if crear_archivo:
            ruta = Path(self.uploads.name) / relativa
            ruta.parent.mkdir(parents=True, exist_ok=True)
            ruta.write_bytes(b'contenido de prueba')
        version = ArchivoFichaVersion(
            ficha_id=self.ficha.id,
            instructor_id=self.instructor.id,
            tipo='planeacion',
            version=1,
            nombre_archivo=nombre,
            ruta_archivo=relativa,
            hash_sha256='abc',
            tamano_bytes=19,
            estado='procesado',
        )
        db.session.add(version)
        db.session.commit()
        return version

    def test_sin_documentos_no_genera_zip(self):
        self.assertEqual(construir_zip_fuentes(self.ficha), (None, 'sin_docs'))

    def test_archivo_ausente_del_almacenamiento_no_genera_zip(self):
        self._registrar_version('Perdida.xlsx', crear_archivo=False)
        self.assertEqual(construir_zip_fuentes(self.ficha), (None, 'sin_recuperar'))

    def test_empaqueta_la_planeacion_con_su_nombre_original(self):
        self._registrar_version('Planeacion_Oficial.xlsx')

        buffer, nombre_zip = construir_zip_fuentes(self.ficha)

        self.assertEqual(nombre_zip, f'fuentes_ficha_{self.ficha.codigo}.zip')
        with zipfile.ZipFile(io.BytesIO(buffer.read())) as zf:
            self.assertEqual(zf.namelist(), ['Planeacion_Oficial.xlsx'])
            self.assertEqual(zf.read('Planeacion_Oficial.xlsx'), b'contenido de prueba')


class ContextoTableroTareasTestCase(FlujosWebBase):
    def test_modo_propio_lista_las_tareas_del_instructor(self):
        with self.app.test_request_context():
            login_user(self.instructor)
            contexto = construir_contexto_tablero_tareas(
                self.ficha, None, None, False, self.instructor.id, 'mias',
            )

        self.assertEqual([t.id for t in contexto['tareas']], [self.tarea.id])
        self.assertIsNone(contexto['grupos'])
        self.assertEqual(contexto['cortes_editables'], [])
        self.assertEqual(contexto['filtro_instructor'], 'mias')
        self.assertEqual(contexto['instructores_ficha'], [self.instructor])
        self.assertIn(self.tarea.id, contexto['panorama_tareas'])
        self.assertIn('por_calificar', contexto['metricas_resumen'])

    def test_filtro_por_otro_instructor_y_modo_todos(self):
        with self.app.test_request_context():
            login_user(self.instructor)
            filtrado = construir_contexto_tablero_tareas(
                self.ficha, None, None, False, self.instructor.id, str(self.ajeno.id),
            )
            todos = construir_contexto_tablero_tareas(
                self.ficha, None, None, True, self.instructor.id, 'todas',
            )

        self.assertEqual(filtrado['tareas'], [])
        self.assertEqual([t.id for t in todos['tareas']], [self.tarea.id])
        self.assertIsNotNone(todos['grupos'])
        self.assertTrue(todos['modo_todos'])
