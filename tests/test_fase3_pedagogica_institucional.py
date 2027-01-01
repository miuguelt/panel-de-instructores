"""Pruebas integrales de Fase 3: GFPI-F-147, SLA 2 días, bienestar cifrado, voceros, encuesta anónima, ENI y EPC."""

from __future__ import annotations

import unittest
from datetime import date, datetime, timedelta

from app import create_app, db
from app.models import Aprendiz, Entrega, EtapaProductiva, Ficha, Instructor, Tarea
from app.models.fase3_institucional import BienestarRegistro, EncuestaDocenteRespuesta
from app.services.fase3_bienestar import (
    cifrar_texto_bienestar,
    descifrar_texto_bienestar,
    registrar_caso_bienestar,
    registrar_vocero_ficha,
)
from app.services.fase3_institucional import (
    registrar_epc,
    registrar_plan_eni,
    registrar_respuesta_encuesta_docente,
    resumen_encuesta_docente,
)
from app.services.fase3_productiva import (
    calcular_alerta_vencimiento_productiva,
    registrar_bitacora_gfpi_f147,
    resumen_etapa_productiva_ficha,
    resumen_sla_revision_tareas,
)


class Fase3PedagogicaInstitucionalTest(unittest.TestCase):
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

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _seed_basico(self):
        inst = Instructor(
            nombre='Coordinadora Fase 3',
            correo='coord3@sena.edu.co',
            rol='coordinacion',
            activo=True,
        )
        inst.set_password('ClaveSegura123!')
        db.session.add(inst)
        db.session.flush()
        ficha = Ficha(
            codigo='3330001',
            nombre_programa='ADSO',
            modalidad='presencial',
            instructor_id=inst.id,
        )
        db.session.add(ficha)
        db.session.flush()
        aprendiz = Aprendiz(
            ficha_id=ficha.id,
            documento='1002003004',
            nombre='Ana Aprendiz',
            apellidos='Pérez',
            estado='EN_FORMACION',
        )
        db.session.add(aprendiz)
        db.session.commit()
        return inst, ficha, aprendiz

    def test_bitacoras_gfpi_f147_alertas_18_24_y_sla_tareas(self):
        inst, ficha, aprendiz = self._seed_basico()
        etapa = EtapaProductiva(
            aprendiz_id=aprendiz.id,
            ficha_id=ficha.id,
            alternativa='contrato_aprendizaje',
            fecha_fin_lectiva=date(2025, 1, 1),
            estado='en_curso',
        )
        db.session.add(etapa)
        db.session.commit()

        registrar_bitacora_gfpi_f147(etapa.id, 1, estado='aprobada', observacion='Revisada')
        registrar_bitacora_gfpi_f147(etapa.id, 2, estado='entregada')
        res = resumen_etapa_productiva_ficha(ficha.id, hoy=date(2026, 8, 1))
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]['aprobadas'], 1)
        self.assertEqual(res[0]['total_bitacoras'], 2)
        self.assertEqual(res[0]['alerta']['estado'], 'alerta_18m')
        self.assertEqual(
            calcular_alerta_vencimiento_productiva(date(2024, 1, 1), hoy=date(2026, 2, 1))['estado'],
            'vencida_24m',
        )

        tarea = Tarea(
            ficha_id=ficha.id,
            instructor_id=inst.id,
            titulo='Guía 1',
            competencia_codigo='220501092',
            rap_codigo='RAP-1',
            guia_gfpi_f135='GFPI-F-135-01',
            sla_revision_dias_habiles=2,
        )
        db.session.add(tarea)
        db.session.flush()
        entrega = Entrega(
            tarea_id=tarea.id,
            aprendiz_id=aprendiz.id,
            fecha_entrega=datetime(2026, 12, 1, 10, 0, 0),
            calificada=False,
        )
        db.session.add(entrega)
        db.session.commit()
        sla = resumen_sla_revision_tareas(ficha.id, hoy=date(2026, 12, 10))
        self.assertEqual(sla['pendientes'], 1)
        self.assertEqual(sla['fuera_sla'], 1)

    def test_bienestar_cifrado_voceros_eni_epc_y_encuesta_anonima(self):
        inst, ficha, aprendiz = self._seed_basico()

        texto_sensible = 'Remisión confidencial a apoyo psicosocial'
        token = cifrar_texto_bienestar(texto_sensible)
        self.assertNotIn(texto_sensible, token)
        self.assertEqual(descifrar_texto_bienestar(token), texto_sensible)

        reg = registrar_caso_bienestar(
            ficha.id, 'Apoyo psicosocial', texto_sensible, aprendiz_id=aprendiz.id, creado_por=inst.id
        )
        guardado = db.session.get(BienestarRegistro, reg.id)
        self.assertNotIn(texto_sensible, guardado.resumen_cifrado)

        vocero = registrar_vocero_ficha(ficha.id, aprendiz.id, 'vocero_titular', fecha_eleccion=date(2026, 2, 15))
        self.assertTrue(vocero.activo)

        _, nueva1 = registrar_respuesta_encuesta_docente(
            ficha_id=ficha.id,
            instructor_id=inst.id,
            periodo='2026-1',
            documento_aprendiz=aprendiz.documento,
            claridad=5,
            puntualidad=4,
            acompanamiento=5,
            comentario='Muy claro',
        )
        _, nueva2 = registrar_respuesta_encuesta_docente(
            ficha_id=ficha.id,
            instructor_id=inst.id,
            periodo='2026-1',
            documento_aprendiz=aprendiz.documento,
            claridad=1,
            puntualidad=1,
            acompanamiento=1,
        )
        self.assertTrue(nueva1)
        self.assertFalse(nueva2)
        self.assertEqual(EncuestaDocenteRespuesta.query.count(), 1)
        self.assertNotIn('aprendiz_id', [c.name for c in EncuestaDocenteRespuesta.__table__.columns])
        resumen = resumen_encuesta_docente('2026-1')
        self.assertEqual(resumen[0]['respuestas'], 1)
        self.assertEqual(resumen[0]['claridad'], 5.0)

        plan = registrar_plan_eni(
            instructor_id=inst.id,
            vigencia=2026,
            curso_titulo='Evaluación por competencias',
            horas_meta=40,
            horas_cumplidas=20,
            estado='en_curso',
        )
        self.assertEqual(plan.horas_cumplidas, 20)

        epc = registrar_epc(
            ficha_id=ficha.id,
            elemento='Extintor multipropósito',
            cantidad=2,
            estado='operativo',
            responsable='Líder SST',
            fecha_verificacion=date.today() - timedelta(days=5),
        )
        self.assertEqual(epc.cantidad, 2)

    def test_rutas_fase3_responden_200(self):
        inst, ficha, aprendiz = self._seed_basico()
        # Sin sesión de aprendiz redirige de forma segura.
        resp_anon = self.client.get('/aprendiz/encuesta-docente')
        self.assertEqual(resp_anon.status_code, 302)

        self.client.post('/logout')
        with self.client.session_transaction() as sess:
            sess['_user_id'] = str(inst.id)
            sess['_fresh'] = True
        for ruta in (
            '/coordinacion/bienestar-y-voceros',
            '/coordinacion/plan-eni',
            '/coordinacion/epc',
            '/coordinacion/encuesta-docente',
            f'/instructor/etapa-productiva/{ficha.id}/bitacoras',
        ):
            resp = self.client.get(ruta)
            self.assertEqual(resp.status_code, 200, f'Falló ruta {ruta}: {resp.status_code}')

        with self.client.session_transaction() as sess:
            sess['aprendiz_ficha_id'] = ficha.id
            sess['aprendiz_documento'] = aprendiz.documento
        resp_get = self.client.get('/aprendiz/encuesta-docente')
        self.assertEqual(resp_get.status_code, 200)
        resp_post = self.client.post('/aprendiz/encuesta-docente', data={
            'instructor_id': inst.id,
            'periodo': '2026-1',
            'claridad': 5,
            'puntualidad': 5,
            'acompanamiento': 4,
            'comentario': 'Muy buena explicación.',
        }, follow_redirects=True)
        self.assertEqual(resp_post.status_code, 200)
        self.assertEqual(EncuestaDocenteRespuesta.query.count(), 1)

    def test_exportaciones_xlsx_fase3(self):
        from io import BytesIO
        from openpyxl import load_workbook

        inst, ficha, aprendiz = self._seed_basico()
        registrar_plan_eni(instructor_id=inst.id, vigencia=2026, curso_titulo='Didáctica', horas_meta=40, horas_cumplidas=10)
        registrar_epc(ficha_id=ficha.id, elemento='Casco', cantidad=3, estado='operativo')
        registrar_respuesta_encuesta_docente(
            ficha_id=ficha.id, instructor_id=inst.id, periodo='2026-1',
            documento_aprendiz=aprendiz.documento, claridad=5, puntualidad=4, acompanamiento=5,
        )
        etapa = EtapaProductiva(aprendiz_id=aprendiz.id, ficha_id=ficha.id, alternativa='contrato_aprendizaje', estado='en_curso')
        db.session.add(etapa)
        db.session.commit()
        registrar_bitacora_gfpi_f147(etapa.id, 1, estado='aprobada')

        with self.client.session_transaction() as sess:
            sess['_user_id'] = str(inst.id)
            sess['_fresh'] = True

        for ruta, hoja_esperada in (
            ('/coordinacion/plan-eni/exportar.xlsx', 'Plan ENI GOR-F-012'),
            ('/coordinacion/epc/exportar.xlsx', 'Control EPC'),
            ('/coordinacion/encuesta-docente/exportar.xlsx?periodo=2026-1', 'Encuesta docente'),
            (f'/instructor/etapa-productiva/{ficha.id}/bitacoras/exportar.xlsx', 'Bitácoras GFPI-F-147'),
        ):
            resp = self.client.get(ruta)
            self.assertEqual(resp.status_code, 200, f'Falló descarga {ruta}')
            wb = load_workbook(BytesIO(resp.data))
            self.assertEqual(wb.active.title, hoja_esperada)
            self.assertGreaterEqual(wb.active.max_row, 2)

