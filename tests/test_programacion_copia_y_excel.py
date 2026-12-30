"""Copia de periodo, exportación Excel y ergonomía del líder en programación."""

from __future__ import annotations

import io
import unittest
from datetime import date
from unittest.mock import patch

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
from app.services import programacion_instructores as pi
from app.services.programacion_copia import copiar_programacion_periodo, sugerir_origen_periodo

COMP_TEC = 'Desarrollar la solución de software'
COMP_TRANS = 'Ética y transformación del entorno'


class ProgramacionCopiaExcelErgonomiaTest(unittest.TestCase):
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

        self.sistemas = EquipoEjecutor(nombre='Sistemas')
        self.agricola = EquipoEjecutor(nombre='Agrícola')
        db.session.add_all([self.sistemas, self.agricola])
        db.session.flush()

        self.coord = self._inst('Carla Coordinación', 'coord', None, 'coordinacion')
        self.lider_sis = self._inst('Lina Líder', 'lider_sis', self.sistemas)
        self.lider_agr = self._inst('Mario Líder', 'lider_agr', self.agricola)
        self.ana = self._inst('Ana Sistemas', 'ana', self.sistemas)
        self.beto = self._inst('Beto Agrícola', 'beto', self.agricola)
        self.sistemas.lider_id = self.lider_sis.id
        self.agricola.lider_id = self.lider_agr.id

        self.ficha_sis = Ficha(
            codigo='2900001', codigo_programa='228118', nombre_programa='ADSO',
            instructor_id=self.ana.id, equipo_id=self.sistemas.id,
        )
        self.ficha_agr = Ficha(
            codigo='2900002', codigo_programa='723100', nombre_programa='Agropecuaria',
            instructor_id=self.beto.id, equipo_id=self.agricola.id,
        )
        db.session.add_all([self.ficha_sis, self.ficha_agr])
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _inst(self, nombre, usuario, equipo, rol='colaborador'):
        inst = Instructor(
            nombre=nombre, correo=f'{usuario}@sena.edu.co', rol=rol,
            equipo_id=equipo.id if equipo else None,
        )
        inst.set_password('Clave123!')
        db.session.add(inst)
        db.session.flush()
        return inst

    def _entrar(self, usuario):
        with self.client.session_transaction() as sess:
            sess['_user_id'] = f'{usuario.id}:1'
            sess['_fresh'] = True

    def test_sugerir_origen_periodo(self):
        self.assertEqual(sugerir_origen_periodo('semana', date(2026, 11, 18)), date(2026, 11, 9))
        self.assertEqual(sugerir_origen_periodo('mes', date(2026, 11, 18)), date(2026, 10, 1))

    def test_copiar_semana_y_mes_omite_choques_y_festivos_y_envia_una_notificacion(self):
        # Asignación principal semana 9-14 nov (L-V).
        pi.guardar_asignacion({
            'instructor_id': self.ana.id, 'ficha_id': self.ficha_sis.id, 'competencia': COMP_TEC,
            'fecha_inicio': '2026-11-09', 'fecha_fin': '2026-11-13',
            'dias_semana': ['0', '1', '2', '3', '4'], 'jornada': 'manana',
        }, creado_por_id=self.lider_sis.id)
        # Apoyo transversal cruzado (Beto en ficha de Sistemas).
        pi.guardar_asignacion({
            'instructor_id': self.beto.id, 'ficha_id': self.ficha_sis.id, 'competencia': COMP_TRANS,
            'es_apoyo_transversal': '1',
            'fecha_inicio': '2026-11-09', 'fecha_fin': '2026-11-13',
            'dias_semana': ['0', '1', '2', '3', '4'], 'jornada': 'tarde',
        }, creado_por_id=self.lider_sis.id)
        # Bloque solo lunes (en destino 16 nov 2026 es festivo -> se omite).
        pi.guardar_asignacion({
            'instructor_id': self.ana.id, 'ficha_id': self.ficha_sis.id, 'competencia': COMP_TEC,
            'fecha_inicio': '2026-11-09', 'fecha_fin': '2026-11-09',
            'dias_semana': ['0'], 'jornada': 'noche',
        }, creado_por_id=self.lider_sis.id)
        # Choque preexistente en destino (Ana 17-20 nov mañana).
        pi.guardar_asignacion({
            'instructor_id': self.ana.id, 'ficha_id': self.ficha_sis.id, 'competencia': COMP_TEC,
            'fecha_inicio': '2026-11-17', 'fecha_fin': '2026-11-20',
            'dias_semana': ['1', '2', '3', '4'], 'jornada': 'manana',
        }, creado_por_id=self.coord.id)

        with patch('app.services.correos.encolar_correo') as mock_correo:
            self._entrar(self.lider_sis)
            resp = self.client.post(
                '/programacion/copiar',
                data={
                    'modo_copia': 'semana',
                    'origen_fecha': '2026-11-09',
                    'destino_fecha': '2026-11-16',
                    'vista': 'semana',
                    'fecha': '2026-11-16',
                    'motivo': 'Réplica semanal',
                },
                headers={'Accept': 'application/json'},
            )
            self.assertEqual(resp.status_code, 200)
            payload = resp.get_json()
            self.assertTrue(payload['ok'])
            self.assertEqual(payload['creadas'], 1)
            self.assertEqual(payload['omitidas'], 2)
            self.assertEqual(len(payload['detalle_omitidas']), 2)
            self.assertEqual(mock_correo.call_count, 0)

        # Una sola notificación resumida por rol/afectado (coord, beto, lider_agr).
        avisos_copia = Notificacion.query.filter(Notificacion.clave.like('prog-copia:%')).all()
        dest_copia = {n.destinatario_id for n in avisos_copia}
        self.assertEqual(dest_copia, {self.coord.id, self.beto.id, self.lider_agr.id})
        self.assertEqual(len(avisos_copia), len(dest_copia))

        # Copiar de nuevo la misma semana produce 0 creadas (rollback y aviso warning).
        resp_cero = self.client.post(
            '/programacion/copiar',
            data={
                'modo_copia': 'semana',
                'origen_fecha': '2026-11-09',
                'destino_fecha': '2026-11-16',
                'vista': 'semana',
                'fecha': '2026-11-16',
            },
        )
        self.assertEqual(resp_cero.status_code, 302)

        # Copia mensual con una asignación de mes completo y otra parcial.
        pi.guardar_asignacion({
            'instructor_id': self.ana.id, 'ficha_id': self.ficha_sis.id, 'competencia': COMP_TEC,
            'fecha_inicio': '2026-11-01', 'fecha_fin': '2026-11-30',
            'dias_semana': ['1', '2', '3', '4'], 'jornada': 'noche',
        }, creado_por_id=self.coord.id)
        self._entrar(self.coord)
        resp_mes = self.client.post(
            '/programacion/copiar',
            data={
                'modo_copia': 'mes',
                'origen_fecha': '2026-11-01',
                'destino_fecha': '2026-12-01',
                'vista': 'mes',
                'fecha': '2026-12-01',
            },
        )
        self.assertEqual(resp_mes.status_code, 302)
        asig_dic_mes = AsignacionProgramacion.query.filter_by(
            instructor_id=self.ana.id, jornada='noche',
            fecha_inicio=date(2026, 12, 1), fecha_fin=date(2026, 12, 31),
        ).first()
        self.assertIsNotNone(asig_dic_mes)
        cambio_mes = CambioProgramacion.query.filter_by(accion='copiar_bloque').order_by(
            CambioProgramacion.id.desc()
        ).first()
        self.assertEqual(cambio_mes.accion_etiqueta, 'Copia de periodo')

        # Asignación ajena en periodo origen filtrada por equipo no se copia por líder.
        pi.guardar_asignacion({
            'instructor_id': self.beto.id, 'ficha_id': self.ficha_agr.id, 'competencia': COMP_TEC,
            'fecha_inicio': '2026-11-03', 'fecha_fin': '2026-11-06',
            'dias_semana': ['1', '2', '3', '4'], 'jornada': 'manana',
        }, creado_por_id=self.coord.id)
        self._entrar(self.lider_sis)
        # Coordinación también puede copiar un equipo concreto.
        res_eq = copiar_programacion_periodo(
            self.coord, modo='semana', origen_fecha='2026-11-02', destino_fecha='2026-12-14',
            equipo_id=self.agricola.id,
        )
        self.assertEqual(res_eq['creadas'], 1)

    def test_copiar_validaciones_y_permisos(self):
        # Colaborador recibe 403.
        self._entrar(self.ana)
        self.assertEqual(self.client.post('/programacion/copiar', data={}).status_code, 403)

        # Validaciones de entrada vía ruta JSON.
        self._entrar(self.coord)
        resp_inv = self.client.post(
            '/programacion/copiar',
            data={'modo_copia': 'anio', 'origen_fecha': '2026-11-09', 'destino_fecha': '2026-11-16'},
            headers={'Accept': 'application/json'},
        )
        self.assertEqual(resp_inv.status_code, 422)

        for kwargs in (
            {'modo': 'semana', 'origen_fecha': '', 'destino_fecha': '2026-11-16'},
            {'modo': 'semana', 'origen_fecha': '2026-11-09', 'destino_fecha': '2026-11-10'},
            {'modo': 'semana', 'origen_fecha': '2026-11-09', 'destino_fecha': '2026-11-16', 'equipo_id': 99999},
            {'modo': 'semana', 'origen_fecha': '2026-10-05', 'destino_fecha': '2026-10-12'},
        ):
            with self.assertRaises(pi.ErrorProgramacion):
                copiar_programacion_periodo(self.coord, **kwargs)

        with self.assertRaises(pi.ErrorProgramacion):
            copiar_programacion_periodo(
                self.ana, modo='semana', origen_fecha='2026-11-09', destino_fecha='2026-11-16',
            )
        with self.assertRaises(pi.ErrorProgramacion):
            copiar_programacion_periodo(
                self.lider_sis, modo='semana', origen_fecha='2026-11-09', destino_fecha='2026-11-16',
                equipo_id=self.agricola.id,
            )

    def test_exportar_excel_tres_hojas(self):
        pi.guardar_asignacion({
            'instructor_id': self.ana.id, 'ficha_id': self.ficha_sis.id, 'competencia': COMP_TEC,
            'fecha_inicio': '2026-11-17', 'fecha_fin': '2026-11-20',
            'dias_semana': ['1', '2', '3', '4'], 'jornada': 'manana',
        }, creado_por_id=self.coord.id)

        self._entrar(self.ana)
        self.assertEqual(self.client.get('/programacion/exportar.xlsx').status_code, 403)

        self._entrar(self.coord)
        resp = self.client.get('/programacion/exportar.xlsx?vista=mes&fecha=2026-11-18')
        self.assertEqual(resp.status_code, 200)
        self.assertIn('spreadsheetml', resp.mimetype)
        libro = load_workbook(io.BytesIO(resp.data))
        self.assertEqual(
            libro.sheetnames,
            ['Asignaciones', 'Ocupación por equipo', 'Cobertura por programa'],
        )
        self.assertEqual(libro['Asignaciones'].max_row, 2)
        self.assertIn('Ana Sistemas', [c.value for c in libro['Asignaciones'][2]])
        self.assertGreaterEqual(libro['Ocupación por equipo'].max_row, 2)
        self.assertGreaterEqual(libro['Cobertura por programa'].max_row, 2)

        # También funciona para un líder con su vista.
        self._entrar(self.lider_sis)
        self.assertEqual(self.client.get('/programacion/exportar.xlsx?vista=semana&fecha=2026-11-18').status_code, 200)

    def test_ergonomia_lider_disponibilidad_transversal_jornadas_editables_y_optgroups(self):
        # Instructor externo sin asignaciones previas en el mes aparece disponible para ficha del líder.
        res = pi.disponibilidad_en_rango(
            self.lider_sis, '2026-11-17', '2026-11-20', ['1', '2', '3', '4'], 'manana',
            ficha_id=self.ficha_sis.id, competencia=COMP_TRANS, es_apoyo_transversal='1',
        )
        self.assertIn(self.beto.id, res['por_instructor'])
        self.assertTrue(res['por_instructor'][self.beto.id]['disponible'])
        self.assertTrue(res['por_instructor'][self.beto.id]['externo'])

        # Bloques bloqueado (completo) y parcial en vista Por jornadas.
        pi.guardar_asignacion({
            'instructor_id': self.ana.id, 'ficha_id': self.ficha_sis.id, 'competencia': COMP_TEC,
            'fecha_inicio': '2026-11-09', 'fecha_fin': '2026-11-14',
            'dias_semana': ['0', '1', '2', '3', '4', '5'], 'jornada': 'manana',
        }, creado_por_id=self.lider_sis.id)
        pi.guardar_asignacion({
            'instructor_id': self.ana.id, 'ficha_id': self.ficha_sis.id, 'competencia': COMP_TEC,
            'fecha_inicio': '2026-11-17', 'fecha_fin': '2026-11-18',
            'dias_semana': ['1', '2'], 'jornada': 'tarde',
        }, creado_por_id=self.lider_sis.id)

        self._entrar(self.lider_sis)
        html = self.client.get('/programacion/?vista=mes&perspectiva=jornadas&fecha=2026-11-18').get_data(as_text=True)
        self.assertIn('<optgroup label="Mi equipo">', html)
        self.assertIn('<optgroup label="Otros equipos (apoyo transversal)">', html)
        self.assertIn('<optgroup label="Fichas de mi equipo">', html)
        self.assertIn('Bloqueado · Ficha 2900001', html)
        self.assertIn('Parcial · Ficha 2900001', html)
        self.assertIn('Completar', html)
        self.assertIn('prg-carril--editable', html)
        self.assertIn('prg-carril-editar', html)
        self.assertIn('data-prg-editar', html)
        self.assertIn('Copiar periodo', html)
        self.assertIn('Exportar Excel', html)
