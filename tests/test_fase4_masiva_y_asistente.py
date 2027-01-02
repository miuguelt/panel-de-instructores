"""Pruebas de Fase 4: carga masiva SOFIA Plus (.xlsx/.zip) y asistente de programación."""

from __future__ import annotations

import io
import unittest
import zipfile
from datetime import date
from unittest.mock import patch

from werkzeug.datastructures import FileStorage

from app import create_app, db
from app.models.ambiente import Ambiente
from app.models.archivo_ficha import ArchivoFichaVersion, TIPO_PLANEACION
from app.models.equipo import EquipoEjecutor
from app.models.ficha import Ficha
from app.models.instructor import Instructor, VINCULACION_CONTRATISTA, VINCULACION_PLANTA
from app.models.programacion import AsignacionProgramacion
from app.services.importacion_masiva_sofia import extraer_archivos_lote_sofia, procesar_lote_sofia
from app.services.programacion_asistente import (
    construir_radar_brechas_asistente,
    detectar_brechas_competencias_ficha,
    sugerir_asignaciones_para_brecha,
)


def _crear_zip(entradas: dict[str, bytes]) -> FileStorage:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as zf:
        for nombre, data in entradas.items():
            zf.writestr(nombre, data)
    buf.seek(0)
    return FileStorage(stream=buf, filename='lote.zip')


