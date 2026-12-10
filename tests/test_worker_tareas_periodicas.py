"""Pruebas de las tareas periódicas del worker: precargas diarias, resúmenes y despacho."""

import json
import tempfile
import time
import unittest
from datetime import date
from unittest.mock import patch

from app import create_app, db
from app.models import ArchivoFichaVersion, Ficha, ImportacionJob, Instructor
from app.models.archivo_ficha import TIPO_PLANEACION
from app.services.worker_jobs import _manejar_error_job_simple, procesar_resumen
from app.services.worker_precargas import (
    encolar_precargas_diarias,
    programar_precargas_si_nuevo_dia,
)
import worker


class WorkerTareasPeriodicasTestCase(unittest.TestCase):
    def setUp(self):
        self.uploads = tempfile.TemporaryDirectory()
        self.app = create_app({
            'TESTING': True,
            'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
            'SQLALCHEMY_ENGINE_OPTIONS': {},
            'UPLOAD_FOLDER': self.uploads.name,
            'WTF_CSRF_ENABLED': False,
            'RATELIMIT_ENABLED': False,
        })
        self.contexto = self.app.app_context()
        self.contexto.push()
        db.create_all()
        self.instructor = Instructor(nombre='Instructor', correo='worker_periodico@sena.edu.co')
        self.instructor.set_password('x')
        db.session.add(self.instructor)
        db.session.flush()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.contexto.pop()
        self.uploads.cleanup()

    def _ficha(self, codigo, estado_planeacion=None):
        ficha = Ficha(
            codigo=codigo, codigo_ficha=codigo, codigo_programa='228118',
            nombre_programa='Programa', instructor_id=self.instructor.id,
        )
        db.session.add(ficha)
        db.session.flush()
        if estado_planeacion:
            db.session.add(ArchivoFichaVersion(
                ficha_id=ficha.id, instructor_id=self.instructor.id, tipo=TIPO_PLANEACION,
                version=1, nombre_archivo='plan.xlsx', ruta_archivo='planeacion/plan.xlsx',
                estado=estado_planeacion,
            ))
        db.session.commit()
        return ficha

    def _job(self, ficha):
        job = ImportacionJob(
            ficha_id=ficha.id, instructor_id=self.instructor.id, tipo_trabajo='resumen_ficha',
            archivo_path='', nombre_archivo='resumen calculado', estado='encolado',
        )
        db.session.add(job)
        db.session.commit()
        return job

    def test_encolar_precargas_diarias_solo_fichas_con_planeacion_procesada(self):
        con_plan = self._ficha('111111', 'procesado')
        self._ficha('222222', 'error')
        self._ficha('333333')

        with patch('app.services.importacion_jobs.encolar_importacion') as encolar:
            encoladas = encolar_precargas_diarias(self.app, hoy=date(2026, 12, 9))

        self.assertEqual(encoladas, 1)
        self.assertEqual(encolar.call_count, 1)
        trabajos = ImportacionJob.query.filter_by(tipo_trabajo='resumen_ficha').all()
        self.assertEqual([t.ficha_id for t in trabajos], [con_plan.id])
        self.assertEqual(trabajos[0].estado, 'encolado')

    def test_encolar_precargas_diarias_no_cuenta_trabajos_fallidos_ni_detiene_el_lote(self):
        self._ficha('111111', 'procesado')
        self._ficha('222222', 'procesado')

        with patch(
            'app.services.importacion_jobs.encolar_recalculo_resumen',
            side_effect=[RuntimeError('cola caída'), type('T', (), {'estado': 'error'})()],
        ) as encolar:
            encoladas = encolar_precargas_diarias(self.app, hoy=date(2026, 12, 9))

        self.assertEqual(encoladas, 0)
        self.assertEqual(encolar.call_count, 2)

    def test_programar_precargas_una_vez_por_dia(self):
        hoy = date(2026, 12, 9)
        llamadas = []
        with patch('app.services.resultados_persistidos.fecha_corte_bogota', return_value=hoy):
            self.assertEqual(programar_precargas_si_nuevo_dia(self.app, hoy, llamadas.append), hoy)
            self.assertEqual(llamadas, [])

            self.assertEqual(programar_precargas_si_nuevo_dia(self.app, date(2026, 12, 8), llamadas.append), hoy)
            self.assertEqual(llamadas, [hoy])

            with patch('app.services.worker_precargas.encolar_precargas_diarias', return_value=0) as directo:
                self.assertEqual(programar_precargas_si_nuevo_dia(self.app, None), hoy)
            directo.assert_called_once_with(self.app, hoy)

    def test_procesar_resumen_completa_y_guarda_resultado(self):
        job = self._job(self._ficha('444444'))
        job_id = job.id
        with patch('app.services.resultados_persistidos.precargar_resultados_ficha',
                   return_value={'panoramas': 3}) as precargar:
            procesar_resumen(job)

        precargar.assert_called_once()
        actual = db.session.get(ImportacionJob, job_id)
        self.assertEqual(actual.estado, 'completado')
        self.assertEqual(json.loads(actual.resultado), {'panoramas': 3})
        self.assertIsNotNone(actual.terminado_en)

    def test_procesar_resumen_registra_error_del_calculo(self):
        job = self._job(self._ficha('555555'))
        job_id = job.id
        with patch('app.services.resultados_persistidos.precargar_resultados_ficha',
                   side_effect=ValueError('sin datos')):
            procesar_resumen(job)

        actual = db.session.get(ImportacionJob, job_id)
        self.assertEqual(actual.estado, 'error')
        self.assertEqual(actual.error, 'ValueError: sin datos')

    def test_manejar_error_job_simple_recarga_el_trabajo_tras_rollback(self):
        job = self._job(self._ficha('666666'))
        job.nombre_archivo = 'cambio sin confirmar'
        resultado = _manejar_error_job_simple(job, KeyError('campo'), 'Falló la ficha %s')

        self.assertEqual(resultado.id, job.id)
        self.assertEqual(resultado.estado, 'error')
        self.assertEqual(resultado.error, "KeyError: 'campo'")
        self.assertEqual(resultado.nombre_archivo, 'resumen calculado')


