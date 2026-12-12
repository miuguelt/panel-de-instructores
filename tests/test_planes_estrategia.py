"""Pruebas Tier 1 y Tier 2 para estrategia de planes abiertos, gráficos y debido proceso."""

import secrets
import unittest
from datetime import date, datetime, timedelta

from flask import g

from app import create_app, db
from app.models import Aprendiz, ConfiguracionAlertas, ConfiguracionAlertasComite, Ficha, Instructor, PlanMejoramiento
from app.services import debido_proceso as dp
from app.services.alertas_planes import crear_plan_mejoramiento
from app.services.estadisticas_fichas import calcular_estadisticas_fichas
from app.services.planes_estrategia import (
    construir_resumen_graficos_planes,
    diagnostico_debido_proceso_aprendiz,
    dias_restantes_plan,
    es_plan_abierto,
    esta_vencido_en_colombia,
    fecha_limite_calendario,
    normalizar_fecha_limite_colombia,
    obtener_planes_abiertos_instructor,
    subestado_operativo_plan,
)
from app.services.prioridad_fichas import resumen_global
from app.services.remisiones_comite import crear_borrador, radicar
from app.services.seguimiento_contadores import contadores_seguimiento


def _crear_app():
    return create_app({
        'TESTING': True,
        'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
        'SQLALCHEMY_ENGINE_OPTIONS': {},
        'WTF_CSRF_ENABLED': False,
        'RATELIMIT_ENABLED': False,
        'SECRET_KEY': secrets.token_hex(16),
    })


