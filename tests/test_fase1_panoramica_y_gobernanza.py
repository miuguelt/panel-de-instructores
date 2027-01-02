"""Pruebas de Fase 1: gobernanza N:M, rol Subdirección y Torre Panorámica v2."""

from __future__ import annotations

import importlib.util
import os
import unittest
from datetime import date, datetime, timedelta

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text

from app import create_app, db
from app.models.acta import ActaFicha, ESTADO_ACTA_APROBADA
from app.models.alertas import Alerta
from app.models.ambiente import Ambiente
from app.models.aprendiz import Aprendiz
from app.models.archivo_ficha import (
    ArchivoFichaVersion,
    TIPO_PLANEACION,
    TIPO_PROGRAMA,
    TIPO_REPORTE_JUICIOS,
)
from app.models.coordinacion_alcance import CoordinadorAlcance
from app.models.equipo import EquipoEjecutor
from app.models.fase3_institucional import BitacoraProductiva, EpcRegistro, VoceroFicha
from app.models.ficha import Ficha
from app.models.instructor import Instructor, VINCULACION_CONTRATISTA, VINCULACION_PLANTA
from app.models.juicio import JuicioEvaluativo
from app.models.novedades import EtapaProductiva
from app.models.tarea import Entrega, Tarea
from app.services.permisos import (
    alcance_coordinador,
    es_solo_lectura_ficha,
    fichas_en_alcance,
    puede_gestionar_ficha,
    puede_ver_torre_control,
    torre_control_required,
)
from app.services.programacion_cohesion import _es_excepcion_admin_valida
from app.services.torre_control import construir_torre_control
from app.services.torre_panoramica import (
    construir_cumplimiento_documental,
    construir_opciones_filtros,
    construir_panorama_productiva_tyt,
    construir_salud_academica,
    parsear_filtros_torre,
)


