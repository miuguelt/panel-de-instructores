"""Alertas normativas de horas para funcionarios de planta y contratistas OPS."""

import io
import unittest
from datetime import date, timedelta

from openpyxl import load_workbook

from app import create_app, db
from app.models import (
    AsignacionProgramacion,
    CambioProgramacion,
    EquipoEjecutor,
    Ficha,
    Instructor,
    Notificacion,
)
from app.models.instructor import VINCULACION_CONTRATISTA, VINCULACION_PLANTA
from app.services import programacion_instructores as pi
from app.services.coordinacion_notificaciones import (
    _debe_notificar_balance,
    capturar_estados_horas,
    notificar_desbalance_horas,
)
from app.services.programacion_copia import copiar_programacion_periodo
from app.services.programacion_excel import exportar_programacion_xlsx
from app.services.programacion_horas import (
    ESTADO_HORAS_BAJO,
    ESTADO_HORAS_CUMPLE,
    ESTADO_HORAS_EXCESO_CRITICO,
    ESTADO_HORAS_FUERA_VIGENCIA,
    ESTADO_HORAS_PASADO,
    ESTADO_HORAS_SIN_DEFINIR,
    ESTADO_HORAS_SIN_DIAS,
    evaluar_balance_instructor,
    evaluar_mes_contratista,
    evaluar_semana_planta,
    formatear_horas,
    horas_de_asignacion,
    horas_en_rango,
    periodos_afectados_por_rango,
    proyectar_cambio_horas,
    rango_consulta_horas,
)

# Semana normal sin festivos: lunes 02/11/2026 al sábado 07/11/2026? (2 nov es Todos los Santos festivo!)
# Usamos lunes 09/11/2026 al sábado 14/11/2026 (5 días hábiles L–V) y lunes 16/11/2026 (festivo, 4 días L–V).
LUNES_NORMAL = date(2026, 11, 9)
VIERNES_NORMAL = date(2026, 11, 13)
SABADO_NORMAL = date(2026, 11, 14)
LUNES_FESTIVO = date(2026, 11, 16)
SABADO_FESTIVO = date(2026, 11, 21)


class BaseAlertasHoras(unittest.TestCase):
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

        self.equipo = EquipoEjecutor(nombre='Sistemas')
        db.session.add(self.equipo)
        db.session.flush()

        self.coord = self._crear_usuario('Coordinadora', 'coord', rol='coordinacion', equipo=None)
        self.lider = self._crear_usuario(
            'Líder Sistemas', 'lider', rol='colaborador', equipo=self.equipo,
            tipo_vinculacion=VINCULACION_PLANTA,
        )
        self.equipo.lider_id = self.lider.id
        self.planta = self._crear_usuario(
            'Paula Planta', 'paula', equipo=self.equipo,
            tipo_vinculacion=VINCULACION_PLANTA,
        )
        self.ops = self._crear_usuario(
            'Carlos OPS', 'carlos', equipo=self.equipo,
            tipo_vinculacion=VINCULACION_CONTRATISTA,
            horas_objetivo=80.0,
        )
        self.sin_vinc = self._crear_usuario('Sofía Sin Definir', 'sofia', equipo=self.equipo)
        self.ficha = Ficha(
            codigo='2901001', nombre_programa='ADSO',
            instructor_id=self.planta.id, equipo_id=self.equipo.id,
        )
        self.ficha2 = Ficha(
            codigo='2901002', nombre_programa='ADSO',
            instructor_id=self.planta.id, equipo_id=self.equipo.id,
        )
        db.session.add_all([self.ficha, self.ficha2])
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _crear_usuario(self, nombre, usuario, rol='colaborador', equipo=None, perfil_completo=True, **extra):
        inst = Instructor(
            nombre=nombre,
            correo=f'{usuario}@sena.edu.co',
            rol=rol,
            equipo_id=equipo.id if equipo else None,
            perfil_completo=perfil_completo,
            **extra,
        )
        inst.set_password('Clave123!')
        db.session.add(inst)
        db.session.flush()
        return inst

    def _login(self, usuario):
        self.client.post('/logout', follow_redirects=False)
        return self.client.post('/login', data={
            'correo': f'{usuario}@sena.edu.co',
            'password': 'Clave123!',
        }, follow_redirects=False)

    def _asignar(self, instructor, ficha, inicio, fin, *, jornada='manana', mascara=0b011111, horas_sesion=None):
        a = AsignacionProgramacion(
            instructor_id=instructor.id,
            ficha_id=ficha.id,
            fecha_inicio=inicio,
            fecha_fin=fin,
            dias_semana=mascara,
            jornada=jornada,
            horas_sesion=horas_sesion,
            creado_por_id=self.coord.id,
        )
        db.session.add(a)
        db.session.flush()
        return a


