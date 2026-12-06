"""Pruebas unitarias (Tier 1) del motor pedagógico y generador Excel GFPI-F-134 V05."""

import tempfile
import unittest
from datetime import date
from pathlib import Path

import openpyxl

from app.services.planeacion import parsear_planeacion
from app.services.planeacion_comparador import (
    aplicar_datos_cargada_a_v05,
    combinar_ediciones_en_regeneracion,
    comparar_cargada_vs_v05,
    detectar_version_formato_xlsx,
)
from app.services.planeacion_pedagogia_texto import (
    inferir_fase_competencia,
    sintetizar_actividad_aprendizaje,
    sintetizar_ambiente,
    sintetizar_estrategias,
    sintetizar_evidencia,
    sintetizar_instructores,
    sintetizar_materiales,
)
from app.services.planeacion_propuesta import repartir_horas_competencia
from app.services.planeacion_temporal import (
    asignar_actividades_proyecto_y_tiempos,
    peso_complejidad_rap,
    repartir_horas_ponderadas,
)
from app.services.planeacion_xlsx import generar_excel_gfpi_f_134_v05
from app.services.programa_formacion import parsear_programa
from app.services.programa_formacion_detalle import (
    extraer_dotacion_ambientes,
    extraer_materiales_programa,
    extraer_metadatos_extendidos,
    segmentar_items_por_rap,
)
from tests.apoyo_programa import crear_programa_pdf