class Fase1PanoramicaGobernanzaTest(unittest.TestCase):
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

        self.eq_sis = EquipoEjecutor(nombre='Sistemas', activo=True)
        self.eq_agro = EquipoEjecutor(nombre='Agropecuaria', activo=True)
        db.session.add_all([self.eq_sis, self.eq_agro])
        db.session.flush()

        self.admin = self._mk_inst('Admin Centro', 'adm@sena.edu.co', 'admin')
        self.sub = self._mk_inst('Sub Directora', 'sub@sena.edu.co', 'subdireccion')
        self.coord_libre = self._mk_inst('Coord Libre', 'cl@sena.edu.co', 'coordinacion')
        self.coord_sis = self._mk_inst('Coord Sistemas', 'cs@sena.edu.co', 'coordinacion')
        self.lider_sis = self._mk_inst('Líder Sistemas', 'ls@sena.edu.co', 'colaborador', self.eq_sis.id)
        self.inst_sis = self._mk_inst('Doc Sistemas', 'ds@sena.edu.co', 'colaborador', self.eq_sis.id, VINCULACION_PLANTA)
        self.inst_agro = self._mk_inst('Doc Agro', 'da@sena.edu.co', 'colaborador', self.eq_agro.id, VINCULACION_CONTRATISTA)
        self.eq_sis.lider_id = self.lider_sis.id

        db.session.add(CoordinadorAlcance(instructor_id=self.coord_sis.id, equipo_id=self.eq_sis.id))

        self.amb_velez = Ambiente(nombre='Sala 1', codigo='S1', sede='Vélez', tipo='sala_sistemas', estado='disponible')
        self.amb_barbosa = Ambiente(nombre='Lab 2', codigo='L2', sede='Barbosa', tipo='laboratorio', estado='mantenimiento')
        db.session.add_all([self.amb_velez, self.amb_barbosa])
        db.session.flush()

        hoy = date(2027, 1, 2)
        self.hoy = hoy
        self.f_sis = Ficha(
            codigo='3100100', nombre_programa='Análisis y Desarrollo de Software',
            nivel_formacion='tecnologo', modalidad='presencial', estrategia='regular',
            instructor_id=self.inst_sis.id, equipo_id=self.eq_sis.id, ambiente_id=self.amb_velez.id,
            fecha_inicio=hoy - timedelta(days=360), fecha_fin=hoy + timedelta(days=200),
            duracion_productiva_meses=6,
        )
        self.f_agro = Ficha(
            codigo='3100200', nombre_programa='Técnico Agropecuario',
            nivel_formacion='tecnico', modalidad='virtual', estrategia='campesena',
            instructor_id=self.inst_agro.id, equipo_id=self.eq_agro.id, ambiente_id=self.amb_barbosa.id,
            fecha_inicio=hoy - timedelta(days=100), fecha_fin=hoy + timedelta(days=250),
            duracion_productiva_meses=6,
        )
        db.session.add_all([self.f_sis, self.f_agro])
        db.session.flush()

        # Aprendices y juicios en ficha Sistemas
        self.ap1 = Aprendiz(documento='1001', nombre='Ana', apellidos='Uno', ficha_id=self.f_sis.id, estado='EN_FORMACION')
        self.ap2 = Aprendiz(documento='1002', nombre='Luis', apellidos='Dos', ficha_id=self.f_sis.id, estado='DESERCION')
        self.ap3 = Aprendiz(documento='1003', nombre='Sol', apellidos='Tres', ficha_id=self.f_sis.id, estado='APLAZADO')
        self.ap4 = Aprendiz(documento='1004', nombre='Mar', apellidos='Cuatro', ficha_id=self.f_sis.id, estado='TRASLADADO')
        self.ap_agro = Aprendiz(documento='2001', nombre='Paz', apellidos='Agro', ficha_id=self.f_agro.id, estado='EN_FORMACION')
        db.session.add_all([self.ap1, self.ap2, self.ap3, self.ap4, self.ap_agro])
        db.session.flush()

        db.session.add(JuicioEvaluativo(
            ficha_id=self.f_sis.id, aprendiz_id=self.ap1.id,
            competencia='220501092 - Especificar', resultado_aprendizaje='RAP 1', juicio='APROBADO',
        ))
        db.session.add(JuicioEvaluativo(
            ficha_id=self.f_sis.id, aprendiz_id=self.ap1.id,
            competencia='220501092 - Especificar', resultado_aprendizaje='RAP 2', juicio='POR EVALUAR',
        ))
        db.session.add(Alerta(
            ficha_id=self.f_sis.id, aprendiz_id=self.ap1.id,
            nivel='roja', titulo='Riesgo', mensaje='Faltas', estado='activa',
        ))
        tarea = Tarea(
            ficha_id=self.f_sis.id, instructor_id=self.inst_sis.id,
            titulo='Evidencia 1', descripcion='Desc', sla_revision_dias_habiles=2,
        )
        db.session.add(tarea)
        db.session.flush()
        db.session.add(Entrega(
            tarea_id=tarea.id, aprendiz_id=self.ap1.id,
            fecha_entrega=datetime(2026, 12, 20, 10, 0), calificada=False, estado_revision='pendiente',
        ))

        # Documentos de ficha Sistemas (completa los 6 ítems)
        for tipo in (TIPO_REPORTE_JUICIOS, TIPO_PROGRAMA, TIPO_PLANEACION):
            db.session.add(ArchivoFichaVersion(
                ficha_id=self.f_sis.id, instructor_id=self.inst_sis.id, tipo=tipo,
                version=1, nombre_archivo=f'{tipo}.pdf', ruta_archivo=f'{tipo}.pdf',
                estado='procesado', creado_en=datetime(2027, 1, 1, 12, 0),
            ))
        db.session.add(ActaFicha(
            ficha_id=self.f_sis.id, creado_por_id=self.inst_sis.id, tipo='avance',
            estado=ESTADO_ACTA_APROBADA, es_vigente=True, numero_acta='001',
            titulo_reunion='Avance', fecha_reunion=hoy - timedelta(days=10),
        ))
        db.session.add(VoceroFicha(ficha_id=self.f_sis.id, aprendiz_id=self.ap1.id, rol='vocero_titular', activo=True))
        db.session.add(EpcRegistro(ficha_id=self.f_sis.id, elemento='Extintor', cantidad=1, estado='operativo'))

        # Etapa productiva con alerta 18+ meses y bitácora aprobada
        etapa = EtapaProductiva(
            aprendiz_id=self.ap1.id, ficha_id=self.f_sis.id, alternativa='contrato_aprendizaje',
            planeacion_avalada=True, fecha_fin_lectiva=hoy - timedelta(days=600),
        )
        db.session.add(etapa)
        db.session.flush()
        db.session.add(BitacoraProductiva(etapa_id=etapa.id, numero=1, estado='aprobada', fecha_entrega=hoy))

        etapa2 = EtapaProductiva(
            aprendiz_id=self.ap_agro.id, ficha_id=self.f_agro.id, alternativa='pasantia',
            planeacion_avalada=False, fecha_fin_lectiva=hoy - timedelta(days=800),
        )
        db.session.add(etapa2)
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _mk_inst(self, nombre, correo, rol, equipo_id=None, vinculacion=None):
        inst = Instructor(
            nombre=nombre, correo=correo, rol=rol, equipo_id=equipo_id,
            tipo_vinculacion=vinculacion, activo=True, perfil_completo=True,
        )
        inst.set_password('Clave123!')
        db.session.add(inst)
        db.session.flush()
        return inst

    def _entrar(self, usuario):
        with self.client.session_transaction() as sess:
            sess['_user_id'] = f'{usuario.id}:1'
            sess['_fresh'] = True

    def test_rol_subdireccion_y_alcances_coordinador(self):
        self.assertTrue(self.sub.es_subdireccion)
        self.assertTrue(self.sub.es_coordinacion)
        self.assertTrue(self.sub.puede_autorizar_excepciones_horas)
        self.assertFalse(self.coord_libre.puede_autorizar_excepciones_horas)
        self.assertTrue(_es_excepcion_admin_valida(self.sub, {'excepcion_horas': True, 'motivo_excepcion_horas': 'Autorizado por subdirección'}))
        self.assertFalse(_es_excepcion_admin_valida(self.coord_libre, {'excepcion_horas': True, 'motivo_excepcion_horas': 'Motivo largo suficiente'}))

        self.assertTrue(es_solo_lectura_ficha(self.f_sis, self.sub))
        self.assertTrue(puede_ver_torre_control(self.lider_sis))
        self.assertFalse(puede_ver_torre_control(self.inst_sis))
        self.assertFalse(puede_ver_torre_control(None))
        self.assertTrue(alcance_coordinador(None)['restringido'])
        self.assertFalse(alcance_coordinador(self.sub)['restringido'])
        self.assertFalse(alcance_coordinador(self.coord_libre)['restringido'])
        self.assertTrue(alcance_coordinador(self.coord_sis)['restringido'])
        self.assertTrue(alcance_coordinador(self.lider_sis)['es_lider_solo'])

        # repr de CoordinadorAlcance
        reg = CoordinadorAlcance.query.first()
        self.assertIn('equipo=', repr(reg))
        reg_sede = CoordinadorAlcance(instructor_id=self.coord_sis.id, sede='Vélez')
        self.assertIn('sede=Vélez', repr(reg_sede))

        self.assertEqual(len(fichas_en_alcance(self.coord_libre)), 2)
        self.assertEqual([f.codigo for f in fichas_en_alcance(self.coord_sis)], ['3100100'])
        self.assertEqual(len(fichas_en_alcance(self.coord_sis, ver_todo=True)), 2)
        # Líder nunca expande aunque ver_todo=True
        self.assertEqual([f.codigo for f in fichas_en_alcance(self.lider_sis, ver_todo=True)], ['3100100'])

        # Decorador torre_control_required directo (anónimo, instructor y líder)
        protegida = torre_control_required(lambda: 'ok')
        with self.app.test_request_context('/coordinacion/torre-control', method='GET'):
            resp_anon = protegida()
            self.assertEqual(resp_anon.status_code, 302)
        with self.app.test_request_context('/coordinacion/torre-control', method='GET'):
            from flask_login import login_user
            from werkzeug.exceptions import Forbidden
            login_user(self.inst_sis)
            with self.assertRaises(Forbidden):
                protegida()
        with self.app.test_request_context('/coordinacion/torre-control', method='GET'):
            from flask_login import login_user
            login_user(self.lider_sis)
            self.assertEqual(protegida(), 'ok')

        # Subdirección tiene solo lectura HTTP sobre ficha ajena
        self._entrar(self.sub)
        with self.app.test_request_context(f'/instructor/fichas/{self.f_sis.id}/aprendices', method='GET'):
            from flask_login import login_user
            login_user(self.sub)
            self.assertTrue(puede_gestionar_ficha(self.f_sis))

    def test_admin_actualiza_alcance_y_perfil(self):
        self._entrar(self.coord_libre)
        resp_forb = self.client.post(f'/admin/instructores/{self.coord_sis.id}/alcance', data={'sedes': ['Barbosa']})
        self.assertEqual(resp_forb.status_code, 403)

        self._entrar(self.sub)
        resp_perfil = self.client.get(f'/admin/instructores/{self.coord_sis.id}')
        self.assertEqual(resp_perfil.status_code, 200)
        self.assertIn('Alcance de coordinación', resp_perfil.get_data(as_text=True))

        resp = self.client.post(
            f'/admin/instructores/{self.coord_sis.id}/alcance',
            data={'equipo_ids': [str(self.eq_agro.id)], 'sedes': ['Vélez']},
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)
        codigos = sorted(f.codigo for f in fichas_en_alcance(self.coord_sis))
        self.assertEqual(codigos, ['3100100', '3100200'])

        # Limpiar alcance vuelve a ver todo
        self.client.post(f'/admin/instructores/{self.coord_sis.id}/alcance', data={}, follow_redirects=True)
        self.assertFalse(alcance_coordinador(self.coord_sis)['restringido'])

    def test_servicios_panoramicos_y_filtros(self):
        filtros = parsear_filtros_torre({
            'tab': 'invalida', 'equipo_id': str(self.eq_sis.id),
            'sede': 'Vélez', 'estrategia': 'regular', 'ver_todo': '1', 'q': '3100',
        })
        self.assertEqual(filtros['tab'], 'operacion')
        self.assertEqual(filtros['equipo_id'], self.eq_sis.id)

        opciones = construir_opciones_filtros([self.f_sis, self.f_agro])
        self.assertEqual(len(opciones['equipos']), 2)
        self.assertEqual(opciones['sedes'], ['Barbosa', 'Vélez'])

        self.assertEqual(len(fichas_en_alcance(self.admin, filtros={'equipo_id': self.eq_agro.id})), 1)
        self.assertEqual(len(fichas_en_alcance(self.admin, filtros={'sede': 'Barbosa'})), 1)
        self.assertEqual(len(fichas_en_alcance(self.admin, filtros={'programa': 'Técnico Agropecuario'})), 1)
        self.assertEqual(len(fichas_en_alcance(self.admin, filtros={'nivel': 'tecnico'})), 1)
        self.assertEqual(len(fichas_en_alcance(self.admin, filtros={'modalidad': 'virtual'})), 1)
        self.assertEqual(len(fichas_en_alcance(self.admin, filtros={'estrategia': 'campesena'})), 1)
        self.assertEqual(len(fichas_en_alcance(self.admin, filtros={'q': '3100200'})), 1)

        # Salud académica: 1 baja, 1 aplazado, 1 trasladado, 1 activo de 4 matriculados -> bajas 25%, retención 66.7%
        salud = construir_salud_academica([self.f_sis, self.f_agro], hoy=self.hoy)
        fila_sis = next(r for r in salud['filas'] if r['ficha'].id == self.f_sis.id)
        self.assertEqual(fila_sis['bajas'], 1)
        self.assertEqual(fila_sis['aplazados'], 1)
        self.assertEqual(fila_sis['trasladados'], 1)
        self.assertEqual(fila_sis['tasa_desercion'], 25.0)
        self.assertEqual(fila_sis['tasa_retencion'], 66.7)
        self.assertEqual(fila_sis['semaforo'], 'rojo')
        self.assertEqual(fila_sis['fuera_sla'], 1)
        self.assertEqual(construir_salud_academica([], hoy=self.hoy)['resumen']['total_fichas'], 0)
        self.assertEqual(len(construir_salud_academica([self.f_sis], hoy=self.hoy, semaforo_filtro='verde')['filas']), 0)

        # Productiva y TyT
        prod = construir_panorama_productiva_tyt([self.f_sis, self.f_agro], hoy=self.hoy)
        self.assertEqual(prod['resumen_productiva']['alertas_18m'], 1)
        self.assertEqual(prod['resumen_productiva']['vencidas_24m'], 1)
        self.assertEqual(prod['resumen_productiva']['bitacoras_aprobadas'], 1)
        self.assertEqual(len(prod['proximas_lectiva']), 2)
        ventanas = {item['ficha'].codigo: item['ventana'] for item in prod['proximas_lectiva']}
        self.assertEqual(ventanas['3100100'], '30 días')
        self.assertEqual(ventanas['3100200'], '90 días')
        self.assertEqual(construir_panorama_productiva_tyt([], hoy=self.hoy)['resumen_productiva']['total_etapas'], 0)

        # Documental: Sistemas presencial tiene 6/6, Agro virtual tiene 0/5 (EPC no aplica)
        doc = construir_cumplimiento_documental([self.f_sis, self.f_agro], hoy=self.hoy)
        f_sis_doc = next(r for r in doc['filas'] if r['ficha'].id == self.f_sis.id)
        f_agro_doc = next(r for r in doc['filas'] if r['ficha'].id == self.f_agro.id)
        self.assertEqual((f_sis_doc['cumplidos'], f_sis_doc['total']), (6, 6))
        self.assertEqual((f_agro_doc['cumplidos'], f_agro_doc['total']), (0, 5))
        self.assertFalse(f_agro_doc['aplica_epc'])
        self.assertEqual(construir_cumplimiento_documental([], hoy=self.hoy)['resumen']['total_fichas'], 0)

        # Torre control con y sin usuario
        tc_sis = construir_torre_control(hoy=self.hoy, usuario=self.coord_sis)
        self.assertEqual(tc_sis['capa_ejecutiva']['fichas_activas'], 1)
        tc_all = construir_torre_control(hoy=self.hoy)
        self.assertEqual(tc_all['capa_ejecutiva']['fichas_activas'], 2)

    def test_rutas_panoramicas_y_acceso_lider(self):
        # Líder NO entra a /coordinacion/ pero SÍ a /coordinacion/torre-control filtrado y sin enlaces privados
        self._entrar(self.lider_sis)
        self.assertEqual(self.client.get('/coordinacion/').status_code, 403)
        self.assertEqual(self.client.get('/coordinacion/torre-control/validar-privado').status_code, 403)

        resp_lider = self.client.get('/coordinacion/torre-control?tab=docentes')
        self.assertEqual(resp_lider.status_code, 200)
        html_l = resp_lider.get_data(as_text=True)
        self.assertNotIn('Bienestar y voceros', html_l)
        self.assertNotIn('Encuesta docente', html_l)

        # Colaborador normal no entra a torre
        self._entrar(self.inst_sis)
        self.assertEqual(self.client.get('/coordinacion/torre-control').status_code, 403)

        # Coordinación y pestañas
        self._entrar(self.coord_sis)
        self.assertEqual(self.client.get('/coordinacion/torre-control/validar-privado').status_code, 200)
        for tab, marcador in (
            ('operacion', 'Panel de coordinación'),
            ('academica', 'Matriz de salud académica'),
            ('productiva', 'Consolidado Saber TyT'),
            ('documental', 'Checklist documental'),
        ):
            resp = self.client.get(f'/coordinacion/?tab={tab}')
            self.assertEqual(resp.status_code, 200)
            self.assertIn(marcador, resp.get_data(as_text=True))

        resp_todo = self.client.get('/coordinacion/?tab=academica&ver_todo=1')
        self.assertIn('Vista de centro completo (solo lectura)', resp_todo.get_data(as_text=True))
        self.assertIn('3100200', resp_todo.get_data(as_text=True))

        for tab in ('academica', 'productiva', 'documental'):
            self.assertEqual(self.client.get(f'/coordinacion/torre-control?tab={tab}').status_code, 200)

    def test_migracion_z72_idempotente_y_downgrade(self):
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        ruta = os.path.join(raiz, 'migrations', 'versions', 'z72_gobernanza_coordinacion_alcances.py')
        spec = importlib.util.spec_from_file_location('z72_gobernanza_coordinacion_alcances', ruta)
        migracion = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migracion)

        motor = create_engine('sqlite:///:memory:')
        with motor.begin() as conn:
            conn.execute(text('CREATE TABLE instructores (id INTEGER PRIMARY KEY)'))
            conn.execute(text('CREATE TABLE equipos_ejecutores (id INTEGER PRIMARY KEY)'))
            ctx = MigrationContext.configure(conn)
            with Operations.context(ctx):
                migracion.upgrade()
                migracion.upgrade()
            self.assertIn('coordinador_alcances', inspect(conn).get_table_names())
            with Operations.context(ctx):
                migracion.downgrade()
            self.assertNotIn('coordinador_alcances', inspect(conn).get_table_names())
        motor.dispose()