class PlanesEstrategiaPuraTest(unittest.TestCase):
    """Tier 1: clasificación operativa, vencimiento en hora Colombia y datos de gráficos."""

    def test_vencimiento_respeta_dia_completo_en_colombia(self):
        # Fecha límite 11 de diciembre de 2026 -> vence solo después de las 23:59:59 CO (04:59:59 UTC del 12).
        limite_utc = normalizar_fecha_limite_colombia(date(2026, 12, 11))
        plan = PlanMejoramiento(
            aprendiz_id=1, ficha_id=1, actividades='Entrega',
            fecha_creacion=datetime(2026, 12, 1, 15, 0),
            fecha_limite=limite_utc,
            estado='pendiente',
        )
        # 2026-12-12 03:00 UTC = 2026-12-11 22:00 Colombia (aún vigente).
        self.assertFalse(esta_vencido_en_colombia(plan, ahora=datetime(2026, 12, 12, 3, 0, 0)))
        # 2026-12-12 05:05 UTC = 2026-12-12 00:05 Colombia (ya venció).
        self.assertTrue(esta_vencido_en_colombia(plan, ahora=datetime(2026, 12, 12, 5, 5, 0)))

        # Legado guardado a las 00:00:00 tampoco debe vencer antes de medianoche en Colombia.
        plan_legado = PlanMejoramiento(
            aprendiz_id=1, ficha_id=1, actividades='Legado',
            fecha_creacion=datetime(2026, 12, 1, 15, 0),
            fecha_limite=datetime(2026, 12, 11, 0, 0, 0),
            estado='pendiente',
        )
        self.assertFalse(esta_vencido_en_colombia(plan_legado, ahora=datetime(2026, 12, 12, 3, 0, 0)))
        self.assertTrue(esta_vencido_en_colombia(plan_legado, ahora=datetime(2026, 12, 12, 5, 5, 0)))

        # Borde nulo y tipo date puro
        self.assertIsNone(normalizar_fecha_limite_colombia(None))
        self.assertIsNone(fecha_limite_calendario(None))
        self.assertEqual(fecha_limite_calendario(date(2026, 12, 11)), date(2026, 12, 11))
        self.assertEqual(fecha_limite_calendario(datetime(2026, 12, 11, 0, 0, 0)), date(2026, 12, 11))
        self.assertFalse(esta_vencido_en_colombia(None))
        self.assertIsNone(dias_restantes_plan(PlanMejoramiento(aprendiz_id=1, ficha_id=1, actividades='x')))

    def test_subestados_y_graficos(self):
        hoy = date(2026, 12, 11)
        creacion = datetime(2026, 12, 1, 15, 0)
        planes = [
            PlanMejoramiento(
                aprendiz_id=1, ficha_id=1, actividades='A', tipo='academico',
                fecha_creacion=creacion, fecha_limite=normalizar_fecha_limite_colombia(date(2026, 12, 15)),
                estado='pendiente', evidencia_url='a.pdf',
                llamados_vinculados_json=[{'id': 1}, {'id': 2}], acuse_aprendiz_en=creacion,
            ),
            PlanMejoramiento(
                aprendiz_id=2, ficha_id=1, actividades='B', tipo='disciplinario',
                fecha_creacion=creacion, fecha_limite=normalizar_fecha_limite_colombia(date(2026, 12, 13)),
                estado='pendiente', motivo_excepcion_llamados='Conciliación directa',
            ),
            PlanMejoramiento(
                aprendiz_id=3, ficha_id=1, actividades='C', tipo='academico',
                fecha_creacion=creacion, fecha_limite=normalizar_fecha_limite_colombia(date(2026, 12, 20)),
                estado='pendiente',
            ),
            PlanMejoramiento(
                aprendiz_id=4, ficha_id=1, actividades='D', tipo='academico',
                fecha_creacion=creacion, fecha_limite=normalizar_fecha_limite_colombia(date(2026, 12, 18)),
                estado='requiere_ajustes',
            ),
            PlanMejoramiento(
                aprendiz_id=5, ficha_id=1, actividades='E', tipo='academico',
                fecha_creacion=creacion, fecha_limite=normalizar_fecha_limite_colombia(date(2026, 12, 9)),
                estado='vencido',
            ),
            PlanMejoramiento(
                aprendiz_id=6, ficha_id=1, actividades='F', tipo='academico',
                fecha_creacion=creacion, fecha_limite=normalizar_fecha_limite_colombia(date(2026, 12, 9)),
                estado='vencido', remision_id=99,
            ),
            PlanMejoramiento(
                aprendiz_id=7, ficha_id=1, actividades='G', tipo='academico',
                fecha_creacion=creacion, fecha_limite=normalizar_fecha_limite_colombia(date(2026, 12, 15)),
                estado='cumplido',
            ),
            PlanMejoramiento(
                aprendiz_id=8, ficha_id=1, actividades='H', tipo='academico',
                fecha_creacion=creacion, fecha_limite=normalizar_fecha_limite_colombia(date(2026, 12, 15)),
                estado='anulado', anulado_en=creacion,
            ),
            PlanMejoramiento(
                aprendiz_id=9, ficha_id=1, actividades='Sin limite', tipo='academico',
                fecha_creacion=creacion, fecha_limite=None,
                estado='pendiente',
            ),
        ]
        self.assertEqual([subestado_operativo_plan(p, hoy_co=hoy) for p in planes], [
            'por_revisar', 'por_vencer', 'en_curso', 'requiere_ajustes',
            'vencido_sin_remitir', 'vencido_remitido', 'cumplido', 'anulado', 'en_curso',
        ])
        self.assertEqual([es_plan_abierto(p) for p in planes], [True, True, True, True, True, False, False, False, True])

        res = construir_resumen_graficos_planes(planes, hoy_co=hoy)
        self.assertEqual(res['abiertos'], 6)
        self.assertEqual(res['urgentes'], 3)
        self.assertEqual(res['total_vigentes'], 8)
        self.assertEqual(res['por_tipo'], {'academico': 7, 'disciplinario': 1})
        self.assertTrue(res['charts_json']['disponible'])
        self.assertEqual(sum(res['charts_json']['estados']['valores']), 9)