class ProgramaDetalleYTextoTestCase(unittest.TestCase):
    def test_metadatos_extendidos_titulada_y_complementaria(self):
        titulada = (
            'ANALISIS Y DESARROLLO DE SOFTWARE.\n'
            'El programa aún se encuentra vigente\n1\n1.2. Código\nPrograma:\n'
            '1.3. Versión\nPrograma:\n228118\n1.6 Tipo de\nprograma TITULADO\n'
            '1.7 Título o\ncertificado que\nobtendrá\nTECNÓLOGO\n'
        )
        meta_tit = extraer_metadatos_extendidos(titulada)
        self.assertEqual(meta_tit['version_programa'], '1')
        self.assertEqual(meta_tit['tipo_programa'], 'Titulada')
        self.assertEqual(meta_tit['titulo_certificado'], 'TECNÓLOGO')

        comp = (
            'CURSO DE ANALÍTICA DE DATOS\n'
            '1.3. Versión Programa: 2\n'
            '1.6 Tipo de programa COMPLEMENTARIA\n'
        )
        meta_comp = extraer_metadatos_extendidos(comp)
        self.assertEqual(meta_comp['version_programa'], '2')
        self.assertEqual(meta_comp['tipo_programa'], 'Complementaria')

    def test_dotacion_ambientes_materiales_y_segmentacion_por_rap(self):
        texto = (
            '3.4 DOTACIÓN MÍNIMA DE AMBIENTES DE APRENDIZAJE PARA LA COMPETENCIA DE\n'
            '3.4.1 Caracterización de ambiente mínimo\n* Área mínima : 70 mt2\n'
            '3.4.2 Maquinaria y Equipo Especializado\n* 26 Computadoras\n'
            '3.4.3 Software Especializado\n* Sistemas operativos.\n'
            '4. CONTENIDOS CURRICULARES DE LA COMPETENCIA\n'
            '4.9 MATERIALES DE FORMACIÓN\n'
            'Tipo Material Descripción del Material Codificación ORIONS Unidades Cantidad\n'
            '* Marcadores borrables\n'
            '6. CONTROL DEL DOCUMENTO\n'
        )
        amb = extraer_dotacion_ambientes(texto)
        self.assertEqual(amb['caracterizacion'], ['Área mínima : 70 mt2'])
        self.assertEqual(amb['maquinaria_equipo'], ['26 Computadoras'])
        self.assertEqual(amb['software'], ['Sistemas operativos.'])
        self.assertEqual(extraer_materiales_programa(texto), ['Marcadores borrables'])

        resultados = [
            {'numero': '01', 'nombre': 'CARACTERIZAR LOS PROCESOS DE LA ORGANIZACIÓN.'},
            {'numero': '02', 'nombre': 'RECOLECTAR INFORMACIÓN DEL SOFTWARE.'},
        ]
        items_enc = [
            'CARACTERIZAR LOS PROCESOS DE LA ORGANIZACIÓN:',
            'IDENTIFICAR PROCESOS DE LA ORGANIZACIÓN.',
            'RECOLECTAR INFORMACIÓN DEL SOFTWARE:',
            'DISEÑAR INSTRUMENTOS.',
        ]
        seg = segmentar_items_por_rap(items_enc, resultados)
        self.assertEqual(seg[0], ['IDENTIFICAR PROCESOS DE LA ORGANIZACIÓN.'])
        self.assertEqual(seg[1], ['DISEÑAR INSTRUMENTOS.'])

        items_num = [
            'Analizar la relación del trabajo (1)',
            'Integrar acciones solidarias (2)',
        ]
        seg_num = segmentar_items_por_rap(items_num, resultados)
        self.assertEqual(seg_num[0], ['Analizar la relación del trabajo (1)'])
        self.assertEqual(seg_num[1], ['Integrar acciones solidarias (2)'])

        self.assertEqual(segmentar_items_por_rap(['Único ítem'], [resultados[0]]), {0: ['Único ítem']})
        self.assertEqual(segmentar_items_por_rap([], resultados), {})

        # Distribución por afinidad cuando el PDF trae lista plana sin subtítulos (incluyendo empates)
        planos = [
            'Procesos de la organización y mapeo',
            'Técnicas de recolección de información',
            'Organización de procesos e información',
            'Lineamiento general complementario',
        ]
        seg_af = segmentar_items_por_rap(planos, resultados)
        self.assertEqual(sum(len(v) for v in seg_af.values()), 4)
        self.assertIn('Procesos de la organización y mapeo', seg_af[0])
        self.assertIn('Técnicas de recolección de información', seg_af[1])

    def test_repartir_horas_competencia_cuadra_exacto(self):
        reparto = repartir_horas_competencia(144, 4, 80)
        self.assertEqual(len(reparto), 4)
        self.assertEqual(sum(d + i for d, i in reparto), 144)

        reparto_impar = repartir_horas_competencia(48, 5, 75)
        self.assertEqual(sum(d + i for d, i in reparto_impar), 48)
        self.assertEqual(repartir_horas_competencia(0, 2, 80), [(0, 0), (0, 0)])

    def test_sintesis_pedagogica_fases_modalidades_y_tipos(self):
        self.assertEqual(
            inferir_fase_competencia('Inducción', 'transversal', tipo_formacion='Complementaria'),
            ('No aplica', 'No aplica'),
        )
        self.assertEqual(inferir_fase_competencia('Inducción', 'transversal')[0], 'ANÁLISIS')
        self.assertEqual(inferir_fase_competencia('Etapa Práctica', 'productiva')[0], 'EVALUACIÓN')
        self.assertEqual(inferir_fase_competencia('Inglés', 'ingles', indice_rap=3, total_raps=4)[0], 'EVALUACIÓN')
        self.assertEqual(inferir_fase_competencia('Comunicación', 'transversal', indice_rap=0)[0], 'ANÁLISIS')
        self.assertEqual(inferir_fase_competencia('Ética', 'transversal', indice_rap=1)[0], 'EJECUCIÓN')
        self.assertEqual(inferir_fase_competencia('Emprendimiento', 'transversal', indice_rap=0, total_raps=2)[0], 'EJECUCIÓN')
        self.assertEqual(inferir_fase_competencia('Modelado de software', 'tecnica', 'Diseñar la arquitectura')[0], 'PLANEACIÓN')
        self.assertEqual(inferir_fase_competencia('Especificación de requisitos', 'tecnica', 'Caracterizar procesos')[0], 'ANÁLISIS')
        self.assertEqual(inferir_fase_competencia('Calidad de software', 'tecnica', 'Verificar el sistema')[0], 'EVALUACIÓN')
        self.assertEqual(inferir_fase_competencia('Construcción de software', 'tecnica', 'Codificar módulos')[0], 'EJECUCIÓN')
        self.assertEqual(
            inferir_fase_competencia(
                '220501096 - CONSTRUCCIÓN DEL SOFTWARE — Desarrollar la solución de software de acuerdo con el diseño',
                'tecnica',
                '01 - PLANEAR ACTIVIDADES DE CONSTRUCCIÓN',
                nombre_oficial='CONSTRUCCIÓN DEL SOFTWARE.',
            )[0],
            'EJECUCIÓN',
        )
        self.assertEqual(
            inferir_fase_competencia(
                '220501097 - IMPLANTACIÓN DEL SOFTWARE — Implementar la solución de acuerdo con requisitos de operación',
                'tecnica',
                '01 - PLANEAR ACTIVIDADES DE IMPLANTACIÓN',
                nombre_oficial='IMPLANTACIÓN DEL SOFTWARE.',
            )[0],
            'EVALUACIÓN',
        )

        act = sintetizar_actividad_aprendizaje('01 Caracterizar procesos', ['Identificar procesos'], 'tecnica')
        self.assertIn('Caracterizar procesos', act)
        self.assertIn('etapa productiva', sintetizar_actividad_aprendizaje('', [], 'productiva').lower())

        ev = sintetizar_evidencia('01 Caracterizar', ['Teoría general'], ['Diagramar'], ['Identifica'], 'tecnica')
        self.assertIn('Evidencias de Conocimiento:', ev)
        self.assertIn('Evidencias de Desempeño:', ev)
        self.assertIn('Evidencias de Producto:', ev)
        self.assertIn('Bitácoras', sintetizar_evidencia('', [], [], [], 'productiva'))

        self.assertIn('proyectos', sintetizar_estrategias('tecnica').lower())
        self.assertIn('LMS', sintetizar_ambiente('Virtual', {}, 'tecnica', 'Regional Santander'))
        self.assertIn('Agroempresarial del Oriente', sintetizar_ambiente('Presencial', {'tic': ['Conectividad']}, 'tecnica', 'Regional Santander, Centro de Gestión Agroempresarial del Oriente'))
        self.assertIn('LMS', sintetizar_materiales('Virtual', [], 'transversal'))
        self.assertIn('Marcador', sintetizar_materiales('Presencial', ['Marcador'], 'tecnica'))
        self.assertIn('Ana Pérez', sintetizar_instructores('Software', 'tecnica', {}, ['Ana Pérez']))
        self.assertIn('Bilingüismo', sintetizar_instructores('Inglés', 'ingles', {}, []))
        self.assertIn('Matemáticas', sintetizar_instructores('Matemáticas', 'transversal', {}, []))
        self.assertIn('TIC', sintetizar_instructores('TIC', 'transversal', {}, []))
        self.assertIn('Ingeniero', sintetizar_instructores('Competencia nueva', 'transversal', {'requisitos_academicos': 'Ingeniero afín.'}, []))
        self.assertEqual(sintetizar_instructores('Competencia nueva', 'transversal', {}, []), '1 Instructor transversal')
        self.assertEqual(sintetizar_actividad_aprendizaje('', [], 'tecnica'), 'Desarrollar la actividad formativa asociada al resultado de aprendizaje.')
        self.assertIn('Otro Centro', sintetizar_ambiente('Presencial', {}, 'tecnica', 'Otro Centro'))
        self.assertIn('Guía de aprendizaje', sintetizar_materiales('Presencial', [], 'transversal'))

    def test_genera_excel_gfpi_f_134_v05_oficial_y_es_parseable(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta_pdf = crear_programa_pdf(carpeta)
            programa = parsear_programa(ruta_pdf)
            self.assertEqual(programa['metadata']['tipo_programa'], 'Titulada')

            datos = {
                'encabezado': {
                    'clasificacion_informacion': 'publica_clasificada',
                    'fecha_elaboracion': date(2026, 12, 5).strftime('%Y-%m-%d'),
                    'denominacion_programa': programa['metadata']['nombre_programa'],
                    'modalidad_formacion': 'Presencial',
                    'tipo_formacion': 'Titulada',
                    'codigo_version_programa': '228118 v 1',
                    'nombre_proyecto': 'Sistema de gestión CGAO Vélez',
                    'codigo_proyecto': 'PRY-CGAO-01',
                    'regional_centro': 'Regional Santander, Centro de Gestión Agroempresarial del Oriente',
                },
                'equipo_curricular': [
                    {'nombre': 'Miguel Ángel Tejedor', 'regional_centro': 'Regional Santander, Centro de Gestión Agroempresarial del Oriente'},
                ],
                'filas': [
                    {
                        'fase': 'ANÁLISIS',
                        'actividad_proyecto': 'AP01. Diagnosticar necesidades',
                        'competencia': '220501092 - ESPECIFICACIÓN DE REQUISITOS',
                        'resultado_aprendizaje': '01 - Caracterizar los procesos de la organización.',
                        'saberes_conceptos': '• Teoría general de sistemas',
                        'saberes_proceso': '• Identificar procesos',
                        'criterios_evaluacion': '• Identifica procesos de la organización',
                        'actividad_aprendizaje': 'Caracterizar los procesos del sistema',
                        'horas_directas': 58,
                        'horas_independientes': 14,
                        'evidencia': 'Evidencias de Conocimiento: Cuestionario',
                        'estrategias_didacticas': 'Aprendizaje basado en proyectos',
                        'ambiente': 'Ambiente CGAO Subsede Vélez',
                        'materiales': 'Guía de aprendizaje y marcadores',
                        'instructores_responsables': '1 Instructor técnico',
                        'observaciones': '',
                        'trimestre_mes': 'Trimestre 1 · Mes 1-2 (Dic 2026 - Ene 2027)',
                    },
                    {
                        'fase': 'ANÁLISIS',
                        'actividad_proyecto': 'AP01. Diagnosticar necesidades',
                        'competencia': '220501092 - ESPECIFICACIÓN DE REQUISITOS',
                        'resultado_aprendizaje': '02 - Recolectar información del software.',
                        'saberes_conceptos': '• Elicitación de requisitos',
                        'saberes_proceso': '• Aplicar instrumentos',
                        'criterios_evaluacion': '• Diseña instrumentos',
                        'actividad_aprendizaje': 'Elaborar instrumentos de recolección',
                        'horas_directas': 58,
                        'horas_independientes': 14,
                        'evidencia': 'Evidencias de Producto: Informe',
                        'estrategias_didacticas': 'Estudio de casos',
                        'ambiente': 'Ambiente CGAO Subsede Vélez',
                        'materiales': 'Guía de aprendizaje',
                        'instructores_responsables': '1 Instructor técnico',
                        'observaciones': '',
                        'trimestre_mes': 'Trimestre 1 · Mes 1-2 (Dic 2026 - Ene 2027)',
                    },
                ],
            }
            contenido = generar_excel_gfpi_f_134_v05(datos)
            ruta_xlsx = Path(carpeta) / 'gfpi_v05.xlsx'
            ruta_xlsx.write_bytes(contenido)

            wb = openpyxl.load_workbook(ruta_xlsx, data_only=False)
            self.assertEqual(wb.sheetnames, ['PLANEACION', 'INSTRUCTIVO'])
            ws = wb['PLANEACION']
            self.assertEqual(ws['P2'].value, 'Versión: 05')
            self.assertIn('GFPI-F-134', ws['P1'].value)
            self.assertEqual(ws['J4'].value, 'X')
            self.assertEqual(ws['E4'].value or '', '')
            self.assertEqual(wb['INSTRUCTIVO']['D4'].value, 'X')
            self.assertIsNone(ws['Q15'].value)
            self.assertIn('TRIMESTRE Y MES', ws['R15'].value)
            self.assertIn('$A$1:$P$', str(ws.print_area))

            leido = parsear_planeacion(ruta_xlsx)
            self.assertEqual(leido['metadata']['nombre_programa'], 'ANALISIS Y DESARROLLO DE SOFTWARE.')
            self.assertEqual(leido['metadata']['fecha_elaboracion'], date(2026, 12, 5))
            self.assertEqual(leido['resumen']['resultados'], 2)
            self.assertEqual(leido['resumen']['horas_total'], 144.0)
            self.assertEqual(leido['unidades'][0]['trimestre'], 'Trimestre 1')

    def test_ponderacion_horaria_ap_secuenciales_y_columna_trimestre_mes(self):
        from types import SimpleNamespace
        p_bajo = peso_complejidad_rap('01 Planear actividades', ['A'], ['B'], ['C'])
        p_alto = peso_complejidad_rap('04 Codificar el software', ['A'] * 10, ['B'] * 5, ['C'] * 5)
        self.assertGreater(p_alto, p_bajo)
        rep = repartir_horas_ponderadas(1008, [p_bajo, p_alto], 80)
        self.assertEqual(sum(d + i for d, i in rep), 1008)
        self.assertGreater(sum(rep[1]), sum(rep[0]))
        rep_ajuste = repartir_horas_ponderadas(3, [0.1, 0.1, 10.0], 80)
        self.assertEqual(sum(d + i for d, i in rep_ajuste), 3)

        filas_sim = [
            {
                'fase': 'ANÁLISIS', 'competencia': 'Inducción', 'competencia_tipo': 'transversal',
                'rap_numero': '01', 'horas_directas': 38, 'horas_independientes': 10, 'es_etapa_practica': False,
            },
            {
                'fase': 'EJECUCIÓN', 'competencia': '220501096 - CONSTRUCCIÓN DEL SOFTWARE', 'competencia_tipo': 'tecnica',
                'rap_numero': '04', 'horas_directas': 320, 'horas_independientes': 80, 'es_etapa_practica': False,
            },
            {
                'fase': 'EVALUACIÓN', 'competencia': 'ETAPA PRÁCTICA', 'competencia_tipo': 'productiva',
                'rap_numero': '01', 'horas_directas': 0, 'horas_independientes': 0, 'es_etapa_practica': True,
            },
        ]
        ficha_fechas = SimpleNamespace(fecha_inicio=date(2025, 8, 1), fecha_fin=date(2027, 10, 31), duracion_productiva_meses=6)
        asignar_actividades_proyecto_y_tiempos(filas_sim, ficha=ficha_fechas, horas_lectivas_totales=448, tipo_formacion='Titulada')
        self.assertTrue(filas_sim[0]['actividad_proyecto'].startswith('AP01.'))
        self.assertIn('Trimestre', filas_sim[0]['trimestre_mes'])
        self.assertIn('Ago 2025', filas_sim[0]['trimestre_mes'])
        self.assertIn('Etapa Productiva', filas_sim[2]['trimestre_mes'])

        # Sin fechas configuradas: calcula trimestre y mes relativos
        asignar_actividades_proyecto_y_tiempos(filas_sim, ficha=None, horas_lectivas_totales=448, tipo_formacion='Titulada')
        self.assertIn('Trimestre 1 · Mes', filas_sim[0]['trimestre_mes'])

    def test_comparador_cargada_vs_v05_migracion_y_preservacion(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta_v04 = Path(carpeta) / 'v04.xlsx'
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = 'PLANEACION'
            ws['P1'] = 'Versión: 04'
            ws['P2'] = 'Código: GFPI-F-134'
            wb.save(ruta_v04)
            self.assertEqual(detectar_version_formato_xlsx(ruta_v04), 'V04')

        self.assertEqual(comparar_cargada_vs_v05(None, {'filas': []})['disponible'], False)
        info_cargada = {
            'version_archivo': type('Ver', (), {'nombre_archivo': 'plan_v04.xlsx'})(),
            'version_formato': 'V04',
            'es_generada_panel': False,
            'contenido': {
                'metadata': {'nombre_proyecto': 'Proyecto CGAO Vélez', 'codigo_proyecto': 'PRY-01', 'modalidad_formacion': 'Presencial'},
                'resumen': {'horas_total': 48, 'horas_directas': 48, 'horas_independientes': 0},
                'unidades': [{'rap': '01 - Caracterizar los procesos', 'instructores': ['Instructor Técnico'], 'trimestre': ''}],
            },
        }
        datos_v05 = {
            'encabezado': {'nombre_proyecto': '', 'codigo_proyecto': ''},
            'filas': [
                {'competencia': 'Requisitos', 'resultado_aprendizaje': '01 - Caracterizar los procesos', 'horas_directas': 58, 'horas_independientes': 14},
                {'competencia': 'Requisitos', 'resultado_aprendizaje': '02 - Recolectar información', 'horas_directas': 58, 'horas_independientes': 14},
            ],
        }
        comp = comparar_cargada_vs_v05(info_cargada, datos_v05)
        self.assertTrue(comp['disponible'])
        self.assertEqual(comp['faltantes_count'], 1)
        self.assertGreaterEqual(len(comp['recomendaciones']), 4)

        migrado, total_rap = aplicar_datos_cargada_a_v05(info_cargada, datos_v05)
        self.assertEqual(total_rap, 1)
        self.assertEqual(migrado['encabezado']['nombre_proyecto'], 'Proyecto CGAO Vélez')
        self.assertEqual(migrado['filas'][0]['instructores_responsables'], 'Instructor Técnico')

        nuevas = [
            {'resultado_aprendizaje': '01 - Caracterizar los procesos', 'observaciones': '', 'horas_directas': 40},
            {'resultado_aprendizaje': '02 - Recolectar información', 'observaciones': '', 'horas_directas': 40},
        ]
        previas = [
            {'resultado_aprendizaje': '01 - Caracterizar los procesos', 'observaciones': 'Editada manual', 'horas_directas': 60},
        ]
        comb = combinar_ediciones_en_regeneracion(nuevas, previas)
        self.assertEqual(comb[0]['observaciones'], 'Editada manual')
        self.assertEqual(comb[0]['horas_directas'], 60)
        self.assertEqual(comb[1]['horas_directas'], 40)
