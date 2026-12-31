"""Pruebas de Fase 2: Torre de Control (4 capas), Mi Jornada Hoy e importadores idempotentes."""

from __future__ import annotations

import unittest
from datetime import date, datetime

from app import create_app, db
from app.models.alertas import Alerta
from app.models.ambiente import Ambiente
from app.models.aprendiz import Aprendiz
from app.models.archivo_ficha import ArchivoFichaVersion, TIPO_REPORTE_JUICIOS
from app.models.comite import ESTADO_RADICADA, RemisionComite
from app.models.equipo import EquipoEjecutor
from app.models.ficha import Ficha
from app.models.instructor import Instructor, VINCULACION_CONTRATISTA, VINCULACION_PLANTA
from app.models.programacion import AsignacionProgramacion
from app.models.tarea import Entrega, Tarea
from app.services.importadores_svp import deduplicar_lote, huella_fila
from app.services.mi_jornada import construir_mi_jornada
from app.services.torre_control import construir_torre_control


class Fase2TorreJornadaTest(unittest.TestCase):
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

        self.eq = EquipoEjecutor(nombre='Sistemas', activo=True)
        db.session.add(self.eq)
        db.session.flush()

        self.coord = Instructor(nombre='Coord', correo='c2@sena.edu.co', rol='coordinacion', activo=True)
        self.coord.set_password('Clave123!')
        self.inst = Instructor(
            nombre='Ana', correo='a2@sena.edu.co', rol='colaborador', equipo_id=self.eq.id,
            tipo_vinculacion=VINCULACION_PLANTA, activo=True,
        )
        self.inst.set_password('Clave123!')
        self.ops = Instructor(
            nombre='Beto', correo='b2@sena.edu.co', rol='colaborador', equipo_id=self.eq.id,
            tipo_vinculacion=VINCULACION_CONTRATISTA, contrato_fin=date(2026, 12, 20), activo=True,
        )
        self.ops.set_password('Clave123!')
        db.session.add_all([self.coord, self.inst, self.ops])
        db.session.flush()

        self.amb = Ambiente(nombre='Aula 1', codigo='A1', tipo='aula', estado='mantenimiento')
        db.session.add(self.amb)
        db.session.flush()

        self.ficha = Ficha(
            codigo='3400100', nombre_programa='ADSO', modalidad='presencial',
            instructor_id=self.inst.id, equipo_id=self.eq.id, ambiente_id=self.amb.id,
            fecha_inicio=date(2026, 1, 1), fecha_fin=date(2027, 12, 31),
        )
        self.ficha_des = Ficha(
            codigo='3400200', nombre_programa='Redes', modalidad='virtual',
            instructor_id=self.inst.id, equipo_id=self.eq.id,
            fecha_inicio=date(2026, 1, 1), fecha_fin=date(2027, 12, 31),
        )
        db.session.add_all([self.ficha, self.ficha_des])
        db.session.flush()

        self.ap = Aprendiz(
            documento='2001', nombre='Juan', apellidos='Pérez',
            ficha_id=self.ficha.id, estado='EN_FORMACION',
        )
        db.session.add(self.ap)
        db.session.flush()

        db.session.add(Alerta(
            aprendiz_id=self.ap.id, ficha_id=self.ficha.id,
            nivel='roja', titulo='Riesgo', mensaje='3 faltas', estado='activa',
        ))
        db.session.add(RemisionComite(
            ficha_id=self.ficha.id, aprendiz_id=self.ap.id,
            creada_por=self.inst.id, estado=ESTADO_RADICADA, fecha_informe=date(2026, 11, 1),
        ))
        db.session.add(ArchivoFichaVersion(
            ficha_id=self.ficha_des.id, instructor_id=self.inst.id, tipo=TIPO_REPORTE_JUICIOS,
            version=1, nombre_archivo='j.xlsx', ruta_archivo='j.xlsx', estado='procesado',
            creado_en=datetime(2026, 10, 1, 12, 0),
        ))
        db.session.add(AsignacionProgramacion(
            instructor_id=self.inst.id, ficha_id=self.ficha.id,
            fecha_inicio=date(2026, 12, 1), fecha_fin=date(2026, 12, 31),
            dias_semana=63, jornada='manana',
        ))
        tarea = Tarea(ficha_id=self.ficha.id, instructor_id=self.inst.id, titulo='T1', descripcion='D')
        db.session.add(tarea)
        db.session.flush()
        db.session.add(Entrega(tarea_id=tarea.id, aprendiz_id=self.ap.id, estado_revision='pendiente'))
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def test_torre_control_y_mi_jornada_y_rutas(self):
        hoy = date(2026, 12, 10)
        tc = construir_torre_control(hoy=hoy)
        self.assertEqual(tc['capa_ejecutiva']['fichas_activas'], 2)
        self.assertEqual(tc['capa_riesgo']['alertas_rojas'], 1)
        self.assertEqual(tc['capa_riesgo']['remisiones_activas'], 1)
        self.assertEqual(tc['capa_operativa']['ops_por_vencer'], 1)
        self.assertEqual(tc['capa_operativa']['ambientes_mantenimiento'], 1)
        self.assertEqual(tc['capa_trazabilidad']['fichas_sin_reporte'], 1)
        self.assertEqual(tc['capa_trazabilidad']['fichas_desactualizadas'], 1)

        mj = construir_mi_jornada(self.inst, hoy=hoy)
        self.assertEqual(len(mj['bloques_hoy']), 1)
        self.assertEqual(len(mj['alertas_rojas']), 1)
        self.assertEqual(mj['entregas_por_revisar'], 1)

        self.client.post('/login', data={'correo': 'c2@sena.edu.co', 'password': 'Clave123!'})
        self.assertEqual(self.client.get('/coordinacion/torre-control').status_code, 200)
        self.client.post('/logout')
        self.client.post('/login', data={'correo': 'a2@sena.edu.co', 'password': 'Clave123!'})
        self.assertEqual(self.client.get('/coordinacion/torre-control').status_code, 403)
        self.assertEqual(self.client.get('/instructor/mi-jornada-hoy').status_code, 200)

    def test_importadores_svp_idempotentes(self):
        f1 = {'doc': '123', 'ficha': '3400100'}
        h1 = huella_fila('sofia_plus', f1)
        res = deduplicar_lote('sofia_plus', [f1, f1, {'doc': '456', 'ficha': '3400100'}], {h1})
        self.assertEqual(len(res['nuevas']), 1)
        self.assertEqual(res['omitidas'], 2)
        with self.assertRaises(ValueError):
            deduplicar_lote('desconocida', [])
