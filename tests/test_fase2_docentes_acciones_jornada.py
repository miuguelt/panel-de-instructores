"""Pruebas de Fase 2: desempeño docente integral, acciones en lote, novedades y Mi jornada hoy."""

from __future__ import annotations

import io
import unittest
from datetime import date, datetime, timedelta

from openpyxl import load_workbook

from app import create_app, db
from app.models.acta import ActaFicha, ESTADO_ACTA_APROBADA
from app.models.alertas import Alerta, PlanMejoramiento
from app.models.aprendiz import Aprendiz
from app.models.archivo_ficha import ArchivoFichaVersion, TIPO_REPORTE_JUICIOS
from app.models.asistencia import JustificacionInasistencia, RegistroAsistencia, SesionAsistencia
from app.models.coordinacion_alcance import CoordinadorAlcance
from app.models.corte import Corte
from app.models.equipo import EquipoEjecutor
from app.models.fase3_institucional import EncuestaDocenteRespuesta, PlanEni
from app.models.ficha import Ficha
from app.models.instructor import Instructor, VINCULACION_CONTRATISTA, VINCULACION_PLANTA
from app.models.novedades import NovedadAprendiz
from app.models.programacion import ActividadComplementariaInstructor, AsignacionProgramacion
from app.models.tarea import Entrega, Tarea
from app.services.coordinacion_acciones import (
    decidir_novedad_coordinacion,
    enviar_recordatorios_masivos,
    listar_novedades_pendientes_alcance,
)
from app.services.desempeno_docente import (
    construir_autodiagnostico_instructor,
    construir_reporte_docente_integral,
    exportar_reporte_docente_xlsx,
)
from app.services.mi_jornada import construir_mi_jornada
from app.services.novedades import ErrorNovedad


class Fase2DocentesAccionesJornadaTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app({
            'TESTING': True,
            'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
            'SQLALCHEMY_ENGINE_OPTIONS': {},
            'WTF_CSRF_ENABLED': False,
            'RATELIMIT_ENABLED': False,
        })
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()
        self.client = self.app.test_client()

        self.hoy = date(2027, 1, 6)  # miércoles
        self.eq_a = EquipoEjecutor(nombre='Sistemas', activo=True)
        self.eq_b = EquipoEjecutor(nombre='Diseño', activo=True)
        db.session.add_all([self.eq_a, self.eq_b])
        db.session.flush()

        self.coord = self._inst('Coord Restringida', 'cr@sena.edu.co', 'coordinacion')
        self.admin = self._inst('Admin Total', 'at@sena.edu.co', 'admin')
        self.planta = self._inst('Ana Planta', 'ap@sena.edu.co', 'colaborador', self.eq_a.id, VINCULACION_PLANTA)
        self.ops = self._inst('Beto OPS', 'bo@sena.edu.co', 'colaborador', self.eq_b.id, VINCULACION_CONTRATISTA, horas_objetivo=160)
        self.sin_vinc = self._inst('Carlos Libre', 'cl@sena.edu.co', 'colaborador', self.eq_a.id, None)

        db.session.add(CoordinadorAlcance(instructor_id=self.coord.id, equipo_id=self.eq_a.id))

        self.ficha_a = Ficha(
            codigo='3500100', nombre_programa='ADSO', instructor_id=self.planta.id,
            equipo_id=self.eq_a.id, fecha_inicio=date(2026, 1, 1), fecha_fin=date(2027, 12, 31),
        )
        self.ficha_b = Ficha(
            codigo='3500200', nombre_programa='Multimedia', instructor_id=self.ops.id,
            equipo_id=self.eq_b.id, fecha_inicio=date(2026, 1, 1), fecha_fin=date(2027, 12, 31),
        )
        db.session.add_all([self.ficha_a, self.ficha_b])
        db.session.flush()

        self.corte_a = Corte(ficha_id=self.ficha_a.id, instructor_id=self.planta.id, nombre='T1')
        self.corte_b = Corte(ficha_id=self.ficha_b.id, instructor_id=self.ops.id, nombre='T1')
        db.session.add_all([self.corte_a, self.corte_b])
        db.session.flush()

        self.ap_a = Aprendiz(documento='3001', nombre='Elena', apellidos='Uno', ficha_id=self.ficha_a.id, estado='EN_FORMACION')
        self.ap_b = Aprendiz(documento='3002', nombre='Pedro', apellidos='Dos', ficha_id=self.ficha_b.id, estado='EN_FORMACION')
        db.session.add_all([self.ap_a, self.ap_b])
        db.session.flush()

        # Programación y sesiones (planta tiene llamado hoy hecho, OPS pendiente)
        db.session.add(AsignacionProgramacion(
            instructor_id=self.planta.id, ficha_id=self.ficha_a.id,
            fecha_inicio=date(2027, 1, 1), fecha_fin=date(2027, 1, 31), dias_semana=63, jornada='manana',
        ))
        db.session.add(AsignacionProgramacion(
            instructor_id=self.ops.id, ficha_id=self.ficha_b.id,
            fecha_inicio=date(2027, 1, 1), fecha_fin=date(2027, 1, 31), dias_semana=63, jornada='tarde',
        ))
        db.session.add(ActividadComplementariaInstructor(
            instructor_id=self.planta.id, tipo='proyecto_curricular', descripcion='Guía',
            horas_semana=6.0, fecha_inicio=date(2027, 1, 1), fecha_fin=date(2027, 1, 31),
        ))
        ses = SesionAsistencia(
            ficha_id=self.ficha_a.id, corte_id=self.corte_a.id, fecha=self.hoy,
            jornada='manana', registrado_por_id=self.planta.id,
        )
        db.session.add(ses)
        db.session.flush()
        db.session.add(RegistroAsistencia(sesion_id=ses.id, aprendiz_id=self.ap_a.id, estado='ASISTE'))

        # Tarea con entrega vencida SLA (> 2 días hábiles)
        t_a = Tarea(ficha_id=self.ficha_a.id, instructor_id=self.planta.id, titulo='Guía 1', descripcion='D', sla_revision_dias_habiles=2)
        db.session.add(t_a)
        db.session.flush()
        db.session.add(Entrega(
            tarea_id=t_a.id, aprendiz_id=self.ap_a.id,
            fecha_entrega=datetime(2026, 12, 28, 9, 0), calificada=False, estado_revision='pendiente',
        ))
        db.session.add(JustificacionInasistencia(
            ficha_id=self.ficha_a.id, aprendiz_id=self.ap_a.id,
            fecha_falta=date(2027, 1, 4), fecha_limite=date(2027, 1, 11), estado='en_revision',
        ))
        db.session.add(PlanMejoramiento(
            ficha_id=self.ficha_a.id, aprendiz_id=self.ap_a.id, actividades='Taller',
            estado='pendiente', evidencia_url='https://example.com/ev',
        ))
        db.session.add(Alerta(
            ficha_id=self.ficha_a.id, aprendiz_id=self.ap_a.id,
            nivel='roja', titulo='Riesgo', mensaje='Inasistencia', estado='activa',
        ))
        self.nov_a = NovedadAprendiz(
            ficha_id=self.ficha_a.id, aprendiz_id=self.ap_a.id, tipo='traslado',
            estado='solicitada', fecha_solicitud=self.hoy, observacion='Cambio de sede',
        )
        self.nov_b = NovedadAprendiz(
            ficha_id=self.ficha_b.id, aprendiz_id=self.ap_b.id, tipo='retiro_voluntario',
            estado='solicitada', fecha_solicitud=self.hoy, observacion='Motivo personal',
        )
        db.session.add_all([self.nov_a, self.nov_b])

        # Encuesta docente: Planta tiene 5 respuestas (visible), OPS tiene 4 (protegida)
        for i in range(5):
            db.session.add(EncuestaDocenteRespuesta(
                ficha_id=self.ficha_a.id, instructor_id=self.planta.id, periodo='2027-1',
                hash_participacion=f'planta_{i}', claridad=5, puntualidad=4, acompanamiento=5,
            ))
        for i in range(4):
            db.session.add(EncuestaDocenteRespuesta(
                ficha_id=self.ficha_b.id, instructor_id=self.ops.id, periodo='2027-1',
                hash_participacion=f'ops_{i}', claridad=3, puntualidad=3, acompanamiento=3,
            ))

        db.session.add(PlanEni(
            instructor_id=self.planta.id, vigencia=2027, curso_titulo='Pedagogía digital',
            horas_meta=40, horas_cumplidas=20, estado='en_curso',
        ))
        # SOFIA al día en ficha_a, desactualizado en ficha_b
        db.session.add(ArchivoFichaVersion(
            ficha_id=self.ficha_a.id, instructor_id=self.planta.id, tipo=TIPO_REPORTE_JUICIOS,
            version=1, nombre_archivo='j.xlsx', ruta_archivo='j.xlsx', estado='procesado',
            creado_en=datetime(2027, 1, 5, 10, 0),
        ))
        db.session.add(ActaFicha(
            ficha_id=self.ficha_a.id, creado_por_id=self.planta.id, tipo='avance',
            estado=ESTADO_ACTA_APROBADA, es_vigente=True, numero_acta='01',
            titulo_reunion='Seguimiento', fecha_reunion=self.hoy - timedelta(days=5),
        ))
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _inst(self, nombre, correo, rol, equipo_id=None, vinc=None, horas_objetivo=None):
        inst = Instructor(
            nombre=nombre, correo=correo, rol=rol, equipo_id=equipo_id,
            tipo_vinculacion=vinc, horas_objetivo=horas_objetivo,
            activo=True, perfil_completo=True,
        )
        inst.set_password('Clave123!')
        db.session.add(inst)
        db.session.flush()
        return inst

    def _entrar(self, usuario):
        with self.client.session_transaction() as sess:
            sess['_user_id'] = f'{usuario.id}:1'
            sess['_fresh'] = True

    def test_desempeno_docente_privacidad_y_excel(self):
        rep = construir_reporte_docente_integral(2027, 1, hoy=self.hoy)
        por_id = {f['instructor'].id: f for f in rep['filas']}
        f_p = por_id[self.planta.id]
        f_o = por_id[self.ops.id]
        f_s = por_id[self.sin_vinc.id]

        # Encuesta n=5 visible, n=4 protegida
        self.assertIsNotNone(f_p['encuesta_promedio'])
        self.assertFalse(f_p['encuesta_protegida'])
        self.assertIsNone(f_o['encuesta_promedio'])
        self.assertTrue(f_o['encuesta_protegida'])

        self.assertGreater(f_p['complementarias'], 0)
        self.assertEqual(f_p['plan_eni_pct'], 50.0)
        self.assertEqual(f_p['sofia_al_dia_pct'], 100.0)
        self.assertEqual(f_p['entregas_fuera_sla'], 1)
        self.assertEqual(f_s['pactadas'], 0.0)
        self.assertIsNone(f_s['sofia_al_dia_pct'])

        auto = construir_autodiagnostico_instructor(self.planta, anio=2027, mes=1, hoy=self.hoy)
        self.assertEqual(auto['fila']['instructor'].id, self.planta.id)

        xlsx = exportar_reporte_docente_xlsx(rep)
        wb = load_workbook(io.BytesIO(xlsx))
        ws = wb.active
        self.assertEqual(ws.cell(1, 1).value, 'Instructor')
        self.assertGreaterEqual(ws.max_row, 4)

    def test_recordatorios_masivos_y_novedades(self):
        with self.assertRaises(ValueError):
            enviar_recordatorios_masivos(self.admin, 'invalido', hoy=self.hoy)

        res_sofia = enviar_recordatorios_masivos(self.admin, 'sofia_desactualizado', hoy=self.hoy)
        self.assertEqual(res_sofia['fichas'], 1)
        # Repetir mismo día es idempotente
        res_sofia2 = enviar_recordatorios_masivos(self.admin, 'sofia_desactualizado', hoy=self.hoy)
        self.assertEqual(res_sofia2['notificados'], 0)

        res_llam = enviar_recordatorios_masivos(self.admin, 'llamado_pendiente', hoy=self.hoy)
        self.assertEqual(res_llam['fichas'], 1)

        res_sla = enviar_recordatorios_masivos(self.admin, 'entregas_fuera_sla', hoy=self.hoy)
        self.assertEqual(res_sla['fichas'], 1)

        # Bandeja de novedades respeta alcance
        self.assertEqual([n.id for n in listar_novedades_pendientes_alcance(self.coord)], [self.nov_a.id])
        self.assertEqual(len(listar_novedades_pendientes_alcance(self.coord, ver_todo=True)), 2)

        with self.assertRaises(LookupError):
            decidir_novedad_coordinacion(self.coord, 99999, 'autorizada')
        with self.assertRaises(PermissionError):
            decidir_novedad_coordinacion(self.coord, self.nov_b.id, 'autorizada')

        dec = decidir_novedad_coordinacion(self.coord, self.nov_a.id, 'autorizada', observacion='Aprobado')
        self.assertEqual(dec.estado, 'autorizada')
        with self.assertRaises(ErrorNovedad):
            decidir_novedad_coordinacion(self.coord, self.nov_a.id, 'negada')

    def test_mi_jornada_enriquecida(self):
        j_ops = construir_mi_jornada(self.ops, hoy=self.hoy)
        self.assertEqual(len(j_ops['llamados_pendientes']), 1)
        self.assertGreaterEqual(len(j_ops['pendientes_documentales']), 1)

        j_planta = construir_mi_jornada(self.planta, hoy=self.hoy)
        self.assertEqual(len(j_planta['llamados_pendientes']), 0)
        self.assertEqual(j_planta['entregas_fuera_sla'], 1)
        self.assertEqual(j_planta['justificaciones_pendientes'], 1)
        self.assertEqual(j_planta['planes_por_revisar'], 1)
        self.assertEqual(j_planta['novedades_pendientes'], 1)

    def test_rutas_fase2(self):
        self._entrar(self.planta)
        resp_auto = self.client.get('/instructor/mi-desempeno?anio=2027&mes=1')
        self.assertEqual(resp_auto.status_code, 200)
        self.assertIn('Autodiagnóstico docente', resp_auto.get_data(as_text=True))

        resp_j = self.client.get('/instructor/mi-jornada-hoy')
        self.assertEqual(resp_j.status_code, 200)
        self.assertIn('Mi desempeño', resp_j.get_data(as_text=True))

        self._entrar(self.coord)
        resp_tab = self.client.get('/coordinacion/?tab=docentes&anio=2027&mes=1')
        self.assertEqual(resp_tab.status_code, 200)
        self.assertIn('Cumplimiento docente integral', resp_tab.get_data(as_text=True))
        self.assertEqual(self.client.get('/coordinacion/torre-control?tab=docentes&anio=2027&mes=1').status_code, 200)

        resp_xls = self.client.get('/coordinacion/desempeno-docente/exportar.xlsx?anio=2027&mes=1')
        self.assertEqual(resp_xls.status_code, 200)
        self.assertIn('spreadsheetml', resp_xls.content_type)

        # Bloqueo recordar-lote si ver_todo=1 con alcance restringido
        self.assertEqual(
            self.client.post('/coordinacion/acciones/recordar-lote', data={'tipo': 'sofia_desactualizado', 'ver_todo': '1'}).status_code,
            403,
        )
        resp_lote = self.client.post(
            '/coordinacion/acciones/recordar-lote',
            data={'tipo': 'entregas_fuera_sla'},
            follow_redirects=True,
        )
        self.assertEqual(resp_lote.status_code, 200)

        resp_nov = self.client.get('/coordinacion/novedades')
        self.assertEqual(resp_nov.status_code, 200)
        self.assertIn('Bandeja de novedades', resp_nov.get_data(as_text=True))

        self.assertEqual(
            self.client.post(f'/coordinacion/novedades/{self.nov_b.id}/decidir', data={'estado': 'autorizada'}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post('/coordinacion/novedades/99999/decidir', data={'estado': 'autorizada'}).status_code,
            404,
        )
        resp_dec = self.client.post(
            f'/coordinacion/novedades/{self.nov_a.id}/decidir',
            data={'estado': 'negada', 'observacion': 'Falta soporte'},
            follow_redirects=True,
        )
        self.assertEqual(resp_dec.status_code, 200)
