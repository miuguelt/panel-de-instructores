"""Pruebas unitarias y de integración para la Visión General de la Ficha (Ficha 360)."""

from datetime import date, datetime, timedelta
import tempfile
import unittest

from app import create_app, db
from app.models.ficha import Ficha
from app.models.ficha_instructor import FichaInstructor
from app.models.instructor import Instructor
from app.models.aprendiz import Aprendiz
from app.models.asistencia import SesionAsistencia, RegistroAsistencia
from app.models.tarea import Tarea, Entrega, MODALIDAD_EVIDENCIA
from app.models.alertas import Alerta, ConfiguracionAlertas, PlanMejoramiento
from app.models.aseo import TurnoAseo
from app.models.juicio import JuicioEvaluativo
from app.models.observador import NotaObservador
from app.services.estado_ficha import fecha_local
from app.models.corte import Corte
from app.models.grupo import Grupo
from app.services.resumen_ficha import calcular_semaforo, obtener_resumen_ficha_360


class VisionGeneralTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.app = create_app({
            'TESTING': True,
            'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
            'SQLALCHEMY_ENGINE_OPTIONS': {},
            'UPLOAD_FOLDER': self.tmp_dir.name,
            'WTF_CSRF_ENABLED': False,
            'RATELIMIT_ENABLED': False,
        })
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()

        # Instructor principal
        self.instructor = Instructor(
            nombre='Carlos Instructor',
            correo='carlos@sena.edu.co',
            rol='instructor',
        )
        self.instructor.set_password('clave123')

        # Instructor ajeno
        self.otro_instructor = Instructor(
            nombre='Maria Ajena',
            correo='maria@sena.edu.co',
            rol='instructor',
        )
        self.otro_instructor.set_password('clave123')

        db.session.add_all([self.instructor, self.otro_instructor])
        db.session.flush()

        # Ficha de prueba
        self.ficha = Ficha(
            codigo='2890123',
            codigo_ficha='2890123',
            codigo_programa='228118',
            nombre_programa='Análisis y Desarrollo de Software',
            instructor_id=self.instructor.id,
            fecha_inicio=date.today() - timedelta(days=60),
            fecha_fin=date.today() + timedelta(days=180),
            duracion_productiva_meses=6,
        )
        db.session.add(self.ficha)
        db.session.flush()

        db.session.add(FichaInstructor(ficha_id=self.ficha.id, instructor_id=self.instructor.id))

        # Aprendices
        self.ap1 = Aprendiz(
            ficha_id=self.ficha.id,
            documento='1001',
            nombre='Juan',
            apellidos='Perez',
            estado='EN_FORMACION',
        )
        self.ap2 = Aprendiz(
            ficha_id=self.ficha.id,
            documento='1002',
            nombre='Ana',
            apellidos='Gomez',
            estado='EN_FORMACION',
        )
        self.ap3 = Aprendiz(
            ficha_id=self.ficha.id,
            documento='1003',
            nombre='Pedro',
            apellidos='Cancelado',
            estado='CANCELADO',
        )
        db.session.add_all([self.ap1, self.ap2, self.ap3])
        db.session.flush()

        # Tareas
        self.tarea = Tarea(
            ficha_id=self.ficha.id,
            instructor_id=self.instructor.id,
            titulo='Taller de Base de Datos',
            descripcion='Modelo entidad relacion',
            modalidad=MODALIDAD_EVIDENCIA,
            fecha_limite=datetime.utcnow() + timedelta(days=5),
        )
        db.session.add(self.tarea)
        db.session.flush()

        # Entrega pendiente de calificar
        self.entrega = Entrega(
            tarea_id=self.tarea.id,
            aprendiz_id=self.ap1.id,
            calificada=False,
            estado_revision='pendiente',
            archivo_url='evidencias/taller.pdf',
        )
        db.session.add(self.entrega)

        # Inasistencias (Juan tiene fallas para semáforo)
        sesion = SesionAsistencia(
            ficha_id=self.ficha.id,
            fecha=date.today() - timedelta(days=2),
        )
        db.session.add(sesion)
        db.session.flush()

        reg1 = RegistroAsistencia(
            sesion_id=sesion.id,
            aprendiz_id=self.ap1.id,
            estado='FALTA',
        )
        reg2 = RegistroAsistencia(
            sesion_id=sesion.id,
            aprendiz_id=self.ap2.id,
            estado='ASISTE',
        )
        db.session.add_all([reg1, reg2])

        # Turno de aseo de hoy (día en Colombia, no en UTC)
        self.turno = TurnoAseo(
            ficha_id=self.ficha.id,
            fecha=fecha_local(datetime.utcnow()),
            aprendiz_1_id=self.ap1.id,
            aprendiz_2_id=self.ap2.id,
            estado='programado',
            completado_1=False,
            completado_2=False,
        )
        db.session.add(self.turno)

        # Juicio evaluativo
        juicio1 = JuicioEvaluativo(
            ficha_id=self.ficha.id,
            aprendiz_id=self.ap1.id,
            competencia='Construir algoritmos',
            resultado_aprendizaje='RAP 1',
            juicio='APROBADO',
            huella='huella-test-1',
        )
        juicio2 = JuicioEvaluativo(
            ficha_id=self.ficha.id,
            aprendiz_id=self.ap2.id,
            competencia='Construir algoritmos',
            resultado_aprendizaje='RAP 1',
            juicio='POR EVALUAR',
            huella='huella-test-2',
        )
        db.session.add_all([juicio1, juicio2])

        # Alerta activa
        alerta = Alerta(
            ficha_id=self.ficha.id,
            aprendiz_id=self.ap1.id,
            titulo='Inasistencia reiterada',
            mensaje='El aprendiz superó el límite de fallas.',
            estado='activa',
            nivel='amarilla',
        )
        db.session.add(alerta)

        db.session.commit()
        self.client = self.app.test_client()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()
        self.tmp_dir.cleanup()

    def _login(self, correo='carlos@sena.edu.co', password='clave123'):
        return self.client.post('/login', data={'correo': correo, 'password': password}, follow_redirects=True)

    def test_servicio_obtener_resumen_ficha_360(self):
        resumen = obtener_resumen_ficha_360(self.ficha)
        self.assertIsNotNone(resumen)
        self.assertEqual(resumen['total_aprendices'], 2)  # Solo activos
        self.assertEqual(resumen['total_aprendices_general'], 3)
        self.assertEqual(resumen['num_entregas_pendientes'], 1)
        self.assertEqual(len(resumen['alertas_activas']), 1)
        self.assertIsNotNone(resumen['turno_aseo_hoy'])
        self.assertEqual(resumen['juicios_totales'], 2)
        self.assertEqual(resumen['juicios_aprobados'], 1)
        self.assertEqual(resumen['pct_juicios'], 50)

    def test_ruta_vision_general_autorizada(self):
        self._login()
        res = self.client.get(f'/instructor/fichas/{self.ficha.id}')
        self.assertEqual(res.status_code, 200)
        contenido = res.get_data(as_text=True)
        self.assertIn('Visión general', contenido)
        self.assertIn('2890123', contenido)
        self.assertIn('Análisis y Desarrollo de Software', contenido)
        self.assertIn('Atención inmediata', contenido)
        self.assertIn('Entregas por calificar', contenido)
        self.assertIn('Aseo de hoy', contenido)
        self.assertIn('vision-timeline', contenido)
        self.assertIn('Inicio lectiva', contenido)
        self.assertIn('Fase real (RAPs)', contenido)

    def test_resumen_expone_hoy_y_tarea_sin_fecha_no_rompe(self):
        resumen = obtener_resumen_ficha_360(self.ficha, instructor_id=self.instructor.id)
        self.assertIsInstance(resumen['hoy'], date)
        self._login()
        res = self.client.get(f'/instructor/fichas/{self.ficha.id}')
        self.assertEqual(res.status_code, 200)

    def test_ruta_vision_general_alias_resumen(self):
        self._login()
        res = self.client.get(f'/instructor/fichas/{self.ficha.id}/resumen')
        self.assertEqual(res.status_code, 200)
        self.assertIn('Atención inmediata', res.get_data(as_text=True))

    def test_instructor_no_autorizado_es_bloqueado(self):
        self._login(correo='maria@sena.edu.co')
        res = self.client.get(f'/instructor/fichas/{self.ficha.id}', follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        # Redirige a fichas por falta de permisos
        self.assertIn('Ficha no encontrada o sin permisos de acceso', res.get_data(as_text=True))

    def test_redireccion_desde_dashboard_con_ficha_id(self):
        self._login()
        res = self.client.get(f'/instructor/?ficha_id={self.ficha.id}', follow_redirects=False)
        self.assertEqual(res.status_code, 302)
        self.assertIn(f'/instructor/fichas/{self.ficha.id}', res.headers.get('Location'))

    def test_modal_raps_vencidos_renderizado(self):
        self._login()
        res = self.client.get(f'/instructor/fichas/{self.ficha.id}')
        self.assertEqual(res.status_code, 200)
        contenido = res.get_data(as_text=True)
        self.assertIn('modal-raps-vencidos', contenido)
        self.assertIn('Resultados de Aprendizaje Vencidos por Calificar', contenido)
        self.assertIn('btnCopiarRapsModal', contenido)
        self.assertIn('rapsFaseTabs', contenido)

    def test_acordeon_fases_y_tracker_renderizado(self):
        """Verifica que el acordeón de fases y el componente tracker se rendericen plenamente."""
        self._login()
        res = self.client.get(f'/instructor/fichas/{self.ficha.id}')
        self.assertEqual(res.status_code, 200)
        contenido = res.get_data(as_text=True)

        # 1. Estructura del acordeón elegante
        self.assertIn('ficha-phase-details', contenido)
        self.assertIn('vision-phase-accordion', contenido)
        self.assertIn('Desglose de fases del proyecto formativo', contenido)
        self.assertIn('Ver fases', contenido)

        # 2. Componente Tracker renderizado dentro del contenido
        self.assertIn('ficha-fases-tracker', contenido)
        self.assertIn('fases-stepper', contenido)
        self.assertIn('fases-corte-banner', contenido)
        self.assertIn('fases-veredicto-caption', contenido)
        self.assertIn('ANÁLISIS', contenido.upper())
        self.assertIn('PLANEACIÓN', contenido.upper())

    # ── Fase 1: datos correctos ────────────────────────────────────────────

    def _corte(self, nombre='Corte 1', estado=None):
        corte = Corte(ficha_id=self.ficha.id, instructor_id=self.instructor.id, nombre=nombre)
        if estado:
            corte.estado = estado
        db.session.add(corte)
        db.session.flush()
        return corte

    def test_hoy_es_el_dia_en_colombia_y_no_en_utc(self):
        # 03:00 UTC del 9 de diciembre son las 22:00 del 8 en Bogotá.
        resumen = obtener_resumen_ficha_360(self.ficha, ahora=datetime(2026, 12, 9, 3, 0))
        self.assertEqual(resumen['hoy'], date(2026, 12, 8))

    def test_turno_de_aseo_usa_el_dia_local(self):
        self.turno.fecha = date(2026, 12, 8)
        db.session.commit()
        resumen = obtener_resumen_ficha_360(self.ficha, ahora=datetime(2026, 12, 9, 3, 0))
        self.assertIsNotNone(resumen['turno_aseo_hoy'])

    def test_dias_de_espera_y_de_vencimiento_en_dia_local(self):
        ahora = datetime(2026, 12, 9, 3, 0)  # 8 de diciembre en Bogotá
        self.entrega.fecha_entrega = datetime(2026, 12, 6, 15, 0)
        self.tarea.fecha_limite = datetime(2026, 12, 10, 4, 0)  # 9 de diciembre en Bogotá
        db.session.commit()
        resumen = obtener_resumen_ficha_360(self.ficha, ahora=ahora)
        self.assertEqual(resumen['dias_espera_entregas'][self.entrega.id], 2)
        self.assertEqual(resumen['dias_para_vencer'][self.tarea.id], 1)

    def test_cumplimiento_de_entregas_no_supera_el_cien_por_ciento(self):
        # La entrega de un aprendiz cancelado no suma.
        db.session.add_all([
            Entrega(tarea_id=self.tarea.id, aprendiz_id=self.ap3.id, archivo_url='x.pdf'),
            Entrega(tarea_id=self.tarea.id, aprendiz_id=self.ap2.id, archivo_url='y.pdf'),
        ])
        db.session.commit()
        resumen = obtener_resumen_ficha_360(self.ficha)
        self.assertEqual(resumen['total_entregas_recibidas'], 2)
        self.assertEqual(resumen['entregas_esperadas'], 2)
        self.assertEqual(resumen['pct_entregas_global'], 100)

        # Con un corte sin entregas propias, las de otros periodos no cuentan.
        corte = self._corte()
        db.session.add(Tarea(
            ficha_id=self.ficha.id, instructor_id=self.instructor.id, corte_id=corte.id,
            titulo='Tarea nueva', modalidad=MODALIDAD_EVIDENCIA,
        ))
        db.session.commit()
        del_corte = obtener_resumen_ficha_360(self.ficha, corte_id=corte.id)
        self.assertEqual(del_corte['total_entregas_recibidas'], 0)
        self.assertEqual(del_corte['pct_entregas_global'], 0)

    def test_cumplimiento_de_entregas_parcial_y_sin_tareas(self):
        resumen = obtener_resumen_ficha_360(self.ficha)
        self.assertEqual((resumen['total_entregas_recibidas'], resumen['entregas_esperadas']), (1, 2))
        self.assertEqual(resumen['pct_entregas_global'], 50)

        Entrega.query.delete()
        Tarea.query.delete()
        db.session.commit()
        resumen = obtener_resumen_ficha_360(self.ficha)
        self.assertIsNone(resumen['pct_entregas_global'])
        self.assertEqual(resumen['entregas_esperadas'], 0)

    def test_corte_limita_entregas_pendientes_y_tareas(self):
        corte = self._corte()
        tarea_corte = Tarea(
            ficha_id=self.ficha.id, instructor_id=self.instructor.id, corte_id=corte.id,
            titulo='Tarea del corte', modalidad=MODALIDAD_EVIDENCIA,
            fecha_limite=datetime.utcnow() + timedelta(days=2),
        )
        db.session.add(tarea_corte)
        db.session.flush()
        db.session.add(Entrega(tarea_id=tarea_corte.id, aprendiz_id=self.ap2.id, archivo_url='c.pdf'))
        db.session.commit()

        general = obtener_resumen_ficha_360(self.ficha)
        self.assertEqual(general['num_entregas_pendientes'], 2)
        self.assertEqual(general['tareas_totales'], 2)

        del_corte = obtener_resumen_ficha_360(self.ficha, corte_id=corte.id)
        self.assertEqual(del_corte['num_entregas_pendientes'], 1)
        self.assertEqual(del_corte['entregas_pendientes'][0].tarea_id, tarea_corte.id)
        self.assertEqual(del_corte['tareas_totales'], 1)
        self.assertEqual([t.id for t in del_corte['tareas_proximas_vencer']], [tarea_corte.id])
        self.assertEqual(del_corte['entregas_esperadas'], 2)
        self.assertEqual(del_corte['total_entregas_recibidas'], 1)

    def test_tareas_proximas_solo_dentro_de_quince_dias(self):
        lejana = Tarea(
            ficha_id=self.ficha.id, instructor_id=self.instructor.id, titulo='Lejana',
            modalidad=MODALIDAD_EVIDENCIA, fecha_limite=datetime.utcnow() + timedelta(days=40),
        )
        vencida = Tarea(
            ficha_id=self.ficha.id, instructor_id=self.instructor.id, titulo='Vencida',
            modalidad=MODALIDAD_EVIDENCIA, fecha_limite=datetime.utcnow() - timedelta(days=1),
        )
        sin_fecha = Tarea(
            ficha_id=self.ficha.id, instructor_id=self.instructor.id, titulo='Sin fecha',
            modalidad=MODALIDAD_EVIDENCIA,
        )
        db.session.add_all([lejana, vencida, sin_fecha])
        db.session.commit()
        resumen = obtener_resumen_ficha_360(self.ficha)
        self.assertEqual([t.id for t in resumen['tareas_proximas_vencer']], [self.tarea.id])

    def test_motivos_del_semaforo(self):
        config = ConfiguracionAlertas(ficha_id=self.ficha.id, umbral_rojo=1, umbral_amarillo=1)
        stats, _ = calcular_semaforo(self.ficha.id, [self.ap1, self.ap2], config)
        self.assertEqual(stats[self.ap1.id]['nivel'], 'rojo')
        self.assertEqual(stats[self.ap1.id]['motivos'], ['asistencia'])
        self.assertEqual(stats[self.ap2.id]['nivel'], 'verde')
        self.assertEqual(stats[self.ap2.id]['motivos'], [])

        db.session.add(Tarea(
            ficha_id=self.ficha.id, instructor_id=self.instructor.id, titulo='Vencida',
            modalidad=MODALIDAD_EVIDENCIA, fecha_limite=datetime.utcnow() - timedelta(days=1),
        ))
        db.session.commit()
        stats, _ = calcular_semaforo(self.ficha.id, [self.ap1, self.ap2], config)
        # El motivo que llegó a rojo va primero.
        self.assertEqual(stats[self.ap1.id]['motivos'], ['asistencia', 'entregas'])
        self.assertEqual(stats[self.ap2.id]['nivel'], 'amarillo')
        self.assertEqual(stats[self.ap2.id]['motivos'], ['entregas'])

    def test_motivo_entregas_en_rojo_precede_a_asistencia_en_amarillo(self):
        config = ConfiguracionAlertas(ficha_id=self.ficha.id, umbral_rojo=5, umbral_amarillo=1)
        for i in range(3):
            db.session.add(Tarea(
                ficha_id=self.ficha.id, instructor_id=self.instructor.id, titulo=f'Vencida {i}',
                modalidad=MODALIDAD_EVIDENCIA, fecha_limite=datetime.utcnow() - timedelta(days=1),
            ))
        db.session.commit()
        stats, _ = calcular_semaforo(self.ficha.id, [self.ap1], config)
        self.assertEqual(stats[self.ap1.id]['nivel'], 'rojo')
        self.assertEqual(stats[self.ap1.id]['motivos'], ['entregas', 'asistencia'])

    # ── Fase 2: experiencia en la página ──────────────────────────────────

    def test_accion_principal_prioriza_lo_urgente(self):
        self._login()
        contenido = self.client.get(f'/instructor/fichas/{self.ficha.id}').get_data(as_text=True)
        self.assertIn('vision-accion-principal', contenido)
        self.assertIn('Calificar 1 entrega', contenido)

        db.session.add(ConfiguracionAlertas(ficha_id=self.ficha.id, umbral_rojo=1, umbral_amarillo=1))
        db.session.commit()
        contenido = self.client.get(f'/instructor/fichas/{self.ficha.id}').get_data(as_text=True)
        self.assertIn('Revisar 1 aprendiz en riesgo', contenido)
        self.assertIn('Inasistencia', contenido)

    def test_accion_principal_sin_urgencias(self):
        Entrega.query.delete()
        db.session.commit()
        self._login()
        contenido = self.client.get(f'/instructor/fichas/{self.ficha.id}').get_data(as_text=True)
        self.assertIn('Tomar asistencia', contenido)

    def test_recomendacion_que_repite_el_semaforo_no_se_muestra(self):
        db.session.add(ConfiguracionAlertas(ficha_id=self.ficha.id, umbral_rojo=1, umbral_amarillo=1))
        db.session.commit()
        resumen = obtener_resumen_ficha_360(self.ficha)
        ids = [r.id for r in resumen['recomendaciones']]
        self.assertIn(f'semaforo_rojo_ficha_{self.ficha.id}', ids)
        self._login()
        contenido = self.client.get(f'/instructor/fichas/{self.ficha.id}').get_data(as_text=True)
        self.assertNotIn('en semáforo rojo', contenido)

    def test_selector_de_corte_sin_javascript_en_linea(self):
        self._corte()
        db.session.commit()
        self._login()
        contenido = self.client.get(f'/instructor/fichas/{self.ficha.id}').get_data(as_text=True)
        self.assertNotIn('onchange=', contenido)
        self.assertIn('data-autosubmit', contenido)
        self.assertIn('js/vision_general.js', contenido)

    def test_todo_el_periodo_no_vuelve_al_corte_activo(self):
        corte = self._corte()
        db.session.commit()
        self._login()
        por_defecto = self.client.get(f'/instructor/fichas/{self.ficha.id}').get_data(as_text=True)
        self.assertIn('cubren toda la ficha', por_defecto)
        self.assertIn(f'value="{corte.id}" selected', por_defecto)

        todo = self.client.get(f'/instructor/fichas/{self.ficha.id}?corte_id=').get_data(as_text=True)
        self.assertNotIn('cubren toda la ficha', todo)
        self.assertNotIn(f'value="{corte.id}" selected', todo)

        elegido = self.client.get(f'/instructor/fichas/{self.ficha.id}?corte_id={corte.id}').get_data(as_text=True)
        self.assertIn('cubren toda la ficha', elegido)

    def test_aprendices_en_seguimiento_se_listan(self):
        db.session.add(ConfiguracionAlertas(ficha_id=self.ficha.id, umbral_rojo=9, umbral_amarillo=1))
        db.session.commit()
        self._login()
        contenido = self.client.get(f'/instructor/fichas/{self.ficha.id}').get_data(as_text=True)
        self.assertIn('1 aprendiz en seguimiento', contenido)
        self.assertIn('Perez, Juan', contenido)

    def test_cronograma_marca_el_proximo_hito(self):
        self._login()
        contenido = self.client.get(f'/instructor/fichas/{self.ficha.id}').get_data(as_text=True)
        self.assertEqual(contenido.count('aria-current="step"'), 1)
        self.assertIn('vision-timeline-faltan', contenido)

    def test_ficha_sin_aprendices_oculta_aseo_y_propone_cargarlos(self):
        TurnoAseo.query.delete()
        RegistroAsistencia.query.delete()
        Entrega.query.delete()
        JuicioEvaluativo.query.delete()
        Alerta.query.delete()
        Aprendiz.query.delete()
        db.session.commit()
        self._login()
        res = self.client.get(f'/instructor/fichas/{self.ficha.id}')
        self.assertEqual(res.status_code, 200)
        contenido = res.get_data(as_text=True)
        self.assertNotIn('Aseo de hoy', contenido)
        self.assertIn('Cargar aprendices', contenido)
        self.assertIn('Primeros pasos en esta ficha', contenido)

    def test_jerarquia_de_encabezados(self):
        self._login()
        contenido = self.client.get(f'/instructor/fichas/{self.ficha.id}').get_data(as_text=True)
        inicio = contenido.index('class="vision-general"')
        cuerpo = contenido[inicio:]
        self.assertIn('Detalle académico y operativo', cuerpo)
        self.assertIn('<h3 class="urgent-card-title"', cuerpo)
        self.assertNotIn('<strong class="urgent-card-title"', cuerpo)

    def test_tarea_grupal_solo_espera_a_sus_integrantes(self):
        grupo = Grupo(ficha_id=self.ficha.id, nombre='Equipo uno', activo=True)
        db.session.add(grupo)
        db.session.flush()
        grupo.aprendices.append(self.ap1)
        grupal = Tarea(
            ficha_id=self.ficha.id, instructor_id=self.instructor.id, titulo='Proyecto grupal',
            modalidad=MODALIDAD_EVIDENCIA, es_grupal=True,
            fecha_limite=datetime.utcnow() - timedelta(days=1),
        )
        db.session.add(grupal)
        db.session.flush()
        grupal.grupos.append(grupo)
        db.session.add(Entrega(tarea_id=grupal.id, aprendiz_id=self.ap1.id, grupo_id=grupo.id, archivo_url='g.pdf'))
        db.session.commit()

        resumen = obtener_resumen_ficha_360(self.ficha)
        # Tarea individual: 2 esperadas, 1 recibida. Tarea grupal: solo ap1, recibida.
        self.assertEqual(resumen['entregas_esperadas'], 3)
        self.assertEqual(resumen['total_entregas_recibidas'], 2)
        # ap2 no integra el grupo: la tarea grupal vencida no le cuenta como pendiente.
        stats, _ = calcular_semaforo(self.ficha.id, [self.ap2], ConfiguracionAlertas(ficha_id=self.ficha.id))
        self.assertEqual(stats[self.ap2.id]['tareas_pendientes'], 0)

    def test_entrega_rechazada_cuenta_como_pendiente(self):
        self.entrega.estado_revision = 'rechazada'
        db.session.commit()
        stats, _ = calcular_semaforo(self.ficha.id, [self.ap1], ConfiguracionAlertas(ficha_id=self.ficha.id))
        self.assertEqual(stats[self.ap1.id]['tareas_pendientes'], 1)
        self.assertIn('entregas', stats[self.ap1.id]['motivos'])

    def test_juicio_sin_competencia_no_crea_competencia_critica(self):
        db.session.add(JuicioEvaluativo(
            ficha_id=self.ficha.id, aprendiz_id=self.ap2.id, competencia='  ',
            resultado_aprendizaje='RAP 2', juicio='APROBADO', huella='huella-test-3',
        ))
        db.session.commit()
        resumen = obtener_resumen_ficha_360(self.ficha)
        self.assertEqual(resumen['juicios_totales'], 3)
        self.assertEqual([c['nombre'] for c in resumen['competencias_criticas']], ['Construir algoritmos'])

    # --- Panorama: datos generales, diagrama de tiempos, indicadores y Saber TyT ---

    def _pagina(self):
        self._login()
        respuesta = self.client.get(f'/instructor/fichas/{self.ficha.id}')
        self.assertEqual(respuesta.status_code, 200)
        return respuesta.get_data(as_text=True)

    def test_datos_generales_van_antes_de_la_atencion_inmediata(self):
        from app.services.periodo_formacion import obtener_periodo_formacion
        from app.tyt.calculo import _tiempo
        contenido = self._pagina()
        crono = obtener_periodo_formacion(self.ficha, hoy=fecha_local(datetime.now()))
        hito = _tiempo(crono['inicio_lectiva'], crono['fin_lectiva'], fecha_local(datetime.now()))['fecha_hito']

        datos = contenido.index('id="datos-generales-title"')
        self.assertLess(contenido.index('</header>'), datos)
        self.assertLess(datos, contenido.index('class="urgent-panel"'))
        bloque = contenido[datos:contenido.index('class="urgent-panel"')]
        self.assertIn('Aprendices activos', bloque)
        self.assertIn('Hito 70 % Saber TyT', bloque)
        self.assertIn(hito.strftime('%d/%m/%Y'), bloque)
        self.assertIn(crono['fin_productiva'].strftime('%d/%m/%Y'), bloque)
        self.assertIn(f'href="/instructor/fichas/{self.ficha.id}/aprendices"', bloque)

    def test_diagrama_de_tiempos_incluye_el_hito_tyt(self):
        from app.services.periodo_formacion import obtener_periodo_formacion
        from app.tyt.calculo import _tiempo
        hoy = fecha_local(datetime.now())
        crono = obtener_periodo_formacion(self.ficha, hoy=hoy)
        hito = _tiempo(crono['inicio_lectiva'], crono['fin_lectiva'], hoy)['fecha_hito']
        contenido = self._pagina()
        diagrama = contenido[contenido.index('class="vision-tiempos"'):contenido.index('id="indicadores-title"')]
        self.assertIn('Diagrama de tiempos', diagrama)
        self.assertIn('vision-tiempos-seg is-lectiva', diagrama)
        self.assertIn('vision-tiempos-seg is-productiva', diagrama)
        self.assertIn('vision-tiempos-marca is-hito', diagrama)
        self.assertIn('Tiempo transcurrido de la etapa lectiva', diagrama)
        self.assertRegex(diagrama, r'Hito 70 % TyT[^<]*(<span class="sr-only"> \(cumplido\)</span>)?</span>\s*<strong>'
                         + hito.strftime('%d/%m/%Y'))

    def test_indicadores_llevan_a_cada_modulo(self):
        contenido = self._pagina()
        inicio = contenido.index('class="vision-indicadores"')
        indicadores = contenido[inicio:contenido.index('</ul>', inicio)]
        fid = self.ficha.id
        for destino in (f'/instructor/fichas/{fid}/asistencia', f'/instructor/fichas/{fid}/tareas',
                        f'/instructor/fichas/{fid}/seguimiento-tyt', f'/instructor/fichas/{fid}/juicios',
                        f'/instructor/fichas/{fid}/aprendices'):
            self.assertIn(f'href="{destino}', indicadores, destino)
        self.assertIn('Aprendices por estado en SOFIA Plus', indicadores)
        self.assertIn('Tendencia de las últimas sesiones', indicadores)

    def test_raps_vencidos_abren_el_detalle(self):
        from unittest.mock import patch
        fases = {'disponible': False, 'desfase_fases': 0, 'fase_esperada': None, 'fase_real': None,
                 'resumen_raps': {'raps_vencidos_pendientes': 3, 'raps_vencidos_detalle': []}}
        with patch('app.services.resumen_ficha.obtener_seguimiento_fases_dashboard', return_value=fases):
            contenido = self._pagina()
        self.assertRegex(contenido, r'<button type="button" class="vision-indicador" data-abrir-modal="modal-raps-vencidos">')
        self.assertIn('RAPs vencidos sin aprobar', contenido)

    def test_resumen_tyt_con_juicios(self):
        contenido = self._pagina()
        tyt = contenido[contenido.index('id="vision-tyt-title"'):]
        self.assertIn('Resultados aprobados · promedio del grupo', tyt)
        self.assertIn('al 70 % aprobado', tyt)
        self.assertIn(f'href="/instructor/fichas/{self.ficha.id}/seguimiento-tyt"', tyt)

    def test_resumen_tyt_sin_juicios_propone_cargarlos(self):
        JuicioEvaluativo.query.delete()
        db.session.commit()
        tyt = self._pagina()
        tyt = tyt[tyt.index('id="vision-tyt-title"'):]
        self.assertIn('Sin resultados para calcular el avance TyT', tyt)
        self.assertIn(f'href="/instructor/fichas/{self.ficha.id}/juicios"', tyt)

    def test_resumen_tyt_con_error_ofrece_reintentar(self):
        from unittest.mock import patch
        with patch('app.tyt.vistas._obtener_seguimiento_solicitud', side_effect=RuntimeError('caida')):
            contenido = self._pagina()
        tyt = contenido[contenido.index('id="vision-tyt-title"'):]
        self.assertIn('No pudimos consultar el progreso TyT', tyt)

    def test_ficha_sin_fechas_no_inventa_el_diagrama(self):
        self.ficha.fecha_inicio = None
        self.ficha.fecha_fin = None
        db.session.commit()
        contenido = self._pagina()
        datos = contenido[contenido.index('id="datos-generales-title"'):contenido.index('class="urgent-panel"')]
        self.assertGreaterEqual(datos.count('Sin datos'), 3)
        self.assertIn('Fechas pendientes', datos)
        self.assertNotIn('vision-tiempos-track', contenido)
        self.assertIn('Configura las fechas de inicio y fin de la ficha para calcular el hito del 70 %', contenido)
