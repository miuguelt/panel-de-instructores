"""Pruebas integrales de Fase 1A: cohesión operativa, bloqueos OPS/Planta, barridos, reconciliación y formatos."""

from __future__ import annotations

import io
import unittest
from datetime import date, datetime, timedelta
from unittest.mock import patch

import openpyxl

from app import create_app, db
from app.models.alertas import Alerta, Notificacion, PlanMejoramiento
from app.models.ambiente import Ambiente, NovedadAmbiente
from app.models.aprendiz import Aprendiz
from app.models.archivo_ficha import ArchivoFichaVersion, TIPO_PROGRAMA, TIPO_REPORTE_JUICIOS
from app.models.asistencia import RegistroAsistencia, SesionAsistencia
from app.models.comite import ESTADO_CUMPLIMIENTO, RemisionComite
from app.models.corte import Corte
from app.models.equipo import EquipoEjecutor
from app.models.ficha import Ficha
from app.models.ficha_instructor import FichaInstructor
from app.models.grupo import Grupo, GrupoAprendiz
from app.models.instructor import (
    Instructor,
    VINCULACION_CONTRATISTA,
    VINCULACION_PLANTA,
)
from app.models.juicio import FichaCompetenciaProgramacion, JuicioEvaluativo
from app.models.novedades import NovedadAprendiz
from app.models import ImportacionJob
from app.models.programacion import ActividadComplementariaInstructor
from app.models.tarea import Entrega, Tarea
from app.services import programacion_instructores as pi
from app.services.actas_consultas import (
    instructores_de_ficha,
    resumen_ambientes_ficha,
    resumen_comite_ficha,
)
from app.services.actas_datos import construir_borrador_prellenado
from app.services.hoja_control import generar_hoja_control, generar_hoja_control_completa
from app.services.importacion_aprendices import _sincronizar_aprendices_lote
from app.services.importacion_reconciliacion import reconciliar_aprendices_inactivos_post_importacion
from app.services.inventario_documental import generar_inventario_documental
from app.services.programacion_base import ErrorProgramacion
from app.services.programacion_cohesion import (
    sincronizar_vinculo_ficha_instructor,
    verificar_perfil_instructor_competencia,
)
from app.services.programacion_competencias import (
    auditar_duracion_programa,
    calcular_fechas_competencias_y_raps,
    guardar_programacion_competencia,
    limpiar_programacion_competencia,
)
from app.services.programacion_complementarias import (
    eliminar_actividad_complementaria,
    horas_complementarias_en_semana,
    listar_complementarias,
    registrar_actividad_complementaria,
)
from app.services.programacion_ops_reporte import (
    construir_reporte_ops_mensual,
    exportar_reporte_ops_excel,
)
from app.services.programacion_tramos import reemplazar_instructor_asignacion
from app.services.worker_barridos import (
    ejecutar_barrido_normativo_diario,
    ejecutar_barrido_si_nuevo_dia,
    notificar_contratos_ops_por_vencer,
    notificar_reportes_sofia_desactualizados,
)
from app.services.worker_jobs import procesar_indicadores