class MotorHorasTest(BaseAlertasHoras):
    def test_propiedades_modelos_y_parseo_horas_sesion(self):
        self.assertEqual(self.planta.vinculacion_etiqueta, 'Funcionario de planta')
        self.assertTrue(self.planta.es_planta)
        self.assertFalse(self.planta.es_contratista)
        self.assertEqual(self.planta.horas_objetivo_efectivas, 32.0)

        self.assertEqual(self.ops.vinculacion_etiqueta, 'Contratista (OPS)')
        self.assertTrue(self.ops.es_contratista)
        self.assertEqual(self.ops.horas_objetivo_efectivas, 80.0)

        self.assertEqual(self.sin_vinc.vinculacion_etiqueta, 'Sin definir')
        self.assertIsNone(self.sin_vinc.horas_objetivo_efectivas)

        a_std = self._asignar(self.planta, self.ficha, LUNES_NORMAL, VIERNES_NORMAL, jornada='noche')
        self.assertEqual(a_std.horas_sesion_efectivas, 4.0)
        self.assertEqual(horas_de_asignacion(a_std), 4.0)

        a_custom = self._asignar(self.planta, self.ficha, LUNES_NORMAL, VIERNES_NORMAL, jornada='manana', horas_sesion=7.5)
        self.assertEqual(a_custom.horas_sesion_efectivas, 7.5)
        self.assertEqual(horas_de_asignacion(a_custom), 7.5)

        self.assertEqual(formatear_horas(None), '—')
        self.assertEqual(formatear_horas(32.0), '32 h')
        self.assertEqual(formatear_horas(25.6), '25,6 h')

        self.assertIsNone(pi.parsear_horas_sesion(''))
        self.assertEqual(pi.parsear_horas_sesion('6,5'), 6.5)
        with self.assertRaises(pi.ErrorProgramacion):
            pi.parsear_horas_sesion('abc')
        with self.assertRaises(pi.ErrorProgramacion):
            pi.parsear_horas_sesion('25')
        with self.assertRaises(pi.ErrorProgramacion):
            pi.parsear_horas_sesion(True)
        with self.assertRaises(pi.ErrorProgramacion):
            pi.parsear_horas_sesion('0')

        validado = pi.validar_datos({
            'instructor_id': self.planta.id,
            'ficha_id': self.ficha.id,
            'modo': 'dia',
            'fecha_inicio': LUNES_NORMAL.isoformat(),
            'jornada': 'tarde',
            'horas_sesion': '5,5',
        })
        self.assertEqual(validado['horas_sesion'], 5.5)

    def test_planta_semana_normal_festivo_sabado_y_exceso_critico(self):
        # 5 días * 6 h = 30 h -> bajo de horas vs 32 h directas
        a1 = self._asignar(self.planta, self.ficha, LUNES_NORMAL, VIERNES_NORMAL, jornada='manana')
        ev_bajo = evaluar_semana_planta(self.planta, [a1], LUNES_NORMAL)
        self.assertEqual(ev_bajo['estado'], ESTADO_HORAS_BAJO)
        self.assertEqual(ev_bajo['horas_programadas'], 30.0)
        self.assertEqual(ev_bajo['diferencia'], -2.0)
        self.assertIn('0642/2004', ev_bajo['norma_corta'])

        # Sábado 4 h suma -> 34 h -> pasado de horas (> 32 h, <= 42.5 h)
        a_sab = self._asignar(self.planta, self.ficha, SABADO_NORMAL, SABADO_NORMAL, jornada='noche', mascara=1 << 5)
        ev_pasado = evaluar_semana_planta(self.planta, [a1, a_sab], LUNES_NORMAL)
        self.assertEqual(ev_pasado['estado'], ESTADO_HORAS_PASADO)
        self.assertEqual(ev_pasado['horas_programadas'], 34.0)

        # Otra jornada tarde 5 * 3 h = 15 h -> 49 h -> exceso crítico (> 42.5 h)
        a_tar = self._asignar(self.planta, self.ficha2, LUNES_NORMAL, VIERNES_NORMAL, jornada='tarde', horas_sesion=3.0)
        ev_critico = evaluar_semana_planta(self.planta, [a1, a_sab, a_tar], LUNES_NORMAL)
        self.assertEqual(ev_critico['estado'], ESTADO_HORAS_EXCESO_CRITICO)
        self.assertEqual(ev_critico['horas_programadas'], 49.0)
        self.assertIn('42,5', ev_critico['norma_corta'])

        # Semana con festivo lunes 16/11 (4 días hábiles): mínimo prorrateado 32 * 4 / 5 = 25,6 h
        a_fest = self._asignar(self.planta, self.ficha, LUNES_FESTIVO, SABADO_FESTIVO, jornada='manana')
        ev_fest_bajo = evaluar_semana_planta(self.planta, [a_fest], LUNES_FESTIVO)
        self.assertEqual(ev_fest_bajo['estado'], ESTADO_HORAS_BAJO)
        self.assertEqual(ev_fest_bajo['horas_minimo'], 25.6)
        self.assertEqual(ev_fest_bajo['horas_maximo'], 32.0)

        a_fest.horas_sesion = 6.5  # 4 * 6.5 = 26 h -> cumple
        ev_fest_ok = evaluar_semana_planta(self.planta, [a_fest], LUNES_FESTIVO)
        self.assertEqual(ev_fest_ok['estado'], ESTADO_HORAS_CUMPLE)

    def test_planta_semana_sin_habiles_y_excepcion_y_mes_borde(self):
        # Parcheamos temporalmente es_dia_laborable solo a través del calendario real: usar Semana Santa/ficticio
        from unittest.mock import patch
        with patch('app.services.programacion_horas.es_dia_laborable', return_value=False):
            ev_vacio = evaluar_semana_planta(self.planta, [], LUNES_NORMAL)
            self.assertEqual(ev_vacio['estado'], ESTADO_HORAS_SIN_DIAS)
            a_sab = self._asignar(self.planta, self.ficha, SABADO_NORMAL, SABADO_NORMAL, jornada='noche', mascara=1 << 5)
            ev_sab = evaluar_semana_planta(self.planta, [a_sab], LUNES_NORMAL)
            self.assertEqual(ev_sab['estado'], ESTADO_HORAS_CUMPLE)

        self.planta.horas_objetivo = 20.0
        self.planta.observacion_horas = 'Dedicación a diseño curricular'
        a_exc = self._asignar(self.planta, self.ficha, LUNES_NORMAL, VIERNES_NORMAL, horas_sesion=4.0)
        ev_exc = evaluar_semana_planta(self.planta, [a_exc], LUNES_NORMAL)
        self.assertEqual(ev_exc['estado'], ESTADO_HORAS_CUMPLE)
        self.assertIn('diseño curricular', ev_exc['nota_vigencia'])

        # Consulta de mes incluye semanas de frontera completas
        self.planta.horas_objetivo = None
        q_ini, q_fin = rango_consulta_horas([self.planta, self.ops], date(2026, 11, 1), date(2026, 11, 30))
        self.assertLessEqual(q_ini, date(2026, 10, 26))
        self.assertGreaterEqual(q_fin, date(2026, 12, 5))

        # Evaluación mensual de planta: semana 1 con exceso y otras bajas -> estado dominante pasado_horas
        a_mes = self._asignar(self.planta, self.ficha, date(2026, 11, 9), date(2026, 11, 13), horas_sesion=7.0)
        bal_mes = evaluar_balance_instructor(self.planta, [a_mes], date(2026, 11, 1), date(2026, 11, 30))
        self.assertEqual(bal_mes['estado'], ESTADO_HORAS_PASADO)
        self.assertGreater(len(bal_mes['semanas_con_alerta']), 1)

    def test_contratista_prorrateo_fuera_vigencia_y_sin_definir(self):
        # Mes completo noviembre 2026 (30 días), meta 80 h
        self.ops.contrato_inicio = date(2026, 11, 16)
        self.ops.contrato_fin = date(2026, 11, 30)  # 15 de 30 días -> 40 h
        ev_parcial = evaluar_mes_contratista(self.ops, [], date(2026, 11, 10))
        self.assertEqual(ev_parcial['horas_minimo'], 40.0)
        self.assertEqual(ev_parcial['estado'], ESTADO_HORAS_BAJO)
        self.assertIn('Mes parcial', ev_parcial['nota_vigencia'])

        # Fuera de vigencia sin horas -> fuera_vigencia sin alerta
        ev_fuera = evaluar_mes_contratista(self.ops, [], date(2026, 10, 15))
        self.assertEqual(ev_fuera['estado'], ESTADO_HORAS_FUERA_VIGENCIA)
        self.assertFalse(ev_fuera['tiene_alerta'])

        # Fuera de vigencia CON horas -> pasado_horas
        a_fuera = self._asignar(self.ops, self.ficha, date(2026, 10, 5), date(2026, 10, 5), mascara=1)
        ev_fuera_exceso = evaluar_mes_contratista(self.ops, [a_fuera], date(2026, 10, 15))
        self.assertEqual(ev_fuera_exceso['estado'], ESTADO_HORAS_PASADO)
        self.assertIn('Ley 80/1993', ev_fuera_exceso['norma_corta'])

        # Mes completo exacto
        self.ops.contrato_inicio = None
        self.ops.contrato_fin = None
        a_ok = self._asignar(self.ops, self.ficha, date(2026, 11, 9), date(2026, 11, 13), horas_sesion=16.0)
        ev_ok = evaluar_mes_contratista(self.ops, [a_ok], date(2026, 11, 9))
        self.assertEqual(ev_ok['estado'], ESTADO_HORAS_CUMPLE)
        a_ex = self._asignar(self.ops, self.ficha2, date(2026, 11, 17), date(2026, 11, 17), jornada='tarde', mascara=1 << 1)
        ev_ex = evaluar_mes_contratista(self.ops, [a_ok, a_ex], date(2026, 11, 9))
        self.assertEqual(ev_ex['estado'], ESTADO_HORAS_PASADO)

        # Sin vinculación
        bal_sd = evaluar_balance_instructor(self.sin_vinc, [], LUNES_NORMAL, SABADO_NORMAL)
        self.assertEqual(bal_sd['estado'], ESTADO_HORAS_SIN_DEFINIR)
        self.assertFalse(bal_sd['tiene_alerta'])

        self.assertEqual(periodos_afectados_por_rango(self.sin_vinc, LUNES_NORMAL, SABADO_NORMAL), [])
        self.assertEqual(len(periodos_afectados_por_rango(self.ops, date(2026, 10, 20), date(2026, 11, 10))), 2)
        self.assertIsNone(proyectar_cambio_horas(self.sin_vinc, [], a_ok))
        self.assertEqual(horas_en_rango([a_ok], date(2026, 11, 9), date(2026, 11, 13)), 80.0)