class Fase4MasivaYAsistenteTest(unittest.TestCase):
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

        self.coord = self._inst('Coord', 'c4@sena.edu.co', 'coordinacion')
        self.lider = self._inst('Líder', 'l4@sena.edu.co', 'colaborador', self.eq.id, VINCULACION_PLANTA)
        self.doc_libre = self._inst('Doc Libre', 'dl@sena.edu.co', 'colaborador', self.eq.id, VINCULACION_PLANTA)
        self.doc_libre2 = self._inst('Doc Libre Dos', 'dl2@sena.edu.co', 'colaborador', self.eq.id, VINCULACION_PLANTA)
        self.doc_ocupado = self._inst('Doc Ocupado', 'do@sena.edu.co', 'colaborador', self.eq.id, VINCULACION_CONTRATISTA, horas_objetivo=80)
        self.eq.lider_id = self.lider.id

        self.amb_hab = Ambiente(nombre='Sala A', codigo='SA', sede='Vélez', tipo='sala_sistemas', estado='disponible')
        self.amb_alt = Ambiente(nombre='Sala B', codigo='SB', sede='Vélez', tipo='sala_sistemas', estado='disponible')
        self.amb_ext = Ambiente(nombre='Aula C', codigo='AC', sede='Barbosa', tipo='aula', estado='disponible')
        db.session.add_all([self.amb_hab, self.amb_alt, self.amb_ext])
        db.session.flush()

        self.ficha = Ficha(
            codigo='3700100', nombre_programa='ADSO', instructor_id=self.lider.id,
            equipo_id=self.eq.id, ambiente_id=self.amb_hab.id,
            fecha_inicio=date(2026, 1, 1), fecha_fin=date(2027, 12, 31),
        )
        self.ficha_otra = Ficha(
            codigo='3700200', nombre_programa='Redes', instructor_id=self.doc_ocupado.id,
            equipo_id=self.eq.id, ambiente_id=self.amb_hab.id,
            fecha_inicio=date(2026, 1, 1), fecha_fin=date(2027, 12, 31),
        )
        db.session.add_all([self.ficha, self.ficha_otra])
        db.session.flush()

        # Planeación GPFI-F-134 con 2 competencias y horas reales
        db.session.add(ArchivoFichaVersion(
            ficha_id=self.ficha.id, instructor_id=self.lider.id, tipo=TIPO_PLANEACION,
            version=1, nombre_archivo='plan.xlsx', ruta_archivo='plan.xlsx', estado='procesado',
            contenido_extraido_json={
                'unidades': [
                    {'competencia': '220501092 - Especificar requisitos', 'horas_total': 120},
                    {'competencia': '220501093 - Construir software', 'horas_total': 200},
                ],
            },
        ))
        # doc_ocupado tiene choque en amb_hab en enero 2027 mañana
        db.session.add(AsignacionProgramacion(
            instructor_id=self.doc_ocupado.id, ficha_id=self.ficha_otra.id,
            ambiente_id=self.amb_hab.id, competencia='220501092 - Especificar requisitos',
            fecha_inicio=date(2027, 1, 4), fecha_fin=date(2027, 1, 29),
            dias_semana=31, jornada='manana',
        ))
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _inst(self, nombre, correo, rol, eq_id=None, vinc=None, horas_objetivo=None):
        i = Instructor(
            nombre=nombre, correo=correo, rol=rol, equipo_id=eq_id,
            tipo_vinculacion=vinc, horas_objetivo=horas_objetivo,
            activo=True, perfil_completo=True,
        )
        i.set_password('Clave123!')
        db.session.add(i)
        db.session.flush()
        return i

    def _entrar(self, usuario):
        with self.client.session_transaction() as sess:
            sess['_user_id'] = f'{usuario.id}:1'
            sess['_fresh'] = True

    def test_extraccion_zip_segura_y_lote_sofia(self):
        import os

        fixture = os.path.join(os.path.dirname(__file__), 'fixtures', 'rendimiento_metadatos.xls')
        if os.path.isfile(fixture):
            with open(fixture, 'rb') as fh:
                bytes_xls = fh.read()
        else:
            bytes_xls = b'no-valido'

        zip_fs = _crear_zip({
            '__MACOSX/._ignorar.xls': b'x',
            '../escape.xls': b'malicioso',
            'nota.txt': b'texto',
            'ok/reporte.xls': bytes_xls,
            'danado.xlsx': b'corrupto',
        })
        txt_fs = FileStorage(stream=io.BytesIO(b'abc'), filename='mal.txt')
        validos, omitidos = extraer_archivos_lote_sofia([zip_fs, txt_fs])
        self.assertEqual([f.filename for f in validos], ['reporte.xls', 'danado.xlsx'])
        self.assertTrue(any('no permitida' in o['motivo'].lower() for o in omitidos))

        # Modo asíncrono mockeado con un válido y un error aislado
        zip_async = _crear_zip({'a.xls': bytes_xls, 'b.xlsx': b'malo'})
        with patch('app.services.importacion_masiva_sofia.leer_metadata_archivo', side_effect=[
            {'codigo_ficha': '3800100', 'nombre_programa': 'ADSO'},
            ValueError('corrupto'),
        ]), patch('app.services.importacion_masiva_sofia.encolar_importacion') as mock_q, \
             patch('app.services.importacion_masiva_sofia.ArchivoService.guardar_crudo', return_value='tmp/a.xls'):
            res_async = procesar_lote_sofia([zip_async], self.coord.id, asincrono=True, queue_name='cola_test')
        self.assertEqual(res_async['exitosos'], 1)
        self.assertEqual(res_async['errores'], 1)
        mock_q.assert_called_once()

        # Modo síncrono con importador mockeado para verificar commit y aislamiento
        fs_ok = FileStorage(stream=io.BytesIO(b'ok'), filename='ok.xlsx')
        fs_err = FileStorage(stream=io.BytesIO(b'bad'), filename='bad.xlsx')
        with patch('app.services.importacion_masiva_sofia.importar_archivo', side_effect=[
            {'ficha': self.ficha, 'metadata': {}},
            RuntimeError('fallo controlado'),
        ]), patch('app.services.importacion_masiva_sofia.crear_version') as mock_cv, \
             patch('app.services.importacion_masiva_sofia.actualizar_estado'):
            mock_cv.return_value = object()
            res_sync = procesar_lote_sofia([fs_ok, fs_err], self.coord.id, asincrono=False)
        self.assertEqual(res_sync['exitosos'], 1)
        self.assertEqual(res_sync['errores'], 1)

        # Ruta web
        self._entrar(self.coord)
        self.assertEqual(self.client.get('/coordinacion/importacion-masiva-sofia').status_code, 200)
        resp_post = self.client.post(
            '/coordinacion/importacion-masiva-sofia',
            data={'archivos': (io.BytesIO(b'zip-bad'), 'mal.zip')},
            content_type='multipart/form-data',
        )
        self.assertEqual(resp_post.status_code, 200)
        self.assertIn('Carga masiva SOFIA Plus', resp_post.get_data(as_text=True))

    def test_asistente_brechas_sugerencias_y_aplicacion(self):
        brechas = detectar_brechas_competencias_ficha(self.ficha)
        self.assertEqual(len(brechas), 2)
        self.assertEqual(brechas[0]['horas_faltantes'], 200.0)

        sugs = sugerir_asignaciones_para_brecha(
            self.ficha, '220501092 - Especificar requisitos',
            date(2027, 1, 4), date(2027, 1, 15), 'manana', actor=self.coord, top_n=3,
        )
        ids_sug = [s['instructor'].id for s in sugs]
        self.assertNotIn(self.doc_ocupado.id, ids_sug)
        self.assertIn(self.doc_libre.id, ids_sug)
        # amb_hab está ocupado por ficha_otra, debe elegir amb_alt (misma sede Vélez)
        self.assertEqual(sugs[0]['ambiente'].id, self.amb_alt.id)

        radar = construir_radar_brechas_asistente(self.lider, date(2027, 1, 4), date(2027, 1, 15), ficha_id=self.ficha.id)
        self.assertEqual(len(radar['radar']), 2)
        self.assertEqual(radar['ficha_sel'].id, self.ficha.id)

        # Colaborador normal no accede
        self._entrar(self.doc_libre)
        self.assertEqual(self.client.get('/programacion/asistente').status_code, 403)
        self.assertEqual(
            self.client.post('/programacion/asistente/aplicar', data={'ficha_id': self.ficha.id, 'instructor_id': self.doc_libre.id}).status_code,
            403,
        )

        # Líder aplica sugerencia en 1 clic
        self._entrar(self.lider)
        resp_get = self.client.get('/programacion/asistente?desde=2027-01-04&hasta=2027-01-15')
        self.assertEqual(resp_get.status_code, 200)
        self.assertIn('Asistente de programación', resp_get.get_data(as_text=True))

        resp_ap = self.client.post('/programacion/asistente/aplicar', data={
            'ficha_id': str(self.ficha.id),
            'instructor_id': str(self.doc_libre.id),
            'ambiente_id': str(self.amb_alt.id),
            'competencia': '220501092 - Especificar requisitos',
            'fecha_inicio': '2027-01-04',
            'fecha_fin': '2027-01-15',
            'jornada': 'manana',
        }, follow_redirects=True)
        self.assertEqual(resp_ap.status_code, 200)
        self.assertIn('Asignación creada', resp_ap.get_data(as_text=True))
        self.assertEqual(AsignacionProgramacion.query.filter_by(ficha_id=self.ficha.id, instructor_id=self.doc_libre.id).count(), 1)