class Fase1ACohesionOperativaTest(unittest.TestCase):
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

        self.equipo = EquipoEjecutor(nombre='Sistemas', activo=True)
        db.session.add(self.equipo)
        db.session.flush()

        self.admin = self._inst('Admin Sub', 'admin@sena.edu.co', 'admin', None)
        self.coord = self._inst('Coord Acad', 'coord@sena.edu.co', 'coordinacion', None)
        self.titular = self._inst('Titular', 'titular@sena.edu.co', 'colaborador', self.equipo.id)
        self.planta = self._inst(
            'Ana Planta', 'ana@sena.edu.co', 'colaborador', self.equipo.id,
            vinculacion=VINCULACION_PLANTA, objetivo=32.0, carrera='Ingeniería de Sistemas',
        )
        self.ops = self._inst(
            'Beto OPS', 'beto@sena.edu.co', 'colaborador', self.equipo.id,
            vinculacion=VINCULACION_CONTRATISTA, objetivo=24.0,
            c_ini=date(2026, 11, 1), c_fin=date(2026, 11, 30),
            carrera='Licenciatura en Gastronomía',
        )
        self.equipo.lider_id = self.titular.id
        db.session.flush()

        self.ambiente = Ambiente(nombre='Lab 101', codigo='A101', tipo='sala_sistemas', capacidad=30, estado='disponible')
        db.session.add(self.ambiente)
        db.session.flush()

        self.ficha = Ficha(
            codigo='3200100',
            codigo_ficha='3200100',
            codigo_programa='228118',
            nombre_programa='Tecnólogo en Análisis y Desarrollo de Software',
            nivel_formacion='tecnologo',
            instructor_id=self.titular.id,
            equipo_id=self.equipo.id,
            ambiente_id=self.ambiente.id,
            fecha_inicio=date(2026, 1, 15),
            fecha_fin=date(2028, 4, 15),
            duracion_productiva_meses=6,
        )
        db.session.add(self.ficha)
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _inst(self, nombre, correo, rol, equipo_id, vinculacion=None, objetivo=None, c_ini=None, c_fin=None, carrera=''):
        inst = Instructor(
            nombre=nombre, correo=correo, rol=rol, equipo_id=equipo_id,
            tipo_vinculacion=vinculacion, horas_objetivo=objetivo,
            contrato_inicio=c_ini, contrato_fin=c_fin,
            carrera_otra=carrera or None, activo=True,
        )
        inst.set_password('ClaveSegura123!')
        db.session.add(inst)
        return inst

    def _login(self, correo):
        self.client.post('/logout')
        self.client.cookie_jar.clear() if hasattr(self.client, 'cookie_jar') else None
        return self.client.post('/login', data={'correo': correo, 'password': 'ClaveSegura123!'})

    def _datos_asig(self, instructor_id, inicio='2026-11-17', fin='2026-11-20', dias=None, jornada='manana', **extra):
        datos = {
            'instructor_id': instructor_id,
            'ficha_id': self.ficha.id,
            'competencia': '220501096 - Desarrollar la solución de software',
            'modo': 'semanas',
            'fecha_inicio': inicio,
            'fecha_fin': fin,
            'dias_semana': dias if dias is not None else ['1', '2', '3', '4'],
            'jornada': jornada,
        }
        datos.update(extra)
        return datos

    def test_cohesion_vinculo_limites_ops_planta_y_excepcion_admin(self):
        # Guardar vincula automáticamente FichaInstructor sin duplicar
        asig = pi.guardar_asignacion(self._datos_asig(self.planta.id), self.coord.id, actor=self.coord)
        self.assertIsNotNone(FichaInstructor.query.filter_by(ficha_id=self.ficha.id, instructor_id=self.planta.id).first())
        self.assertFalse(sincronizar_vinculo_ficha_instructor(self.ficha.id, self.planta.id))
        self.assertFalse(sincronizar_vinculo_ficha_instructor(self.ficha.id, self.titular.id))

        # Reemplazar también crea FichaInstructor para el reemplazo
        res = reemplazar_instructor_asignacion(asig, self.ops.id, creado_por_id=self.coord.id)
        self.assertIsNotNone(FichaInstructor.query.filter_by(ficha_id=self.ficha.id, instructor_id=self.ops.id).first())
        self.assertEqual(res['reemplazo'].instructor_id, self.ops.id)

        # OPS fuera de vigencia bloquea
        with self.assertRaises(ErrorProgramacion) as err_vig:
            pi.guardar_asignacion(
                self._datos_asig(self.ops.id, inicio='2026-12-01', fin='2026-12-02', dias=['1', '2']),
                self.coord.id, actor=self.coord,
            )
        self.assertEqual(err_vig.exception.codigo, 'fuera_contrato_ops')

        # OPS sobre meta mensual (24 h ya usadas) bloquea para coordinación
        with self.assertRaises(ErrorProgramacion) as err_ops:
            pi.guardar_asignacion(
                self._datos_asig(self.ops.id, inicio='2026-11-24', fin='2026-11-25', dias=['1', '2']),
                self.coord.id, actor=self.coord,
            )
        self.assertEqual(err_ops.exception.codigo, 'exceso_ops')

        # Excepción rechazada para coordinación y aceptada para admin con motivo >= 10 chars
        with self.assertRaises(ErrorProgramacion):
            pi.guardar_asignacion(
                self._datos_asig(
                    self.ops.id, inicio='2026-11-24', fin='2026-11-25', dias=['1', '2'],
                    excepcion_horas='on', motivo_excepcion_horas='Autorizada por contingencia',
                ),
                self.coord.id, actor=self.coord,
            )
        asig_exc = pi.guardar_asignacion(
            self._datos_asig(
                self.ops.id, inicio='2026-11-24', fin='2026-11-25', dias=['1', '2'],
                excepcion_horas='on', motivo_excepcion_horas='Autorizada por contingencia académica',
            ),
            self.admin.id, actor=self.admin,
        )
        self.assertTrue(asig_exc.excepcion_horas)
        self.assertEqual(asig_exc.excepcion_autorizada_por_id, self.admin.id)

        # Planta > 42,5 h sumando complementarias no sindicales bloquea; sindical no bloquea
        registrar_actividad_complementaria(self.planta.id, {
            'tipo': 'planeacion', 'horas_semana': '8',
            'fecha_inicio': '2026-11-23', 'fecha_fin': '2026-11-28',
        }, actor_id=self.coord.id)
        with self.assertRaises(ErrorProgramacion) as err_pl:
            pi.guardar_asignacion(
                self._datos_asig(
                    self.planta.id, inicio='2026-11-23', fin='2026-11-27',
                    dias=['0', '1', '2', '3', '4'], horas_sesion='7.5',
                    permitir_traslape_ficha='on',
                ),
                self.coord.id, actor=self.coord,
            )
        self.assertEqual(err_pl.exception.codigo, 'exceso_planta')

        # Planta 35 h directas + 0 complementarias en otra semana pasa (entre 32 y 42,5)
        asig_ok = pi.guardar_asignacion(
            self._datos_asig(
                self.planta.id, inicio='2026-11-09', fin='2026-11-13',
                dias=['0', '1', '2', '3', '4'], horas_sesion='7',
            ),
            self.coord.id, actor=self.coord,
        )
        self.assertFalse(asig_ok.excepcion_horas)

    def test_verificar_perfil_numeral_48(self):
        # Sin programa cargado
        self.assertFalse(verificar_perfil_instructor_competencia(self.planta, self.ficha, 'Alguna')['verificado'])

        db.session.add(ArchivoFichaVersion(
            ficha_id=self.ficha.id, instructor_id=self.titular.id, tipo=TIPO_PROGRAMA,
            version=1, nombre_archivo='prog.pdf', ruta_archivo='prog.pdf', estado='procesado',
            contenido_extraido_json={
                'competencias': [{
                    'codigo_norma': '220501096',
                    'nombre': 'Desarrollar la solución de software',
                    'perfil_instructor': {'requisitos_academicos': 'Profesional en sistemas, computación o informática.'},
                }],
            },
        ))
        db.session.commit()
        res_ok = verificar_perfil_instructor_competencia(
            self.planta, self.ficha, '220501096 - Desarrollar la solución de software',
        )
        self.assertTrue(res_ok['verificado'])
        self.assertTrue(res_ok['coincide'])

        res_warn = verificar_perfil_instructor_competencia(
            self.ops, self.ficha, '220501096 - Desarrollar la solución de software',
        )
        self.assertTrue(res_warn['verificado'])
        self.assertFalse(res_warn['coincide'])
        self.assertIn('4.8', res_warn['mensaje'])

    def test_complementarias_servicio_y_rutas_csrf(self):
        act = registrar_actividad_complementaria(self.planta.id, {
            'tipo': 'planeacion', 'horas_semana': '6,5',
            'fecha_inicio': '2026-11-16', 'fecha_fin': '2026-11-21', 'descripcion': 'Guías',
        }, actor_id=self.coord.id)
        self.assertIn('Planeación', act.etiqueta_tipo)

        # > 10,5 h no sindicales rechazado
        with self.assertRaises(ErrorProgramacion):
            registrar_actividad_complementaria(self.planta.id, {
                'tipo': 'evaluacion', 'horas_semana': '5',
                'fecha_inicio': '2026-11-16', 'fecha_fin': '2026-11-21',
            }, actor_id=self.coord.id)

        # Permiso sindical no descuenta del tope de 10,5 h
        sind = registrar_actividad_complementaria(self.planta.id, {
            'tipo': 'permiso_sindical', 'horas_semana': '12',
            'fecha_inicio': '2026-11-16', 'fecha_fin': '2026-11-21',
        }, actor_id=self.coord.id)
        res_sem = horas_complementarias_en_semana(self.planta.id, date(2026, 11, 18))
        self.assertEqual(res_sem['efectivas'], 6.5)
        self.assertEqual(res_sem['sindical'], 12.0)
        self.assertEqual(len(listar_complementarias(self.planta.id, date(2026, 11, 16), date(2026, 11, 21))), 2)

        # Instructor lee lo propio y recibe 403 al intentar registrar
        self._login('ana@sena.edu.co')
        self.assertEqual(self.client.get('/programacion/complementarias').status_code, 200)
        self.assertEqual(self.client.post('/programacion/complementarias', data={'instructor_id': self.planta.id}).status_code, 403)

        # Coordinación ve formularios con csrf_token y puede crear/eliminar
        self._login('coord@sena.edu.co')
        html = self.client.get(f'/programacion/complementarias?instructor_id={self.planta.id}').get_data(as_text=True)
        self.assertGreaterEqual(html.count('name="csrf_token"'), 2)
        r_add = self.client.post('/programacion/complementarias', data={
            'instructor_id': self.planta.id, 'tipo': 'bienestar', 'horas_semana': '2',
            'fecha_inicio': '2026-12-01', 'fecha_fin': '2026-12-05', 'descripcion': 'Acompañamiento',
        })
        self.assertEqual(r_add.status_code, 302)
        r_del = self.client.post(f'/programacion/complementarias/{sind.id}/eliminar')
        self.assertEqual(r_del.status_code, 302)
        self.assertFalse(eliminar_actividad_complementaria(999999))
        self.assertIsNone(db.session.get(ActividadComplementariaInstructor, sind.id))
        # También cubre calendario() con contexto_precargado en programacion_tablero.py
        self.assertEqual(self.client.get('/programacion/').status_code, 200)

    def test_reporte_ops_y_excel(self):
        pi.guardar_asignacion(
            self._datos_asig(self.ops.id, inicio='2026-11-10', fin='2026-11-11', dias=['1', '2'], horas_sesion='6'),
            self.coord.id, actor=self.coord,
        )
        ap = Aprendiz(documento='9001', nombre='Luis', apellidos='Pérez', ficha_id=self.ficha.id, estado='EN_FORMACION')
        db.session.add(ap)
        db.session.flush()
        sesion = SesionAsistencia(
            ficha_id=self.ficha.id, fecha=date(2026, 11, 10), jornada='manana',
            registrado_por_id=self.ops.id,
        )
        db.session.add(sesion)
        db.session.flush()
        db.session.add(RegistroAsistencia(sesion_id=sesion.id, aprendiz_id=ap.id, estado='ASISTE'))
        db.session.commit()

        reporte = construir_reporte_ops_mensual(2026, 11, equipo_id=self.equipo.id)
        self.assertEqual(len(reporte['filas']), 1)
        fila = reporte['filas'][0]
        self.assertEqual(fila['pactadas'], 24.0)
        self.assertEqual(fila['programadas'], 12.0)
        self.assertEqual(fila['ejecutadas'], 6.0)
        self.assertEqual(fila['saldo'], 18.0)

        xlsx = exportar_reporte_ops_excel(reporte)
        wb = openpyxl.load_workbook(io.BytesIO(xlsx))
        self.assertEqual(wb.active.cell(row=2, column=1).value, 'Beto OPS')

        self._login('coord@sena.edu.co')
        self.assertEqual(self.client.get('/programacion/reporte-ops?anio=2026&mes=11').status_code, 200)
        r_xls = self.client.get('/programacion/reporte-ops.xlsx?anio=2026&mes=11')
        self.assertEqual(r_xls.status_code, 200)
        self.assertIn('spreadsheetml', r_xls.mimetype)

    def test_res_2198_niveles_y_fallback_prog_manual(self):
        for nivel, ini, fin, prod_m, esperado_meses, cumple in (
            ('tecnico', date(2026, 1, 1), date(2027, 3, 31), 6, 9, True),
            ('operario', date(2026, 1, 1), date(2026, 10, 1), 6, 3, True),
            ('complementaria', date(2026, 1, 1), date(2026, 10, 1), 6, None, True),
        ):
            f = Ficha(
                codigo=f'F{nivel[:4]}', nombre_programa='Prog', nivel_formacion=nivel,
                instructor_id=self.titular.id, fecha_inicio=ini, fecha_fin=fin,
                duracion_productiva_meses=prod_m,
            )
            aud = auditar_duracion_programa(f)
            self.assertEqual(aud['meses_lectivos_esperados'], esperado_meses)
            self.assertEqual(aud['cumple_duracion_nivel'], cumple)

        rev_antes = self.ficha.revision_calculos or 0
        guardar_programacion_competencia(
            self.ficha.id, '220501096 - Solucion', date(2026, 2, 1), date(2026, 3, 1),
            instructor_id=self.planta.id, origen_programacion='manual',
        )
        db.session.refresh(self.ficha)
        self.assertGreater(self.ficha.revision_calculos, rev_antes)

        comps = calcular_fechas_competencias_y_raps(
            self.ficha, [{'nombre': '220501096 Desarrollar software', 'tipo': 'tecnica', 'detalles': []}],
        )
        self.assertEqual(comps[0]['fecha_inicio'], '2026-02-01')
        self.assertTrue(limpiar_programacion_competencia(self.ficha.id, '220501096 - Solucion'))
        self.assertIsNone(FichaCompetenciaProgramacion.query.filter_by(ficha_id=self.ficha.id).first())

    def test_cache_alertas_y_worker_barridos_y_indicadores(self):
        # Caché TTL 30 s en startup_hooks cuando TESTING=False
        self.app.config['TESTING'] = False
        try:
            self._login('coord@sena.edu.co')
            with patch('app.services.programacion_instructores.contar_alertas_semana', return_value=7) as contar:
                self.assertEqual(self.client.get('/programacion/reporte-ops').status_code, 200)
                self.assertEqual(self.client.get('/programacion/reporte-ops').status_code, 200)
                self.assertEqual(contar.call_count, 1)
                self.app.extensions['limpiar_cache_alertas_coordinacion']()
                self.assertEqual(self.client.get('/programacion/reporte-ops').status_code, 200)
                self.assertEqual(contar.call_count, 2)
        finally:
            self.app.config['TESTING'] = True

        # procesar_indicadores vence planes y refresca corte activo (hace db.session.remove() al finalizar)
        ap = Aprendiz(documento='9002', nombre='Eva', apellidos='Díaz', ficha_id=self.ficha.id, estado='EN_FORMACION')
        corte = Corte(ficha_id=self.ficha.id, instructor_id=self.titular.id, nombre='Corte 1', estado=Corte.ESTADO_ACTIVO)
        db.session.add_all([ap, corte])
        db.session.flush()
        plan = PlanMejoramiento(
            aprendiz_id=ap.id, ficha_id=self.ficha.id, actividades='Taller',
            estado='pendiente', fecha_limite=datetime.now() - timedelta(days=5),
        )
        job = ImportacionJob(
            ficha_id=self.ficha.id, instructor_id=self.titular.id, tipo_trabajo='indicadores_ficha',
            archivo_path='', nombre_archivo='indicadores', estado='encolado',
        )
        db.session.add_all([plan, job])
        db.session.commit()
        plan_id, ap_id, ficha_id, titular_id, ops_id = plan.id, ap.id, self.ficha.id, self.titular.id, self.ops.id

        procesar_indicadores(job)
        plan_actual = db.session.get(PlanMejoramiento, plan_id)
        self.assertEqual(plan_actual.estado, 'vencido')

        # Barridos normativos diarios
        ops = db.session.get(Instructor, ops_id)
        ops.contrato_fin = date(2026, 12, 20)
        db.session.add(ArchivoFichaVersion(
            ficha_id=ficha_id, instructor_id=titular_id, tipo=TIPO_REPORTE_JUICIOS,
            version=1, nombre_archivo='juicios.xlsx', ruta_archivo='j.xlsx', estado='procesado',
            creado_en=datetime(2026, 11, 1, 12, 0),
        ))
        rem = RemisionComite(
            ficha_id=ficha_id, aprendiz_id=ap_id, creada_por=titular_id,
            estado=ESTADO_CUMPLIMIENTO, fecha_limite_cumplimiento=date(2026, 12, 1),
        )
        db.session.add(rem)
        db.session.commit()

        hoy = date(2026, 12, 10)
        self.assertEqual(notificar_contratos_ops_por_vencer(hoy, dias_anticipacion=15), 1)
        self.assertEqual(notificar_reportes_sofia_desactualizados(hoy, dias_maximos=15), 1)
        self.assertTrue(ejecutar_barrido_si_nuevo_dia(self.app, hoy=hoy))
        self.assertFalse(ejecutar_barrido_si_nuevo_dia(self.app, hoy=hoy))
        self.assertGreater(Notificacion.query.filter_by(destinatario_tipo='instructor').count(), 0)

        with patch('app.services.worker_barridos.ejecutar_revision_automatica', side_effect=RuntimeError('boom')):
            res_bar = ejecutar_barrido_normativo_diario(self.app, hoy=hoy)
        self.assertTrue(any('alertas_fichas' in e for e in res_bar['errores']))

    def test_reconciliacion_sofia_y_actas_y_formatos(self):
        ap_baja = Aprendiz(
            documento='9010', nombre='Mario', apellidos='Gómez', ficha_id=self.ficha.id,
            estado='EN_FORMACION', rol_administrativo=True,
        )
        ap_apl = Aprendiz(
            documento='9011', nombre='Sara', apellidos='Luna', ficha_id=self.ficha.id,
            estado='EN_FORMACION', rol_administrativo=True,
        )
        grupo = Grupo(ficha_id=self.ficha.id, nombre='Equipo 1')
        db.session.add_all([ap_baja, ap_apl, grupo])
        db.session.flush()
        db.session.add_all([
            GrupoAprendiz(grupo_id=grupo.id, aprendiz_id=ap_baja.id),
            GrupoAprendiz(grupo_id=grupo.id, aprendiz_id=ap_apl.id),
            Alerta(aprendiz_id=ap_baja.id, ficha_id=self.ficha.id, titulo='Falta', mensaje='x', estado='activa'),
            Alerta(aprendiz_id=ap_baja.id, ficha_id=self.ficha.id, titulo='Comité', mensaje='y', estado='escalada_comite'),
            Alerta(aprendiz_id=ap_apl.id, ficha_id=self.ficha.id, titulo='Falta 2', mensaje='z', estado='activa'),
        ])
        db.session.commit()

        _sincronizar_aprendices_lote(self.ficha, [
            {'fila': 1, 'documento': '9010', 'nombre': 'Mario', 'apellidos': 'Gómez', 'tipo_documento': 'CC', 'estado': 'CANCELADO'},
            {'fila': 2, 'documento': '9011', 'nombre': 'Sara', 'apellidos': 'Luna', 'tipo_documento': 'CC', 'estado': 'APLAZADO'},
        ], solo_agregar=False)
        db.session.commit()

        self.assertFalse(ap_baja.rol_administrativo)
        self.assertFalse(ap_apl.rol_administrativo)
        self.assertEqual(Alerta.query.filter_by(aprendiz_id=ap_baja.id, estado='activa').count(), 0)
        self.assertEqual(Alerta.query.filter_by(aprendiz_id=ap_baja.id, estado='escalada_comite').count(), 1)
        self.assertIsNone(GrupoAprendiz.query.filter_by(grupo_id=grupo.id, aprendiz_id=ap_baja.id).first())
        self.assertIsNotNone(GrupoAprendiz.query.filter_by(grupo_id=grupo.id, aprendiz_id=ap_apl.id).first())
        self.assertEqual(reconciliar_aprendices_inactivos_post_importacion(self.ficha.id, [])['roles_limpiados'], 0)

        # Actas con instructores programados, ambientes reales y comité real
        from app.models.programacion import AsignacionProgramacion
        db.session.add(AsignacionProgramacion(
            instructor_id=self.ops.id, ficha_id=self.ficha.id,
            fecha_inicio=date(2026, 11, 2), fecha_fin=date(2026, 11, 6),
            dias_semana=31, jornada='tarde',
        ))
        pi.guardar_asignacion(self._datos_asig(self.planta.id), self.coord.id, actor=self.coord)
        db.session.add(NovedadAmbiente(ambiente_id=self.ambiente.id, reportado_por_id=self.titular.id, descripcion='Proyector'))
        db.session.add(RemisionComite(
            ficha_id=self.ficha.id, aprendiz_id=ap_apl.id, creada_por=self.titular.id,
            estado='radicada', fecha_informe=date(2026, 11, 10),
        ))
        db.session.add(JuicioEvaluativo(
            ficha_id=self.ficha.id, aprendiz_id=ap_apl.id, competencia='Comp',
            resultado_aprendizaje='RAP', juicio='APROBADO',
        ))
        db.session.add(PlanMejoramiento(
            aprendiz_id=ap_apl.id, ficha_id=self.ficha.id, actividades='Refuerzo', estado='pendiente',
        ))
        db.session.add(NovedadAprendiz(
            aprendiz_id=ap_apl.id, ficha_id=self.ficha.id, tipo='aplazamiento',
            estado='solicitada', fecha_solicitud=date(2026, 11, 5),
        ))
        tarea = Tarea(
            ficha_id=self.ficha.id, instructor_id=self.titular.id,
            titulo='Evidencia 1', descripcion='Desc',
        )
        db.session.add(tarea)
        db.session.flush()
        db.session.add(Entrega(tarea_id=tarea.id, aprendiz_id=ap_apl.id))
        db.session.commit()

        insts = instructores_de_ficha(self.ficha)
        self.assertTrue(any(i['rol'] == 'Instructor programado' for i in insts))
        self.assertIn('A101 - Lab 101', resumen_ambientes_ficha(self.ficha))
        self.assertIn('1 novedad abierta', resumen_ambientes_ficha(self.ficha))
        self.assertEqual(resumen_comite_ficha(self.ficha.id)['total'], 1)
        borrador_inicio = construir_borrador_prellenado(self.ficha, 'inicio', hoy=date(2026, 11, 10))
        self.assertIn('A101 - Lab 101', borrador_inicio['datos_especificos']['ambientes_equipos'])
        borrador_avance = construir_borrador_prellenado(self.ficha, 'avance', hoy=date(2026, 11, 10))
        self.assertIn('remisión formal', borrador_avance['desarrollo'])

        # GD-F-004 cols 4, 5, 12 ('ELECTRÓNICO') y 14
        wb4 = openpyxl.load_workbook(io.BytesIO(generar_inventario_documental(self.ficha, [ap_apl], fecha=date(2026, 11, 10))))
        hoja4 = wb4['Formato GD-F-004']
        self.assertEqual(hoja4.cell(row=12, column=4).value, '2026-01-15')
        self.assertEqual(hoja4.cell(row=12, column=5).value, '2028-04-15')
        self.assertEqual(hoja4.cell(row=12, column=12).value, 'ELECTRÓNICO')
        self.assertIn('Juicios: 1', hoja4.cell(row=12, column=14).value)

        # GD-F-003 estándar intacto (B14 None) vs ?con_documentos=1 lleno
        wb3_std = openpyxl.load_workbook(io.BytesIO(generar_hoja_control(self.ficha, ap_apl)))
        self.assertIsNone(wb3_std['Formato GD-F-003']['B14'].value)

        wb3_full = openpyxl.load_workbook(io.BytesIO(generar_hoja_control_completa(self.ficha, ap_apl)))
        hoja3 = wb3_full['Formato GD-F-003']
        self.assertEqual(hoja3.cell(row=14, column=6).value, 'X')
        self.assertIn('juicios', hoja3.cell(row=14, column=3).value.lower())

        self._login('titular@sena.edu.co')
        r_doc = self.client.get(
            f'/instructor/fichas/{self.ficha.id}/formatos/hoja-control/{ap_apl.id}/descargar?con_documentos=1'
        )
        self.assertEqual(r_doc.status_code, 200)