class FlujosCoordinacionYAlertasTest(BaseAlertasHoras):
    def test_armonizacion_dias_libres_y_excel(self):
        # Planta cumple 32 h en solo 4 días (8 h/sesión) -> nivel completo sin falsa alerta de día libre
        self._asignar(self.planta, self.ficha, LUNES_NORMAL, LUNES_NORMAL + timedelta(days=3), mascara=0b001111, horas_sesion=8.0)
        # Contratista con horas acumuladas en el mes vistas en una semana
        self._asignar(self.ops, self.ficha, date(2026, 11, 3), date(2026, 11, 12), mascara=0b011111, horas_sesion=10.0)
        db.session.commit()

        filas = pi.ocupacion([self.planta, self.ops, self.sin_vinc], LUNES_NORMAL, SABADO_NORMAL)
        por_id = {f['instructor'].id: f for f in filas}
        self.assertEqual(por_id[self.planta.id]['nivel'], pi.NIVEL_COMPLETO)
        self.assertEqual(por_id[self.planta.id]['balance_horas']['estado'], ESTADO_HORAS_CUMPLE)
        # Sofía sin vinculación mantiene alerta tradicional de días libres
        self.assertEqual(por_id[self.sin_vinc.id]['nivel'], pi.NIVEL_SIN_PROGRAMACION)
        self.assertEqual(len(pi.instructores_sin_vinculacion(filas)), 1)

        res = pi.resumen(filas)
        self.assertEqual(set(res.keys()), {'instructores', 'sin_programacion', 'con_dias_libres', 'completos', 'porcentaje'})
        res_horas = pi.resumen_horas(filas)
        self.assertIn('bajos_de_horas', res_horas)
        self.assertIn('pasados_de_horas', res_horas)
        self.assertIn('cumplen_horas', res_horas)
        self.assertIn('alertas_horas_total', res_horas)
        self.assertEqual(res_horas['sin_vinculacion'], 1)

        grupos = pi.agrupar_por_equipo(filas)
        self.assertEqual(len(grupos), 1)
        xls = exportar_programacion_xlsx(
            'Noviembre 2026', LUNES_NORMAL, SABADO_NORMAL, filas, grupos, {'programas': []},
        )
        wb = load_workbook(io.BytesIO(xls))
        hoja = wb['Ocupación por equipo']
        encabezados = [c.value for c in hoja[1]]
        for col in ('Vinculación', 'Horas programadas', 'Meta horaria', 'Estado horario', 'Norma aplicable'):
            self.assertIn(col, encabezados)

    def test_guardado_permisivo_auditoria_notificaciones_deduplicadas_y_copia(self):
        self._login('coord')
        # Crear asignación que deja a Paula planta en 35 h (5 * 7 h) -> pasado de horas, PERO permite guardar
        r = self.client.post('/programacion/asignaciones', data={
            'vista': 'semana',
            'perspectiva': 'general',
            'fecha': LUNES_NORMAL.isoformat(),
            'instructor_id': self.planta.id,
            'ficha_id': self.ficha.id,
            'modo': 'semanas',
            'fecha_inicio': LUNES_NORMAL.isoformat(),
            'fecha_fin': VIERNES_NORMAL.isoformat(),
            'dias_semana': ['0', '1', '2', '3', '4'],
            'jornada': 'manana',
            'horas_sesion': '7',
        }, headers={'Accept': 'application/json'})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json()['ok'])

        asig = AsignacionProgramacion.query.filter_by(instructor_id=self.planta.id).first()
        self.assertIsNotNone(asig)
        self.assertEqual(asig.horas_sesion, 7.0)

        cambio = CambioProgramacion.query.order_by(CambioProgramacion.id.desc()).first()
        self.assertIsNotNone(cambio.despues_json.get('alerta_horas'))
        self.assertEqual(cambio.despues_json['alerta_horas']['estado'], ESTADO_HORAS_PASADO)

        # Notificación al líder (excluye coord que ejecutó el cambio)
        notifs = Notificacion.query.filter(
            Notificacion.tipo == 'programacion',
            Notificacion.mensaje.like('Alerta de horas%'),
        ).all()
        self.assertTrue(any(n.destinatario_id == self.lider.id for n in notifs))
        self.assertFalse(any(n.destinatario_id == self.coord.id for n in notifs))
        total_antes = len(notifs)

        # Llamar de nuevo con el mismo estado no duplica notificación
        notificar_desbalance_horas(
            self.coord, [self.planta], LUNES_NORMAL, VIERNES_NORMAL, accion='crear', ficha=self.ficha,
        )
        db.session.commit()
        self.assertEqual(
            Notificacion.query.filter(
                Notificacion.tipo == 'programacion',
                Notificacion.mensaje.like('Alerta de horas%'),
            ).count(),
            total_antes,
        )

        # Disponibilidad en vivo incluye alerta_horas y horas_sesion sin bloquear
        disp = self.client.get(
            f'/programacion/disponibilidad?fecha_inicio={LUNES_NORMAL.isoformat()}'
            f'&fecha_fin={VIERNES_NORMAL.isoformat()}&jornada=tarde&horas_sesion=2'
            f'&dias_semana=0,1,2,3,4&ficha_id={self.ficha.id}',
            headers={'Accept': 'application/json'},
        )
        self.assertEqual(disp.status_code, 200)
        payload = disp.get_json()
        self.assertEqual(payload['horas_sesion'], 2.0)
        info_paula = payload['instructores'][str(self.planta.id)]
        self.assertTrue(info_paula['disponible'])
        self.assertEqual(info_paula['alerta_horas']['estado'], ESTADO_HORAS_EXCESO_CRITICO)

        # Editar para bajar de cumple (32 h) a bajo (25 h) notifica déficit
        r_ok = self.client.post(f'/programacion/asignaciones/{asig.id}', data={
            'vista': 'semana', 'fecha': LUNES_NORMAL.isoformat(),
            'instructor_id': self.planta.id, 'ficha_id': self.ficha.id,
            'modo': 'semanas', 'fecha_inicio': LUNES_NORMAL.isoformat(),
            'fecha_fin': VIERNES_NORMAL.isoformat(), 'dias_semana': ['0', '1', '2', '3', '4'],
            'jornada': 'manana', 'horas_sesion': '6.4',
        })
        self.assertEqual(r_ok.status_code, 302)
        self.assertTrue(_debe_notificar_balance(
            {'tiene_alerta': True, 'estado': ESTADO_HORAS_BAJO, 'es_exceso': False, 'es_bajo': True},
            accion='editar',
            previo=ESTADO_HORAS_CUMPLE,
        ))
        self.client.post(f'/programacion/asignaciones/{asig.id}', data={
            'vista': 'semana', 'fecha': LUNES_NORMAL.isoformat(),
            'instructor_id': self.planta.id, 'ficha_id': self.ficha.id,
            'modo': 'semanas', 'fecha_inicio': LUNES_NORMAL.isoformat(),
            'fecha_fin': VIERNES_NORMAL.isoformat(), 'dias_semana': ['0', '1', '2', '3', '4'],
            'jornada': 'manana', 'horas_sesion': '5',
        })
        self.assertTrue(
            Notificacion.query.filter(
                Notificacion.tipo == 'programacion',
                Notificacion.mensaje.like('Alerta de horas%'),
            ).count() > total_antes
        )

        # Liberar tramo, reemplazar y copiar periodo
        self.client.post(f'/programacion/asignaciones/{asig.id}/liberar-tramo', data={
            'vista': 'semana', 'fecha': LUNES_NORMAL.isoformat(),
            'fecha_desde': VIERNES_NORMAL.isoformat(), 'fecha_hasta': VIERNES_NORMAL.isoformat(),
        })
        self.client.post(f'/programacion/asignaciones/{asig.id}/reemplazar', data={
            'vista': 'semana', 'fecha': LUNES_NORMAL.isoformat(),
            'nuevo_instructor_id': self.ops.id,
        })
        copia = copiar_programacion_periodo(
            self.coord, modo='semana', origen_fecha=LUNES_NORMAL, destino_fecha=LUNES_FESTIVO,
        )
        self.assertGreaterEqual(copia['creadas'], 1)
        prev = capturar_estados_horas([self.planta], LUNES_NORMAL, VIERNES_NORMAL)
        self.assertTrue(len(prev) >= 1)

        # Eliminar
        self.client.post(f'/programacion/asignaciones/{asig.id}/eliminar', data={
            'vista': 'semana', 'fecha': LUNES_NORMAL.isoformat(),
        })

    def test_rutas_admin_perfil_y_vistas(self):
        # Colaborador no puede editar vinculación (403)
        self._login('paula')
        r_403 = self.client.post(f'/admin/instructores/{self.planta.id}/vinculacion', data={
            'tipo_vinculacion': VINCULACION_CONTRATISTA,
        })
        self.assertEqual(r_403.status_code, 403)

        # Mi programación muestra balance horario propio
        r_mia = self.client.get('/programacion/mia')
        self.assertEqual(r_mia.status_code, 200)
        self.assertIn('Funcionario de planta', r_mia.get_data(as_text=True))

        r_eq = self.client.get('/programacion/equipo')
        self.assertEqual(r_eq.status_code, 200)

        # Coordinación gestiona vinculación y filtros
        self._login('coord')
        r_list = self.client.get('/admin/instructores?vinculacion=sin_definir')
        self.assertEqual(r_list.status_code, 200)
        self.assertIn('Sofía Sin Definir', r_list.get_data(as_text=True))

        r_planta = self.client.get(f'/admin/instructores?vinculacion={VINCULACION_PLANTA}')
        self.assertEqual(r_planta.status_code, 200)
        self.assertIn('Paula Planta', r_planta.get_data(as_text=True))

        # Errores de validación
        self.client.post(f'/admin/instructores/{self.sin_vinc.id}/vinculacion', data={
            'tipo_vinculacion': 'otro_invalido',
        })
        self.client.post(f'/admin/instructores/{self.sin_vinc.id}/vinculacion', data={
            'tipo_vinculacion': VINCULACION_PLANTA,
            'horas_objetivo': '99',
        })
        self.client.post(f'/admin/instructores/{self.sin_vinc.id}/vinculacion', data={
            'tipo_vinculacion': VINCULACION_CONTRATISTA,
            'modalidad_horas': 'personalizada',
            'horas_objetivo': '',
        })
        self.client.post(f'/admin/instructores/{self.sin_vinc.id}/vinculacion', data={
            'tipo_vinculacion': VINCULACION_CONTRATISTA,
            'contrato_inicio': '2026-12-01',
            'contrato_fin': '2026-11-01',
        })

        # Actualizaciones válidas (contratista 120 h, personalizada, planta excepción, limpiar)
        self.client.post(f'/admin/instructores/{self.sin_vinc.id}/vinculacion', data={
            'tipo_vinculacion': VINCULACION_CONTRATISTA,
            'modalidad_horas': '120',
            'contrato_inicio': '2026-11-01',
            'contrato_fin': '2026-12-31',
            'volver': 'perfil',
        })
        db.session.refresh(self.sin_vinc)
        self.assertEqual(self.sin_vinc.horas_objetivo, 120.0)

        self.client.post(f'/admin/instructores/{self.sin_vinc.id}/vinculacion', data={
            'tipo_vinculacion': VINCULACION_PLANTA,
            'horas_objetivo': '24',
            'observacion_horas': 'Proyecto especial',
        })
        db.session.refresh(self.sin_vinc)
        self.assertEqual(self.sin_vinc.tipo_vinculacion, VINCULACION_PLANTA)
        self.assertEqual(self.sin_vinc.horas_objetivo, 24.0)

        self.client.post(f'/admin/instructores/{self.sin_vinc.id}/vinculacion', data={
            'tipo_vinculacion': '',
        })
        db.session.refresh(self.sin_vinc)
        self.assertIsNone(self.sin_vinc.tipo_vinculacion)

        # Vistas de coordinación, calendario y cambios renderizan sin errores
        for url in (
            '/coordinacion/',
            f'/programacion/?vista=semana&perspectiva=general&fecha={LUNES_NORMAL.isoformat()}',
            f'/programacion/?vista=mes&perspectiva=equipos&fecha={LUNES_NORMAL.isoformat()}',
            '/programacion/cambios',
            '/programacion/equipos/',
            f'/admin/instructores/{self.planta.id}',
        ):
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f'Falló {url}')

    def test_perfil_completar_acepta_vinculacion_opcional(self):
        nuevo = self._crear_usuario('Nuevo OPS', 'nuevoops', perfil_completo=False)
        self._login('nuevoops')
        r_bad = self.client.post('/perfil/completar', data={
            'nombre': 'Nuevo OPS',
            'carrera': 'Ingeniería de Sistemas',
            'tipo_vinculacion': 'invalida',
        })
        self.assertEqual(r_bad.status_code, 400)

        r_ok = self.client.post('/perfil/completar', data={
            'nombre': 'Nuevo OPS',
            'carrera': 'Ingeniería de Sistemas',
            'tipo_vinculacion': VINCULACION_CONTRATISTA,
            'modalidad_horas': '80',
            'contrato_inicio': '2026-11-01',
            'contrato_fin': '2026-12-31',
        }, follow_redirects=False)
        self.assertEqual(r_ok.status_code, 302)
        db.session.refresh(nuevo)
        self.assertEqual(nuevo.tipo_vinculacion, VINCULACION_CONTRATISTA)
        self.assertEqual(nuevo.horas_objetivo, 80.0)

    def test_tablero_unificado_expone_horas_y_preserva_horas_sesion(self):
        # Paula planta con 7 h/sesión (35 h semanales -> pasado de horas)
        asig = self._asignar(self.planta, self.ficha, LUNES_NORMAL, VIERNES_NORMAL, jornada='manana', horas_sesion=7.0)
        # Otra asignación en ficha2 para intercambiar con Carlos OPS (sin traslape de ficha)
        asig_ops = self._asignar(self.ops, self.ficha2, LUNES_NORMAL, VIERNES_NORMAL, jornada='tarde', horas_sesion=4.5)
        db.session.commit()

        self._login('coord')
        r_tab = self.client.get(f'/programacion/tablero?vista=semana&fecha={LUNES_NORMAL.isoformat()}')
        self.assertEqual(r_tab.status_code, 200)
        data = r_tab.get_json()
        self.assertEqual(data['resumen']['pasados_de_horas'], 1)
        self.assertIn('bajos_de_horas', data['resumen'])
        self.assertEqual(data['resumen']['sin_vinculacion'], 1)

        alerta_paula = next(a for a in data['alertas'] if a.get('instructor_id') == self.planta.id)
        self.assertIn('0642/2004', alerta_paula['norma_corta'])
        self.assertTrue(len(alerta_paula['sustento_normativo']) >= 1)
        self.assertNotIn(alerta_paula['norma_corta'], alerta_paula['detalle'])

        inst_rows = [i for eq in data['equipos'] for i in eq['instructores']]
        fila_paula = next(i for i in inst_rows if i['id'] == self.planta.id)
        self.assertEqual(fila_paula['tipo_vinculacion'], VINCULACION_PLANTA)
        self.assertEqual(fila_paula['horas_programadas_texto'], '35 h')
        self.assertEqual(fila_paula['horas_referencia_texto'], '32 h')
        self.assertTrue(fila_paula['horas_tiene_alerta'])

        asig_json = next(a for a in data['asignaciones'] if a['id'] == asig.id)
        self.assertEqual(asig_json['horas_sesion'], 7.0)
        self.assertEqual(asig_json['horas_sesion_efectivas'], 7.0)

        # Duplicar en la semana siguiente preserva horas_sesion
        r_dup = self.client.post(f'/programacion/asignaciones/{asig.id}/duplicar', json={
            'vista': 'semana',
            'fecha': LUNES_NORMAL.isoformat(),
            'fecha_inicio': LUNES_FESTIVO.isoformat(),
            'fecha_fin': (LUNES_FESTIVO + timedelta(days=4)).isoformat(),
        })
        self.assertEqual(r_dup.status_code, 200)
        copia = db.session.get(AsignacionProgramacion, r_dup.get_json()['asignacion_id'])
        self.assertEqual(copia.horas_sesion, 7.0)

        # Intercambiar entre Paula y Carlos preserva horas_sesion y audita exceso en el intercambio
        r_swap = self.client.post('/programacion/asignaciones/intercambiar', json={
            'vista': 'semana',
            'fecha': LUNES_NORMAL.isoformat(),
            'asignacion_a_id': asig.id,
            'asignacion_b_id': asig_ops.id,
        })
        self.assertEqual(r_swap.status_code, 200)
        db.session.refresh(asig)
        db.session.refresh(asig_ops)
        self.assertEqual(asig.horas_sesion, 7.0)
        self.assertEqual(asig_ops.horas_sesion, 4.5)
        self.assertEqual(asig.instructor_id, self.ops.id)
        self.assertEqual(asig_ops.instructor_id, self.planta.id)