class DespacharTareasPeriodicasTestCase(unittest.TestCase):
    def test_no_revisa_tyt_ni_importaciones_antes_de_su_intervalo(self):
        ahora = time.monotonic()
        with patch('worker._programar_precargas_si_nuevo_dia', return_value='hoy') as precargas, \
                patch('app.tyt.revision.revisar_hitos') as hitos, \
                patch('worker._recuperar_importaciones_pendientes') as recuperar:
            fecha, tyt, importaciones = worker._despachar_tareas_periodicas('ayer', ahora, ahora)

        precargas.assert_called_once_with('ayer')
        hitos.assert_not_called()
        recuperar.assert_not_called()
        self.assertEqual((fecha, tyt, importaciones), ('hoy', ahora, ahora))

    def test_ejecuta_revisiones_vencidas_y_tolera_fallos(self):
        antes = time.monotonic() - 1000
        with patch('worker._programar_precargas_si_nuevo_dia', side_effect=RuntimeError('db')), \
                patch('app.tyt.revision.revisar_hitos', side_effect=RuntimeError('tyt')) as hitos, \
                patch('worker._recuperar_importaciones_pendientes', side_effect=RuntimeError('redis')) as recuperar, \
                patch.object(worker.db.session, 'rollback') as rollback:
            fecha, tyt, importaciones = worker._despachar_tareas_periodicas('ayer', antes, antes)

        self.assertEqual(fecha, 'ayer')
        hitos.assert_called_once()
        recuperar.assert_called_once()
        self.assertEqual(rollback.call_count, 2)
        self.assertGreater(tyt, antes)
        self.assertGreater(importaciones, antes)


if __name__ == '__main__':
    unittest.main()
