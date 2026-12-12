"""Guía estructurada del Reglamento del Aprendiz (Acuerdo 009 de 2024) para el panel del aprendiz.

Consume únicamente las referencias verificadas en ``normativa_sena`` para que
cada artículo, numeral y página citada coincida con el PDF oficial del proyecto.
"""

from __future__ import annotations

from app.services.normativa_sena import ACUERDO_009, obtener_fundamento, obtener_norma

SECCIONES_REGLAMENTO_APRENDIZ = (
    {
        'id': 'asistencia',
        'titulo': 'Asistencia, inasistencias y justificaciones',
        'icono': 'calendar-check',
        'resumen': 'Plazos y requisitos para excusar una ausencia sin afectar tu proceso.',
        'claves': ('plazo_justificacion', 'inasistencia_injustificada', 'deber_justificar', 'deber_puntualidad'),
    },
    {
        'id': 'desercion',
        'titulo': 'Causales de deserción',
        'icono': 'alert-triangle',
        'resumen': 'Cuándo las inasistencias o la falta de gestión activan reporte al comité.',
        'claves': (
            'consecutivas_injustificadas',
            'acumuladas_proceso',
            'procedimiento_desercion_inasistencia',
            'productiva_vencida',
            'aplazamiento_vencido',
        ),
    },
    {
        'id': 'deberes',
        'titulo': 'Deberes y veracidad documental',
        'icono': 'shield-check',
        'resumen': 'Compromisos diarios con tu formación, documentación, ambientes y evidencias.',
        'claves': (
            'deber_evidencias',
            'deber_autoria',
            'deber_documentacion',
            'deber_bienes',
            'deber_seguridad',
            'deber_plataformas',
            'deber_novedades',
            'deber_productiva',
        ),
    },
    {
        'id': 'prohibiciones',
        'titulo': 'Prohibiciones clave',
        'icono': 'ban',
        'resumen': 'Conductas expresamente prohibidas que configuran faltas graves o gravísimas.',
        'claves': (
            'prohibicion_fraude',
            'prohibicion_tic',
            'prohibicion_convivencia',
            'prohibicion_danos',
            'prohibicion_sustancias_armas',
            'prohibicion_discriminacion',
        ),
    },
    {
        'id': 'novedades',
        'titulo': 'Novedades académicas',
        'icono': 'repeat',
        'resumen': 'Reglas para solicitar traslado, aplazamiento, reintegro o retiro voluntario.',
        'claves': ('traslado', 'aplazamiento', 'reintegro_solicitud', 'retiro_voluntario'),
    },
    {
        'id': 'debido-proceso',
        'titulo': 'Medidas formativas y debido proceso',
        'icono': 'scale',
        'resumen': 'Tus garantías de defensa, llamados escritos, planes de mejoramiento y comité.',
        'claves': (
            'llamado_academico',
            'plan_academico',
            'llamado_disciplinario',
            'debido_proceso',
            'procedimiento_comite',
            'citacion_comite',
            'condicionamiento_matricula',
            'cancelacion_matricula',
        ),
    },
)

PREGUNTAS_FRECUENTES_REGLAMENTO = (
    {
        'pregunta': '¿Cuántos días tengo para justificar una inasistencia?',
        'respuesta': (
            'Tienes hasta cinco (5) días hábiles siguientes a la inasistencia no programada '
            'para informarla y aportar los soportes correspondientes (Art. 28, parágrafo 3).'
        ),
        'clave': 'plazo_justificacion',
    },
    {
        'pregunta': '¿Puedo avisar con anticipación si tengo una cita o diligencia programada?',
        'respuesta': (
            'Sí. Es tu deber reportar oportunamente al instructor las situaciones que afecten '
            'tu asistencia y presentar los soportes que acrediten la causal (Art. 8 num. 7-8 y Art. 28).'
        ),
        'clave': 'deber_justificar',
    },
    {
        'pregunta': '¿Cuándo se considera deserción por inasistencia?',
        'respuesta': (
            'En formación presencial, al tener tres (3) días continuos de inasistencia injustificada '
            'o acumular cinco (5) días no continuos durante todo el proceso (Art. 30, num. 1, lit. a).'
        ),
        'clave': 'consecutivas_injustificadas',
    },
    {
        'pregunta': '¿Qué ocurre si presento un documento alterado o información falsa?',
        'respuesta': (
            'Está expresamente prohibido aportar información que difiera de la real o alterar documentos '
            '(Art. 9, num. 1-4), además de incumplir el deber de veracidad documental (Art. 8, num. 23).'
        ),
        'clave': 'prohibicion_fraude',
    },
    {
        'pregunta': '¿Cómo ejerzo mi derecho de defensa ante un llamado o comité?',
        'respuesta': (
            'Todo procedimiento respeta el debido proceso: tienes derecho a conocer los hechos y pruebas, '
            'presentar tus descargos por escrito en tu panel y controvertir las pruebas (Art. 50 y 51).'
        ),
        'clave': 'debido_proceso',
    },
)


def obtener_guia_reglamento_aprendiz(ficha_id: int) -> dict:
    """Construye el contexto completo de la guía del Acuerdo 009 para el aprendiz."""
    norma = obtener_norma(ACUERDO_009)
    secciones = []
    for seccion in SECCIONES_REGLAMENTO_APRENDIZ:
        articulos = []
        for clave in seccion['claves']:
            fundamento = dict(obtener_fundamento(clave))
            fundamento['url_aprendiz'] = (
                f'/aprendiz/{ficha_id}/reglamento/pdf#page={fundamento["pagina"]}'
                if fundamento.get('pagina') else None
            )
            articulos.append(fundamento)
        secciones.append({
            'id': seccion['id'],
            'titulo': seccion['titulo'],
            'icono': seccion['icono'],
            'resumen': seccion['resumen'],
            'articulos': articulos,
        })

    faqs = []
    for faq in PREGUNTAS_FRECUENTES_REGLAMENTO:
        fundamento = obtener_fundamento(faq['clave'])
        faqs.append({
            'pregunta': faq['pregunta'],
            'respuesta': faq['respuesta'],
            'referencia': fundamento['referencia'],
            'pagina': fundamento.get('pagina'),
            'url_aprendiz': (
                f'/aprendiz/{ficha_id}/reglamento/pdf#page={fundamento["pagina"]}'
                if fundamento.get('pagina') else None
            ),
        })

    return {
        'norma': norma,
        'secciones': secciones,
        'faqs': faqs,
    }
