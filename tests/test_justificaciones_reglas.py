"""Pruebas Tier 1 (motor puro, cero mocks) para las reglas de justificación del Acuerdo 009."""

import unittest
from datetime import date

from app.services.justificaciones_reglas import (
    MAX_LONGITUD_EXPLICACION,
    MAX_LONGITUD_RESPUESTA,
    ErrorReglaJustificacion,
    calcular_ventana_justificacion,
    contar_dias_habiles_entre,
    debe_cerrar_por_vencimiento,
    estado_asistencia_por_causal,
    evaluar_posibilidad_radicacion,
    puede_consolidar_falta_reglamento,
    resumir_semaforo_desercion_aprendiz,
    validar_datos_radicacion,
    validar_decision_instructor,
)


class JustificacionesReglasTest(unittest.TestCase):
    def test_conteo_dias_habiles_y_ventana_con_festivo_colombia(self):
        # Lunes 9 nov 2026 + 5 hábiles salta el festivo 16 nov -> martes 17 nov 2026.
        self.assertEqual(contar_dias_habiles_entre(date(2026, 11, 10), date(2026, 11, 9)), 0)
        self.assertEqual(contar_dias_habiles_entre(date(2026, 11, 9), date(2026, 11, 17)), 5)

        ventana_vigente = calcular_ventana_justificacion(date(2026, 11, 9), date(2026, 11, 13))
        self.assertTrue(ventana_vigente['en_plazo'])
        self.assertEqual(ventana_vigente['estado_plazo'], 'vigente')
        self.assertEqual(ventana_vigente['dias_restantes'], 1)
        self.assertIn('1 día hábil', ventana_vigente['etiqueta_plazo'])

        ventana_varios = calcular_ventana_justificacion(date(2026, 11, 9), date(2026, 11, 10), dias_habiles=2)
        self.assertEqual(ventana_varios['dias_habiles_config'], 5)
        self.assertIn('días hábiles', ventana_varios['etiqueta_plazo'])

        ventana_ultimo = calcular_ventana_justificacion(date(2026, 11, 9), date(2026, 11, 17))
        self.assertTrue(ventana_ultimo['en_plazo'])
        self.assertEqual(ventana_ultimo['estado_plazo'], 'ultimo_dia')

        ventana_vencida = calcular_ventana_justificacion(date(2026, 11, 9), date(2026, 11, 18))
        self.assertFalse(ventana_vencida['en_plazo'])
        self.assertEqual(ventana_vencida['estado_plazo'], 'vencido')
        self.assertEqual(ventana_vencida['dias_restantes'], 0)

    def test_estado_asistencia_por_causal(self):
        self.assertEqual(estado_asistencia_por_causal('CITA_MEDICA'), 'EXCUSA_MEDICA')
        self.assertEqual(estado_asistencia_por_causal('INCAPACIDAD_MEDICA'), 'EXCUSA_MEDICA')
        self.assertEqual(estado_asistencia_por_causal('CALAMIDAD_DOMESTICA'), 'FALTA_JUSTIFICADA')

    def test_validar_datos_radicacion_todas_las_ramas(self):
        with self.assertRaises(ErrorReglaJustificacion):
            validar_datos_radicacion('CITA_MEDICA', 'Fui a cita', False, True, tipo_ausencia='inventada')
        with self.assertRaises(ErrorReglaJustificacion):
            validar_datos_radicacion('INEXISTENTE', 'Fui a cita', False, True)
        with self.assertRaises(ErrorReglaJustificacion):
            validar_datos_radicacion('CITA_MEDICA', '   ', False, True)
        with self.assertRaises(ErrorReglaJustificacion):
            validar_datos_radicacion('CITA_MEDICA', 'x' * (MAX_LONGITUD_EXPLICACION + 1), False, True)
        with self.assertRaises(ErrorReglaJustificacion):
            validar_datos_radicacion('CITA_MEDICA', 'Tengo soporte médico', True, False)

        causal, exp, tipo = validar_datos_radicacion('CITA_MEDICA', '  Control médico  ', False, True, 'programada')
        self.assertEqual((causal, exp, tipo), ('CITA_MEDICA', 'Control médico', 'programada'))
        _, exp_vacia, _ = validar_datos_radicacion('OTRA', None, True, True)
        self.assertIsNone(exp_vacia)

    def test_evaluar_posibilidad_radicacion_estados_y_plazos(self):
        vigente = calcular_ventana_justificacion(date(2026, 11, 9), date(2026, 11, 10))
        vencida = calcular_ventana_justificacion(date(2026, 11, 9), date(2026, 11, 20))

        for estado in ('aprobada', 'en_revision', 'cerrada_rechazada', 'cerrada_vencida'):
            with self.assertRaises(ErrorReglaJustificacion):
                evaluar_posibilidad_radicacion(vigente, estado_actual=estado, intento_actual=1)

        with self.assertRaises(ErrorReglaJustificacion):
            evaluar_posibilidad_radicacion(vencida, estado_actual='rechazada', intento_actual=1)
        with self.assertRaises(ErrorReglaJustificacion):
            evaluar_posibilidad_radicacion(vigente, estado_actual='rechazada', intento_actual=2)

        subsanar = evaluar_posibilidad_radicacion(vigente, estado_actual='rechazada', intento_actual=1)
        self.assertEqual(subsanar, {'es_extemporanea': False, 'es_subsanacion': True, 'nuevo_intento': 2})

        nueva = evaluar_posibilidad_radicacion(vigente)
        self.assertEqual(nueva, {'es_extemporanea': False, 'es_subsanacion': False, 'nuevo_intento': 1})

        extemp = evaluar_posibilidad_radicacion(vencida, permitir_extemporanea=True)
        self.assertEqual(extemp, {'es_extemporanea': True, 'es_subsanacion': False, 'nuevo_intento': 1})

        with self.assertRaises(ErrorReglaJustificacion):
            evaluar_posibilidad_radicacion(vencida, permitir_extemporanea=False)

    def test_validar_decision_instructor(self):
        with self.assertRaises(ErrorReglaJustificacion):
            validar_decision_instructor('aprobada', 'aprobar', None, True, 1)
        with self.assertRaises(ErrorReglaJustificacion):
            validar_decision_instructor('en_revision', 'otro', None, True, 1)
        with self.assertRaises(ErrorReglaJustificacion):
            validar_decision_instructor('en_revision', 'rechazar', 'x' * (MAX_LONGITUD_RESPUESTA + 1), True, 1)
        with self.assertRaises(ErrorReglaJustificacion):
            validar_decision_instructor('en_revision', 'rechazar', '   ', True, 1)

        ok = validar_decision_instructor('en_revision', 'aprobar', 'Validado', True, 1)
        self.assertEqual(ok, {'nuevo_estado': 'aprobada', 'motivo': 'Validado', 'cierra': True})

        rechazo_subsanable = validar_decision_instructor('en_revision', 'rechazar', 'Ilegible', True, 1)
        self.assertEqual(rechazo_subsanable, {'nuevo_estado': 'rechazada', 'motivo': 'Ilegible', 'cierra': False})

        rechazo_cierre_plazo = validar_decision_instructor('en_revision', 'rechazar', 'No aplica', False, 1)
        self.assertEqual(
            rechazo_cierre_plazo,
            {'nuevo_estado': 'cerrada_rechazada', 'motivo': 'No aplica', 'cierra': True},
        )

        rechazo_cierre_intentos = validar_decision_instructor('en_revision', 'rechazar', 'Sigue incompleto', True, 2)
        self.assertTrue(rechazo_cierre_intentos['cierra'])
        self.assertEqual(rechazo_cierre_intentos['nuevo_estado'], 'cerrada_rechazada')

    def test_consolidacion_y_cierre_vencimiento(self):
        falta = date(2026, 11, 9)  # límite 17 nov
        self.assertFalse(puede_consolidar_falta_reglamento(falta, date(2026, 11, 17), 5, None))
        self.assertTrue(puede_consolidar_falta_reglamento(falta, date(2026, 11, 18), 5, None))
        self.assertFalse(puede_consolidar_falta_reglamento(falta, date(2026, 11, 20), 5, 'aprobada'))
        self.assertFalse(puede_consolidar_falta_reglamento(falta, date(2026, 11, 20), 5, 'en_revision', False))
        self.assertTrue(puede_consolidar_falta_reglamento(falta, date(2026, 11, 20), 5, 'en_revision', True))

        self.assertFalse(debe_cerrar_por_vencimiento(date(2026, 11, 17), date(2026, 11, 17), 'rechazada'))
        self.assertTrue(debe_cerrar_por_vencimiento(date(2026, 11, 17), date(2026, 11, 18), 'rechazada'))
        self.assertTrue(debe_cerrar_por_vencimiento(date(2026, 11, 17), date(2026, 11, 18), None))
        self.assertFalse(debe_cerrar_por_vencimiento(date(2026, 11, 17), date(2026, 11, 18), 'en_revision'))

    def test_semaforo_desercion_aprendiz(self):
        verde = resumir_semaforo_desercion_aprendiz(0, 1, 1, 0)
        self.assertEqual(verde['nivel'], 'verde')
        self.assertEqual((verde['faltan_consecutivas'], verde['faltan_acumuladas']), (3, 4))

        amarillo = resumir_semaforo_desercion_aprendiz(2, 2, 0, 1)
        self.assertEqual(amarillo['nivel'], 'amarillo')

        rojo = resumir_semaforo_desercion_aprendiz(1, 5, 0, 0)
        self.assertEqual(rojo['nivel'], 'rojo')

    def test_propiedades_modelo_justificacion(self):
        from app.models.asistencia import JustificacionInasistencia

        prog = JustificacionInasistencia(tipo_ausencia='programada', estado='aprobada')
        self.assertEqual(prog.etiqueta_tipo_ausencia, 'Inasistencia programada / aviso previo (Art. 28)')
        self.assertTrue(prog.esta_cerrada)

        no_prog = JustificacionInasistencia(tipo_ausencia='no_programada', estado='en_revision')
        self.assertEqual(no_prog.etiqueta_tipo_ausencia, 'Inasistencia no programada (Art. 28, par. 3)')
        self.assertFalse(no_prog.esta_cerrada)