class PlanesEstrategiaIntegracionTest(unittest.TestCase):
    """Tier 2: rutas, base de datos, debido proceso académico/disciplinario y estadísticas."""

    def setUp(self):
        self.app = _crear_app()
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()

        self.instructor = Instructor(nombre='Instructor Uno', correo='uno@sena.edu.co', rol='instructor')
        self.instructor.set_password('clave-segura')
        self.ajeno = Instructor(nombre='Instructor Ajeno', correo='ajeno@sena.edu.co', rol='instructor')
        self.ajeno.set_password('clave-segura')
        db.session.add_all([self.instructor, self.ajeno])
        db.session.flush()

        hoy = date.today()
        self.ficha = Ficha(
            codigo='290001', codigo_ficha='290001', nombre_programa='ADSO',
            instructor_id=self.instructor.id,
            fecha_inicio=hoy - timedelta(days=90),
            fecha_fin=hoy + timedelta(days=360),
        )
        self.ficha_ajena = Ficha(
            codigo='290002', codigo_ficha='290002', nombre_programa='Cocina',
            instructor_id=self.ajeno.id,
            fecha_inicio=hoy - timedelta(days=90),
            fecha_fin=hoy + timedelta(days=360),
        )
        db.session.add_all([self.ficha, self.ficha_ajena])
        db.session.flush()
        for f in (self.ficha, self.ficha_ajena):
            db.session.add_all([ConfiguracionAlertas(ficha_id=f.id), ConfiguracionAlertasComite(ficha_id=f.id)])

        self.aprendiz = Aprendiz(documento='1001', nombre='Camila', apellidos='Pérez', ficha_id=self.ficha.id)
        self.aprendiz_ajeno = Aprendiz(documento='2001', nombre='Pedro', apellidos='Gómez', ficha_id=self.ficha_ajena.id)
        db.session.add_all([self.aprendiz, self.aprendiz_ajeno])
        db.session.commit()
        self.cliente = self.app.test_client()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _login_instructor(self, usuario):
        g.pop('_login_user', None)
        with self.cliente.session_transaction() as sesion:
            sesion['_user_id'] = str(usuario.id)
            sesion['_fresh'] = True

    def _login_aprendiz(self, ficha, aprendiz):
        with self.cliente.session_transaction() as sesion:
            sesion['aprendiz_documento'] = aprendiz.documento
            sesion['aprendiz_ficha_id'] = ficha.id

    def test_diagnostico_y_creacion_disciplinaria_presencial_y_acuse(self):
        self._login_instructor(self.instructor)
        resp_diag = self.cliente.get(
            f'/instructor/fichas/{self.ficha.id}/planes-mejoramiento/diagnostico',
            query_string={'aprendiz_id': self.aprendiz.id, 'tipo': 'disciplinario'},
        )
        self.assertEqual(resp_diag.status_code, 200)
        datos_diag = resp_diag.get_json()
        self.assertEqual(datos_diag['semaforo'], 'requiere_motivo')
        self.assertTrue(datos_diag['requiere_motivo_excepcion'])

        dp.registrar_llamado(self.aprendiz, self.ficha, 'disciplinario', 'Llegadas tarde.', instructor_id=self.instructor.id)
        dp.registrar_llamado(
            self.aprendiz, self.ficha, 'disciplinario', 'Reincidencia en horario.',
            instructor_id=self.instructor.id, orientaciones='Compromiso escrito de puntualidad.',
        )
        resp_diag_ok = self.cliente.get(
            f'/instructor/fichas/{self.ficha.id}/planes-mejoramiento/diagnostico',
            query_string={'aprendiz_id': self.aprendiz.id, 'tipo': 'disciplinario'},
        )
        self.assertEqual(resp_diag_ok.get_json()['semaforo'], 'completo')

        limite = (date.today() + timedelta(days=10)).isoformat()
        resp_crear = self.cliente.post(
            f'/instructor/fichas/{self.ficha.id}/planes-mejoramiento',
            data={
                'aprendiz_id': self.aprendiz.id,
                'tipo': 'disciplinario',
                'modalidad_cierre': 'presencial',
                'fecha_limite': limite,
                'actividades': 'Asistir puntualmente durante 10 sesiones.',
                'criterios_evaluacion': 'Cero tardanzas injustificadas en el registro.',
            },
        )
        self.assertEqual(resp_crear.status_code, 302)
        plan = PlanMejoramiento.query.one()
        self.assertEqual(plan.tipo, 'disciplinario')
        self.assertEqual(plan.modalidad_cierre, 'presencial')
        self.assertEqual(len(plan.llamados_vinculados_json), 2)

        # Aprendiz confirma lectura y deja observación de concertación.
        self._login_aprendiz(self.ficha, self.aprendiz)
        resp_acuse = self.cliente.post(
            f'/aprendiz/{self.ficha.id}/planes/{plan.id}/acuse',
            data={'observacion_concertacion': 'Comprendo el compromiso y llegaré antes de las 7:00 a. m.'},
        )
        self.assertEqual(resp_acuse.status_code, 302)
        db.session.refresh(plan)
        self.assertIsNotNone(plan.acuse_aprendiz_en)
        self.assertIn('7:00', plan.observacion_concertacion_aprendiz)

        # Cierre presencial sin observación se rechaza; con observación sí cierra sin archivo adjunto.
        self._login_instructor(self.instructor)
        self.cliente.post(f'/instructor/fichas/{self.ficha.id}/planes/{plan.id}/cumplir', data={})
        db.session.refresh(plan)
        self.assertEqual(plan.estado, 'pendiente')

        self.cliente.post(
            f'/instructor/fichas/{self.ficha.id}/planes/{plan.id}/cumplir',
            data={'observaciones_instructor': 'Verificada puntualidad completa durante las 10 sesiones.'},
        )
        db.session.refresh(plan)
        self.assertEqual(plan.estado, 'cumplido')

    def test_bandeja_global_planes_abiertos_contadores_y_remision_vinculada(self):
        plan_abierto = crear_plan_mejoramiento(
            self.aprendiz.id, self.ficha.id, self.instructor.id,
            'Entregar taller de normalización.',
            fecha_limite=date.today() + timedelta(days=5),
            motivo_excepcion_llamados='Acuerdo directo con el aprendiz.',
            exigir_motivo=True,
        )
        plan_ajustes = PlanMejoramiento(
            aprendiz_id=self.aprendiz.id, ficha_id=self.ficha.id,
            actividades='Corregir consulta SQL.',
            fecha_creacion=datetime.utcnow() - timedelta(days=3),
            fecha_limite=normalizar_fecha_limite_colombia(date.today() + timedelta(days=4)),
            estado='requiere_ajustes', creado_por=self.instructor.id,
        )
        plan_ajeno = crear_plan_mejoramiento(
            self.aprendiz_ajeno.id, self.ficha_ajena.id, self.ajeno.id,
            'Plan de otra ficha.',
            fecha_limite=date.today() + timedelta(days=5),
            motivo_excepcion_llamados='Acuerdo ajeno.',
            exigir_motivo=True,
        )
        plan_vencido = PlanMejoramiento(
            aprendiz_id=self.aprendiz.id, ficha_id=self.ficha.id,
            actividades='Sustentación vencida.',
            fecha_creacion=datetime.utcnow() - timedelta(days=12),
            fecha_limite=datetime.utcnow() - timedelta(days=2),
            estado='vencido', creado_por=self.instructor.id,
        )
        db.session.add_all([plan_ajustes, plan_vencido])
        db.session.commit()

        # Contadores de fichas y seguimiento deben coincidir (3 planes abiertos en self.ficha).
        _, extra = calcular_estadisticas_fichas([self.ficha], {self.ficha.id: {'porcentaje': 50}})
        self.assertEqual(extra[self.ficha.id]['planes_pendientes'], 3)
        self.assertEqual(contadores_seguimiento(self.ficha.id)['planes'], 3)
        global_res = resumen_global([self.ficha], {self.ficha.id: {'fase': 'lectiva'}}, extra)
        self.assertEqual(global_res['planes_abiertos'], 3)

        self._login_instructor(self.instructor)
        resp_global = self.cliente.get('/instructor/planes-mejoramiento')
        self.assertEqual(resp_global.status_code, 200)
        html = resp_global.get_data(as_text=True)
        self.assertIn('Entregar taller de normalización.', html)
        self.assertIn('Corregir consulta SQL.', html)
        self.assertNotIn('Plan de otra ficha.', html)
        self.assertIn('planes-charts-data', html)

        # Al radicar una remisión a comité, el plan vencido queda vinculado y sale de "abiertos".
        remision = create_remision = crear_borrador(
            self.ficha, self.aprendiz, self.instructor.id,
            [{'clave': 'plan_incumplido', 'titulo': 'Plan incumplido', 'tipo_falta': 'academica',
              'calificacion_sugerida': 'leve', 'resumen': 'Plan vencido', 'evidencia': {}, 'fundamentos': []}],
            relato='El aprendiz no cumplió con el plan de mejoramiento dentro del término de los veinte días calendario.',
        )
        radicar(create_remision, self.instructor.id)
        db.session.commit()
        db.session.refresh(plan_vencido)
        self.assertEqual(plan_vencido.remision_id, remision.id)
        self.assertFalse(es_plan_abierto(plan_vencido))
        self.assertEqual(contadores_seguimiento(self.ficha.id)['planes'], 2)
        self.assertIsNotNone(plan_abierto.id)
        self.assertIsNotNone(plan_ajeno.id)

        # Lista vacía en bandeja global no falla
        self.assertEqual(obtener_planes_abiertos_instructor([])['abiertos'], [])

        # Diagnóstico académico por fase cuando se alcanza el tope reglamentario (2 en fase)
        dp.registrar_llamado(
            self.aprendiz, self.ficha, 'academico', 'Falla 1',
            instructor_id=self.instructor.id, fase='analisis',
        )
        dp.registrar_llamado(
            self.aprendiz, self.ficha, 'academico', 'Falla 2',
            instructor_id=self.instructor.id, fase='analisis', orientaciones='Repasar.',
        )
        for _ in range(2):
            crear_plan_mejoramiento(
                self.aprendiz.id, self.ficha.id, self.instructor.id,
                'Plan fase análisis.', fecha_limite=date.today() + timedelta(days=5),
                fase='analisis', tipo='academico',
            )
        diag_tope = diagnostico_debido_proceso_aprendiz(
            self.ficha, self.aprendiz.id, tipo='academico', fase='analisis',
        )
        self.assertEqual(diag_tope['semaforo'], 'tope_alcanzado')
        self.assertTrue(diag_tope['tope_alcanzado'])

        # Diagnóstico académico sin fase específica y plan cumplido ignorado en bandeja global
        diag_sin_fase = diagnostico_debido_proceso_aprendiz(
            self.ficha, self.aprendiz.id, tipo='academico', fase=None,
        )
        self.assertEqual(diag_sin_fase['semaforo'], 'tope_alcanzado')
        plan_cerrado = PlanMejoramiento(
            aprendiz_id=self.aprendiz.id, ficha_id=self.ficha.id,
            actividades='Ya cumplido.', estado='cumplido', creado_por=self.instructor.id,
        )
        db.session.add(plan_cerrado)
        db.session.commit()
        abiertos_ficha = obtener_planes_abiertos_instructor([self.ficha])['abiertos']
        self.assertTrue(all(item['plan'].id != plan_cerrado.id for item in abiertos_ficha))
        self.assertFalse(plan_cerrado.esta_abierto)
        self.assertTrue(PlanMejoramiento(estado='pendiente').esta_abierto)
        self.assertTrue(PlanMejoramiento(estado='requiere_ajustes').esta_abierto)
        self.assertTrue(PlanMejoramiento(estado='vencido', remision_id=None).esta_abierto)
        self.assertFalse(PlanMejoramiento(estado='vencido', remision_id=9).esta_abierto)
