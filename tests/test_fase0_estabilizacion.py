"""Pruebas de regresión y cobertura para la estabilización crítica (Fase 0)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import unittest

from app import create_app, db
from app.helpers import fecha_hoy_colombia
from app.models import (
    Aprendiz,
    AsignacionProgramacion,
    ConfiguracionAlertas,
    ConfiguracionAlertasComite,
    ConfiguracionAseo,
    ConfiguracionRanking,
    Corte,
    Entrega,
    Ficha,
    FichaInstructor,
    Grupo,
    Instructor,
    RegistroAsistencia,
    SesionAsistencia,
    Tarea,
)
from app.models.asistencia import JustificacionInasistencia
from app.models.ficha import inferir_nivel_formacion
from app.models.grupo import GrupoAprendiz
from app.models.juicio import JuicioEvaluativo
from app.models.novedades import NovedadAprendiz
from app.services.alertas_evaluacion import actualizar_alertas_ficha
from app.services.ambientes_indicadores import construir_indicadores_ambientes
from app.services.aprendiz_auth import (
    activar_acceso_aprendiz,
    restablecer_pin_aprendiz,
    validar_pin_nuevo,
    verificar_credenciales_aprendiz,
)
from app.services.asistencia import guardar_asistencia
from app.services.causales_comite_datos import causales_de_ficha
from app.services.cortes import cortes_visibles
from app.services.estadisticas_fichas import calcular_estadisticas_fichas
from app.services.permisos import puede_crear_tarea_en_corte, puede_gestionar_asistencia
from app.services.programacion_horas import evaluar_balance_instructor
from app.services.ranking import calcular_ranking
from app.services.remisiones_comite import crear_borrador, puede_gestionar_decision_comite
from app.services.resumen_ficha import obtener_resumen_ficha_360
from app.tyt.avisos import actualizar_avisos
from app.tyt.consulta import obtener_seguimiento
from app.tyt.revision import revisar_hitos
from app.tyt.vistas import progreso_tyt


class Fase0EstabilizacionTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app({
            'TESTING': True,
            'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
            'SQLALCHEMY_ENGINE_OPTIONS': {},
            'WTF_CSRF_ENABLED': False,
            'RATELIMIT_ENABLED': False,
            'SECRET_KEY': 'clave-pruebas-fase0-estabilizacion',
        })
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()

        self.coord = Instructor(nombre='Coord', correo='coord@sena.edu.co', rol='coordinacion')
        self.coord.set_password('Clave123!')
        self.inst = Instructor(nombre='Profe', correo='profe@sena.edu.co', rol='colaborador')
        self.inst.set_password('Clave123!')
        self.colab = Instructor(nombre='Colab', correo='colab@sena.edu.co', rol='colaborador')
        self.colab.set_password('Clave123!')
        self.admin = Instructor(nombre='Admin', correo='admin@sena.edu.co', rol='admin')
        self.admin.set_password('Clave123!')
        db.session.add_all([self.coord, self.inst, self.colab, self.admin])
        db.session.flush()

        self.ficha = Ficha(
            codigo='F001',
            codigo_ficha='F001',
            nombre_programa='Tecnólogo en Análisis y Desarrollo de Software',
            instructor_id=self.inst.id,
            fecha_inicio=date(2026, 1, 1),
            fecha_fin=date(2026, 10, 11),
        )
        self.ficha_tec = Ficha(
            codigo='F002',
            codigo_ficha='F002',
            nombre_programa='Técnico en Sistemas',
            instructor_id=self.inst.id,
            fecha_inicio=date(2026, 1, 1),
            fecha_fin=date(2026, 10, 11),
        )
        db.session.add_all([self.ficha, self.ficha_tec])
        db.session.flush()
        db.session.add(FichaInstructor(ficha_id=self.ficha.id, instructor_id=self.colab.id))
        for f in (self.ficha, self.ficha_tec):
            db.session.add_all([
                ConfiguracionAlertas(ficha_id=f.id),
                ConfiguracionAlertasComite(ficha_id=f.id),
                ConfiguracionRanking(ficha_id=f.id),
                ConfiguracionAseo(ficha_id=f.id),
            ])
        self.ap_cc = Aprendiz(
            ficha_id=self.ficha.id, documento='1001', tipo_documento='CC',
            nombre='Ana', apellidos='Mayor', estado='EN_FORMACION',
        )
        self.ap_ti = Aprendiz(
            ficha_id=self.ficha.id, documento='1002', tipo_documento='TI',
            nombre='Luis', apellidos='Menor', estado='CONDICIONADO',
        )
        self.ap_ind = Aprendiz(
            ficha_id=self.ficha.id, documento='1003', tipo_documento='CC',
            nombre='Sara', apellidos='Induccion', estado='INDUCCION',
        )
        self.ap_ina = Aprendiz(
            ficha_id=self.ficha.id, documento='1004', tipo_documento='CC',
            nombre='Omar', apellidos='Inactivo', estado='EN_FORMACION', activo=False,
        )
        db.session.add_all([self.ap_cc, self.ap_ti, self.ap_ind, self.ap_ina])
        db.session.commit()
        self.client = self.app.test_client()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _login_staff(self, usuario):
        from flask import g
        g.pop('_login_user', None)
        with self.client.session_transaction() as sess:
            sess['_user_id'] = str(usuario.id)
            sess['_fresh'] = True

    def test_fecha_colombia_y_niveles_ficha(self):
        # 2026-05-02 02:00 UTC equivale a 2026-05-01 21:00 Colombia (UTC-5).
        self.assertEqual(fecha_hoy_colombia(datetime(2026, 5, 2, 2, 0)), date(2026, 5, 1))
        self.assertEqual(
            fecha_hoy_colombia(datetime(2026, 5, 2, 2, 0, tzinfo=timezone.utc)),
            date(2026, 5, 1),
        )
        self.assertEqual(fecha_hoy_colombia(date(2026, 4, 15)), date(2026, 4, 15))
        self.assertIsInstance(fecha_hoy_colombia(), date)

        self.assertEqual(inferir_nivel_formacion('Especialización Tecnológica'), 'especializacion')
        self.assertEqual(inferir_nivel_formacion('Profundización Técnica'), 'profundizacion')
        self.assertEqual(inferir_nivel_formacion('ADSO'), 'tecnologo')
        self.assertEqual(inferir_nivel_formacion('Técnico en Redes'), 'tecnico')
        self.assertEqual(inferir_nivel_formacion('Operario de Confección'), 'operario')
        self.assertEqual(inferir_nivel_formacion('Auxiliar de Cocina'), 'auxiliar')
        self.assertEqual(inferir_nivel_formacion('Curso Complementario Excel'), 'complementaria')
        self.assertEqual(inferir_nivel_formacion('Programa Genérico'), 'tecnologo')

        self.assertTrue(self.ficha.es_tecnologo)
        self.assertEqual(self.ficha.etiqueta_nivel, 'Tecnólogo')
        self.assertEqual(self.ficha.etiqueta_modalidad, 'Presencial')
        self.assertEqual(self.ficha.etiqueta_estrategia, 'Oferta regular')
        self.assertFalse(self.ficha_tec.es_tecnologo)
        self.assertEqual(self.ficha_tec.nivel_efectivo, 'tecnico')

    def test_aprendiz_pin_ley_1581_y_restablecer_instructor(self):
        self.assertFalse(self.ap_cc.tiene_pin)
        self.assertFalse(self.ap_cc.check_pin('1234'))
        self.assertTrue(self.ap_ti.es_menor_edad)
        self.assertFalse(self.ap_cc.es_menor_edad)

        self.assertIsNotNone(validar_pin_nuevo('12', '12')[1])
        self.assertIsNotNone(validar_pin_nuevo('1' * 40, '1' * 40)[1])
        self.assertIsNotNone(validar_pin_nuevo('1234', '5678')[1])
        self.assertEqual(validar_pin_nuevo('1234', '1234'), ('1234', None))

        # Credenciales
        self.assertIsNotNone(verificar_credenciales_aprendiz(999999, '1001')[2])
        self.assertIsNotNone(verificar_credenciales_aprendiz(self.ficha.id, '0000')[2])
        _, ap_act, err, req_act = verificar_credenciales_aprendiz(self.ficha.id, '1001')
        self.assertIsNone(err)
        self.assertTrue(req_act)
        self.assertEqual(ap_act.id, self.ap_cc.id)

        # Validaciones de activación (menor TI exige acudiente y habeas data)
        errs_ti = activar_acceso_aprendiz(self.ap_ti, '12', '13', False, '', '')
        self.assertEqual(len(errs_ti), 3)
        self.assertEqual(
            activar_acceso_aprendiz(self.ap_ti, '2468', '2468', True, 'María Pérez', '52000111'),
            [],
        )
        self.assertTrue(self.ap_ti.tiene_pin)
        self.assertIsNotNone(self.ap_ti.acudiente_autorizacion_en)

        # Flujo HTTP completo de activación inicial para CC
        r_get = self.client.get(f'/aprendiz/{self.ficha.id}/activar')
        self.assertEqual(r_get.status_code, 302)
        r_post = self.client.post(f'/aprendiz/{self.ficha.id}', data={'documento': '1001'})
        self.assertEqual(r_post.status_code, 302)
        self.assertTrue(r_post.headers['Location'].endswith(f'/aprendiz/{self.ficha.id}/activar'))
        self.assertEqual(self.client.get(f'/aprendiz/{self.ficha.id}/activar').status_code, 200)
        r_err = self.client.post(
            f'/aprendiz/{self.ficha.id}/activar',
            data={'pin': '1234', 'pin_confirmacion': '9999'},
        )
        self.assertEqual(r_err.status_code, 200)
        r_ok = self.client.post(
            f'/aprendiz/{self.ficha.id}/activar',
            data={'pin': '4321', 'pin_confirmacion': '4321', 'acepto_habeas_data': '1'},
        )
        self.assertTrue(r_ok.headers['Location'].endswith(f'/aprendiz/{self.ficha.id}/panel'))

        # Rechaza PIN vacío e incorrecto
        self.assertIsNotNone(verificar_credenciales_aprendiz(self.ficha.id, '1001', '')[2])
        self.assertIsNotNone(verificar_credenciales_aprendiz(self.ficha.id, '1001', '0000')[2])
        self.assertIsNone(verificar_credenciales_aprendiz(self.ficha.id, '1001', '4321')[2])

        # Restablecimiento por instructor
        self._login_staff(self.inst)
        r_reset = self.client.post(
            f'/instructor/fichas/{self.ficha.id}/aprendices/{self.ap_cc.id}/restablecer-pin'
        )
        self.assertEqual(r_reset.status_code, 302)
        db.session.refresh(self.ap_cc)
        self.assertFalse(self.ap_cc.tiene_pin)
        restablecer_pin_aprendiz(self.ap_ti)
        self.assertFalse(self.ap_ti.tiene_pin)

        # Coordinación en solo lectura no puede restablecer PIN
        self.ap_cc.set_pin('9999')
        db.session.commit()
        self._login_staff(self.coord)
        r_coord = self.client.post(
            f'/instructor/fichas/{self.ficha.id}/aprendices/{self.ap_cc.id}/restablecer-pin'
        )
        self.assertIn(r_coord.status_code, (302, 403))
        db.session.refresh(self.ap_cc)
        self.assertTrue(self.ap_cc.tiene_pin)

    def test_multi_jornada_sesiones_vacias_estadisticas_y_asistencia_admin(self):
        corte = Corte(
            ficha_id=self.ficha.id, instructor_id=self.inst.id,
            nombre='Corte 1', estado='activo', compartido=True,
            fecha_inicio=datetime(2026, 1, 1),
        )
        db.session.add(corte)
        db.session.flush()
        hoy = date(2026, 3, 2)

        # Placeholder vacío con jornada=None debe reutilizarse al guardar mañana
        placeholder = SesionAsistencia(ficha_id=self.ficha.id, corte_id=corte.id, fecha=hoy, jornada=None)
        db.session.add(placeholder)
        db.session.flush()

        s_manana = guardar_asistencia(
            self.ficha.id, hoy, {self.ap_cc.id: ('ASISTE', None)},
            corte_id=corte.id, metadatos_sesion={'jornada': 'Mañana'}, ajustar_aseo=False,
        )
        self.assertEqual(s_manana.id, placeholder.id)
        self.assertEqual(s_manana.jornada, 'Mañana')

        s_tarde = guardar_asistencia(
            self.ficha.id, hoy, {self.ap_cc.id: ('FALTA', None)},
            corte_id=corte.id, metadatos_sesion={'jornada': 'Tarde'}, ajustar_aseo=True,
        )
        self.assertNotEqual(s_tarde.id, s_manana.id)

        # Sesión vacía extra no altera ranking ni indicadores de ambientes
        db.session.add(SesionAsistencia(
            ficha_id=self.ficha.id, corte_id=corte.id, fecha=hoy + timedelta(days=1), jornada='Noche',
        ))
        db.session.commit()

        filas_rank, _ = calcular_ranking(self.ficha.id, corte_id=corte.id)
        fila_ana = next(f for f in filas_rank if f['aprendiz'].id == self.ap_cc.id)
        self.assertEqual(fila_ana['faltas_no_justificadas'], 1)
        self.assertEqual(fila_ana['porcentaje_asistencia'], 50.0)
        res_amb = construir_indicadores_ambientes(self.coord, hoy, hoy + timedelta(days=2))
        self.assertIn('llamado_lista', res_amb)

        # Tarea grupal y filtro de instructor en estadísticas
        tarea_g = Tarea(
            ficha_id=self.ficha.id, corte_id=corte.id, instructor_id=self.inst.id,
            titulo='Grupo 1', es_grupal=True, requiere_archivo=True,
        )
        tarea_ajena = Tarea(
            ficha_id=self.ficha.id, corte_id=corte.id, instructor_id=self.colab.id,
            titulo='Ajena', requiere_archivo=True,
        )
        db.session.add_all([tarea_g, tarea_ajena])
        db.session.flush()
        grupo = Grupo(ficha_id=self.ficha.id, nombre='Team A')
        db.session.add(grupo)
        db.session.flush()
        tarea_g.grupos.append(grupo)
        db.session.add_all([
            GrupoAprendiz(grupo_id=grupo.id, aprendiz_id=self.ap_cc.id),
            GrupoAprendiz(grupo_id=grupo.id, aprendiz_id=self.ap_ti.id),
            Entrega(tarea_id=tarea_g.id, aprendiz_id=self.ap_cc.id, grupo_id=grupo.id, estado_revision='pendiente'),
            Entrega(tarea_id=tarea_ajena.id, aprendiz_id=self.ap_cc.id, estado_revision='pendiente'),
        ])
        db.session.commit()

        _, stats_map = calcular_estadisticas_fichas([self.ficha], {self.ficha.id: {}}, instructor_id=self.inst.id)
        stats = stats_map[self.ficha.id]
        self.assertEqual(stats['total_aprendices'], 1)  # solo EN_FORMACION activo (ap_cc)
        self.assertEqual(stats['total_aprendices_incl_inactivos'], 4)
        self.assertEqual(stats['por_calificar'], 1)  # solo de self.inst

        # Asistencia delegada de aprendiz administrador (GET/POST con corte activo y jornada persistida)
        self.ap_cc.rol_administrativo = True
        self.ap_cc.set_pin('1234')
        db.session.commit()
        cli_ap = self.app.test_client()
        cli_ap.post(f'/aprendiz/{self.ficha.id}', data={'documento': self.ap_cc.documento, 'pin': '1234'})
        fecha_adm = date(2026, 3, 4)
        post_adm = cli_ap.post(
            f'/aprendiz/{self.ficha.id}/asistencia/gestionar?fecha={fecha_adm.isoformat()}',
            data={
                f'asistencia_{self.ap_cc.id}': 'ASISTE',
                f'asistencia_{self.ap_ti.id}': 'ASISTE',
                f'asistencia_{self.ap_ind.id}': 'ASISTE',
            },
        )
        self.assertEqual(post_adm.status_code, 302)
        ses_adm = SesionAsistencia.query.filter_by(ficha_id=self.ficha.id, fecha=fecha_adm).one()
        self.assertEqual(ses_adm.corte_id, corte.id)
        self.assertIsNotNone(ses_adm.jornada)
        get_adm = cli_ap.get(f'/aprendiz/{self.ficha.id}/asistencia/gestionar?fecha={fecha_adm.isoformat()}')
        self.assertEqual(get_adm.status_code, 200)

        # GET asistencia filtra por jornada
        self._login_staff(self.inst)
        r_j = self.client.get(f'/instructor/fichas/{self.ficha.id}/asistencia?fecha={hoy.isoformat()}&jornada=Tarde')
        self.assertEqual(r_j.status_code, 200)

        # Permisos cortes_visibles y solo lectura de coordinación
        with self.app.test_request_context('/'):
            from flask_login import login_user
            login_user(self.coord)
            visibles_coord = [c.id for c in cortes_visibles(self.ficha.id)]
            self.assertIn(corte.id, visibles_coord)
            self.assertFalse(puede_gestionar_asistencia(corte, self.ficha))
            self.assertFalse(puede_crear_tarea_en_corte(corte, self.ficha))

    def test_causales_revision_alertas_y_tyt_nivel(self):
        # Faltas consecutivas con una en revisión oportuna no disparan causal
        for d in (2, 3, 4):
            s = SesionAsistencia(ficha_id=self.ficha.id, fecha=date(2026, 2, d))
            db.session.add(s)
            db.session.flush()
            r = RegistroAsistencia(sesion_id=s.id, aprendiz_id=self.ap_ti.id, estado='FALTA')
            db.session.add(r)
            db.session.flush()
            if d == 3:
                db.session.add(JustificacionInasistencia(
                    ficha_id=self.ficha.id,
                    aprendiz_id=self.ap_ti.id,
                    registro_id=r.id,
                    fecha_falta=date(2026, 2, d),
                    fecha_limite=date(2026, 2, 10),
                    estado='en_revision',
                    es_extemporanea=False,
                ))
        db.session.commit()
        causales_mapa, _ = causales_de_ficha(self.ficha, [self.ap_ti])
        causales_ti = causales_mapa[self.ap_ti.id]
        self.assertFalse(any(c['clave'] == 'inasistencia_consecutiva' for c in causales_ti))

        # CONDICIONADO e INDUCCION incluidos en alertas_evaluacion
        ids_seguimiento = {a.id for a in Aprendiz.query_para_seguimiento(self.ficha.id).all()}
        self.assertEqual(ids_seguimiento, {self.ap_cc.id, self.ap_ti.id, self.ap_ind.id})
        eval_res = actualizar_alertas_ficha(self.ficha.id)
        self.assertIsNotNone(eval_res)

        # TyT no aplica a Técnico y sí alerta 70-74% en Tecnólogo
        no_aplica = obtener_seguimiento(self.ficha_tec, hoy=date(2026, 3, 16))
        self.assertFalse(no_aplica['aplica'])
        self.assertFalse(actualizar_avisos(self.ficha_tec, ahora=datetime(2026, 3, 16, 12)))
        ap_tec = Aprendiz(
            ficha_id=self.ficha_tec.id, documento='2001', tipo_documento='CC',
            nombre='Pedro', apellidos='Tecnico', estado='EN_FORMACION',
        )
        db.session.add(ap_tec)
        db.session.commit()
        with self.app.test_request_context('/'):
            from flask import session
            session['aprendiz_documento'] = ap_tec.documento
            session['aprendiz_ficha_id'] = self.ficha_tec.id
            self.assertFalse(progreso_tyt(self.ficha_tec, ap_tec)['aplica'])

        for n in range(10):
            db.session.add(JuicioEvaluativo(
                ficha_id=self.ficha.id, aprendiz_id=self.ap_cc.id,
                competencia='C1', resultado_aprendizaje=f'R{n}',
                juicio='APROBADO' if n < 7 else 'POR EVALUAR', huella=f'h-{n}',
            ))
        db.session.commit()
        seg_tec = obtener_seguimiento(self.ficha, hoy=date(2026, 3, 16))
        self.assertTrue(seg_tec['aplica'])
        ana_tyt = next(a for a in seg_tec['aprendices'] if a['id'] == self.ap_cc.id)
        self.assertTrue(ana_tyt['en_alerta_temprana_tyt'])
        resumen = obtener_resumen_ficha_360(self.ficha)
        self.assertEqual(resumen['aprendices_meta_tyt'], 0)
        resumen_t = obtener_resumen_ficha_360(self.ficha_tec)
        self.assertEqual(resumen_t['aprendices_meta_tyt'], 0)
        revisar_hitos()

    def test_separacion_poderes_comite_novedades_y_horas(self):
        self.assertFalse(puede_gestionar_decision_comite(self.inst))
        self.assertTrue(puede_gestionar_decision_comite(self.coord))
        self.assertTrue(puede_gestionar_decision_comite(self.admin))

        rem = crear_borrador(
            self.ficha, self.ap_cc, self.inst.id, [],
            relato='Relato completo de prueba para validar separación de poderes.',
        )
        db.session.commit()
        self._login_staff(self.inst)
        for sufijo in ('citar', 'decidir', 'cerrar'):
            self.assertEqual(
                self.client.post(f'/instructor/comite/remisiones/{rem.id}/{sufijo}', data={}).status_code,
                403,
            )

        # Instructor no puede autorizar novedad ni cambiar su estado
        self.client.post(
            f'/instructor/fichas/{self.ficha.id}/aprendices/{self.ap_cc.id}/novedades',
            data={'tipo': 'traslado', 'fecha_solicitud': '2026-03-01', 'estado': 'aprobada'},
        )
        self.assertEqual(NovedadAprendiz.query.count(), 0)
        nov = NovedadAprendiz(
            ficha_id=self.ficha.id, aprendiz_id=self.ap_cc.id,
            tipo='traslado', fecha_solicitud=date(2026, 3, 1), estado='solicitada',
        )
        db.session.add(nov)
        db.session.commit()
        self.client.post(
            f'/instructor/fichas/{self.ficha.id}/novedades/{nov.id}/estado',
            data={'estado': 'aprobada'},
        )
        db.session.refresh(nov)
        self.assertEqual(nov.estado, 'solicitada')

        # Planta > 42.5 h rechazado y tope estricto; multi-mes OPS suma entre meses
        self.inst.tipo_vinculacion = 'planta'
        self.inst.horas_objetivo = 50.0
        self.colab.tipo_vinculacion = 'contratista'
        self.colab.horas_objetivo = 40.0
        self.colab.contrato_inicio = date(2026, 1, 1)
        self.colab.contrato_fin = date(2026, 12, 31)
        asig_planta_exceso = AsignacionProgramacion(
            ficha_id=self.ficha.id, instructor_id=self.inst.id,
            fecha_inicio=date(2026, 1, 5), fecha_fin=date(2026, 1, 10),
            dias_semana=31, jornada='manana', horas_sesion=9.0,
        )
        asig_ops = AsignacionProgramacion(
            ficha_id=self.ficha.id, instructor_id=self.colab.id,
            fecha_inicio=date(2026, 1, 25), fecha_fin=date(2026, 2, 5),
            dias_semana=31, jornada='manana', horas_sesion=4.0,
        )
        db.session.add_all([asig_planta_exceso, asig_ops])
        db.session.commit()

        bal_planta_vacio = evaluar_balance_instructor(self.inst, [], date(2026, 1, 5), date(2026, 1, 10))
        self.assertEqual(bal_planta_vacio['horas_maximo'], 42.5)
        bal_planta_exceso = evaluar_balance_instructor(
            self.inst, [asig_planta_exceso], date(2026, 1, 5), date(2026, 1, 10),
        )
        self.assertEqual(bal_planta_exceso['estado'], 'exceso_critico')
        bal_ops = evaluar_balance_instructor(self.colab, [asig_ops], date(2026, 1, 1), date(2026, 2, 28))
        self.assertGreater(bal_ops['horas_programadas'], 0)
        self.assertEqual(bal_ops['horas_minimo'], 80.0)

        self._login_staff(self.admin)
        self.client.post(
            f'/admin/instructores/{self.inst.id}/vinculacion',
            data={'tipo_vinculacion': 'planta', 'horas_objetivo': '45'},
        )
        db.session.refresh(self.inst)
        self.assertEqual(self.inst.horas_objetivo, 50.0)


if __name__ == '__main__':
    unittest.main()
