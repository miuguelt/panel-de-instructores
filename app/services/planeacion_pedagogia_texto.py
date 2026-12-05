"""Síntesis pedagógica determinista (es-CO) por competencia y RAP para GFPI-F-134 V05."""

from __future__ import annotations

import re
import unicodedata


_FASES_ORDEN = ('ANÁLISIS', 'PLANEACIÓN', 'EJECUCIÓN', 'EVALUACIÓN')

_VERBOS_ANALISIS = (
    'identificar', 'caracterizar', 'recolectar', 'diagnosticar', 'analizar',
    'reconocer', 'indagar', 'explorar', 'comprender', 'interpretar', 'relevar', 'especificar',
)
_VERBOS_PLANEACION = (
    'disenar', 'modelar', 'planear', 'planificar', 'estructurar', 'formular',
    'proponer', 'seleccionar', 'preparar', 'determinar', 'proyectar', 'presupuestar',
)
_VERBOS_EVALUACION = (
    'verificar', 'validar', 'evaluar', 'probar', 'implantar', 'desplegar', 'mejorar',
    'auditar', 'controlar', 'monitorear', 'sustentar', 'valorar', 'certificar',
)

_ESTRATEGIAS_POR_DOMINIO = (
    (('induccion',), 'Charlas de sensibilización, talleres de inmersión institucional, trabajo colaborativo y proyecto de vida.'),
    (('ingles', 'bilinguismo'), 'Aprendizaje basado en tareas comunicativas, juegos de rol, comprensión auditiva y lectora y portafolio.'),
    (('comunicac',), 'Exposición argumentativa, talleres de lectura crítica, mesas redondas, mapas semánticos y producción textual.'),
    (('matem', 'razonar'), 'Resolución de problemas contextualizados, modelación matemática, talleres aplicados y hojas de cálculo.'),
    (('fisica',), 'Experimentación guiada, demostración de fenómenos físicos, resolución de problemas y laboratorio práctico.'),
    (('salud', 'ambiental', 'sst'), 'Estudio de casos normativos, inspección de condiciones laborales, matrices de riesgo y aprendizaje colaborativo.'),
    (('actividad fisica', 'cultura fisica', 'habitos'), 'Prácticas dirigidas de acondicionamiento físico, pausas activas, ergonomía postural y bitácora saludable.'),
    (('etica', 'derechos'), 'Análisis reflexivo de casos, dilemas éticos, debate argumentado, sociodrama y trabajo colaborativo.'),
    (('emprend',), 'Ideación creativa, análisis sectorial, modelado de negocio (Canvas) y sustentación ante pares.'),
    (('investigac',), 'Aprendizaje basado en indagación, formulación de pregunta problema, revisión documental e informe técnico.'),
)

_MATERIALES_POR_DOMINIO = (
    (('induccion',), 'Guía de inducción institucional, Reglamento del Aprendiz, cartulina, marcadores y material audiovisual.'),
    (('ingles', 'bilinguismo'), 'Guía de aprendizaje, flashcards, audios auténticos, diccionario técnico bilingüe y plataforma LMS.'),
    (('salud', 'ambiental', 'sst'), 'Guía de aprendizaje, matriz de peligros y aspectos ambientales, normatividad SST vigente y marcadores.'),
    (('actividad fisica', 'cultura fisica', 'habitos'), 'Implementos deportivos, colchonetas, cronómetro, ficha antropométrica e hidratación.'),
    (('fisica',), 'Guía de laboratorio, instrumentos de medición básica, calculadora científica, marcadores y tablero.'),
    (('matem', 'razonar'), 'Guía de aprendizaje, calculadora, hojas de cálculo digitales, marcadores y papel milimetrado.'),
)

_PERFILES_POR_CLAVE = (
    (('induccion',), '1 Instructor líder y equipo de Bienestar al Aprendiz'),
    (('etica', 'cultura de paz'), '1 Instructor de Ética y Cultura de Paz'),
    (('comunicac',), '1 Instructor de Comunicación'),
    (('matem', 'razonar'), '1 Instructor de Matemáticas'),
    (('fisica', 'ciencias naturales'), '1 Instructor de Física / Ciencias Naturales'),
    (('salud', 'ambiental', 'sst'), '1 Instructor de SST y Medio Ambiente'),
    (('actividad fisica', 'cultura fisica', 'habitos'), '1 Instructor de Cultura Física'),
    (('derechos',), '1 Instructor de Derechos Fundamentales del Trabajo'),
    (('emprend',), '1 Instructor de Emprendimiento'),
    (('investigac',), '1 Instructor de Investigación Formativa'),
    (('herramientas informatic',), '1 Instructor de TIC'),
)


def _clave(texto: str) -> str:
    norm = unicodedata.normalize('NFKD', str(texto or ''))
    sin_tildes = ''.join(c for c in norm if not unicodedata.combining(c)).lower()
    return re.sub(r'[^a-z0-9]+', ' ', sin_tildes).strip()


def _oracion(texto: str) -> str:
    limpio = re.sub(r'\s+', ' ', str(texto or '')).strip()
    if not limpio:
        return ''
    return limpio[0] + limpio[1:].lower() if (limpio.isupper() and len(limpio) > 4) else limpio[0].upper() + limpio[1:]


def _resumir_lista(items: list[str], limite: int = 3) -> str:
    seleccion = []
    for item in items or []:
        limpio = re.sub(r'^\s*\d+[.)\-:\s]+', '', str(item or '')).strip()
        if not limpio or limpio.endswith(':'):
            continue
        seleccion.append(limpio.rstrip('.'))
        if len(seleccion) >= limite:
            break
    return '; '.join(seleccion)


def inferir_fase_competencia(
    nombre_competencia: str,
    tipo_competencia: str,
    rap_nombre: str = '',
    indice_rap: int = 0,
    total_raps: int = 1,
    tipo_formacion: str = 'Titulada',
    nombre_oficial: str = '',
) -> tuple[str, str]:
    """Determina la fase SENA usando el nombre oficial 4.3 sin contaminar por la norma 4.1."""
    if str(tipo_formacion or '').lower().startswith('complement'):
        return 'No aplica', 'No aplica'

    titulo_base = nombre_oficial or re.split(r'\s+—\s+', str(nombre_competencia or ''))[0]
    clave_tit = _clave(titulo_base)
    clave_comp = _clave(nombre_competencia)
    clave_rap = _clave(re.sub(r'^\s*\d{1,2}[\s.\-–:]+', '', str(rap_nombre or '')))

    if tipo_competencia == 'productiva' or 'etapa practica' in clave_comp:
        return 'EVALUACIÓN', ''
    if 'induccion' in clave_comp:
        return 'ANÁLISIS', ''
    if tipo_competencia in ('ingles', 'bilinguismo'):
        idx_fase = min(3, int(indice_rap * 4 / max(total_raps, 1)))
        return _FASES_ORDEN[idx_fase], ''
    if any(k in clave_comp for k in ('comunicac', 'herramientas informatic', 'matem', 'razonar')) or re.search(r'\btic\b', clave_comp):
        return ('ANÁLISIS' if indice_rap == 0 else 'PLANEACIÓN'), ''
    if any(k in clave_comp for k in ('etica', 'derechos', 'fisica', 'ambiental', 'salud', 'actividad fisica')):
        return ('PLANEACIÓN' if indice_rap == 0 else 'EJECUCIÓN'), ''
    if any(k in clave_comp for k in ('emprend', 'investigac')):
        return ('EJECUCIÓN' if indice_rap < max(total_raps - 1, 1) else 'EVALUACIÓN'), ''

    # Competencias técnicas de cualquier programa: evaluar título oficial (4.3) primero.
    if any(k in clave_tit for k in ('calidad', 'buenas practic', 'implantac', 'desplieg', 'verificac', 'evaluac', 'auditor')):
        return 'EVALUACIÓN', ''
    if any(k in clave_tit for k in ('construcc', 'codific', 'desarroll', 'operac', 'ejecuc', 'elaboracion de producto', 'producc')):
        return 'EJECUCIÓN', ''
    if any(k in clave_tit for k in ('modelad', 'disen', 'propuesta', 'arquitect', 'planeac', 'formulac', 'presupuest')):
        return 'PLANEACIÓN', ''
    if any(k in clave_tit for k in ('especificacion', 'requisit', 'analisis', 'diagnost', 'caracteriz')):
        return 'ANÁLISIS', ''
    primera = clave_rap.split()[0] if clave_rap else ''
    for verbos, fase_v in ((_VERBOS_ANALISIS, 'ANÁLISIS'), (_VERBOS_PLANEACION, 'PLANEACIÓN'), (_VERBOS_EVALUACION, 'EVALUACIÓN')):
        if primera in verbos:
            return fase_v, ''
    return 'EJECUCIÓN', ''


def sintetizar_actividad_aprendizaje(rap_nombre: str, saberes_proceso: list[str], tipo_competencia: str, nombre_proyecto: str = '') -> str:
    """Redacta la actividad de aprendizaje concreta a partir del RAP y sus saberes."""
    if tipo_competencia == 'productiva':
        return 'Desarrollar la etapa productiva aplicando las competencias técnicas y transversales en contexto real.'
    base = _oracion(re.sub(r'^\s*\d{1,2}[\s.\-–:]+', '', str(rap_nombre or '')).strip())
    if not base:
        return 'Desarrollar la actividad formativa asociada al resultado de aprendizaje.'
    procesos = _resumir_lista(saberes_proceso, limite=2)
    proyecto_ctx = ' orientado al proyecto formativo' if (tipo_competencia == 'tecnica' and nombre_proyecto and nombre_proyecto != 'No aplica') else ''
    return f'{base.rstrip(".")}{proyecto_ctx}, mediante acciones prácticas de {procesos.lower()}.' if procesos else f'{base.rstrip(".")}{proyecto_ctx}.'


def sintetizar_evidencia(
    rap_nombre: str, saberes_saber: list[str], saberes_proceso: list[str],
    criterios: list[str], tipo_competencia: str, nombre_proyecto: str = '',
) -> str:
    """Construye la evidencia de conocimiento, desempeño y producto aterrizada al RAP."""
    if tipo_competencia == 'productiva':
        return (
            'Evidencias de Desempeño:\nSeguimiento y verificación en el entorno productivo.\n\n'
            'Evidencias de Producto:\nBitácoras quincenales y certificación de cumplimiento de etapa productiva.'
        )
    tema_saber = _resumir_lista(saberes_saber, limite=2) or _oracion(rap_nombre)
    tema_proc = _resumir_lista(saberes_proceso, limite=2) or _oracion(rap_nombre)
    tema_crit = _resumir_lista(criterios, limite=2) or _oracion(rap_nombre)
    aplica = ' para el proyecto formativo' if (tipo_competencia == 'tecnica' and nombre_proyecto and nombre_proyecto != 'No aplica') else ''
    return (
        f'Evidencias de Conocimiento:\nCuestionario o prueba técnica sobre {tema_saber.lower()}.\n\n'
        f'Evidencias de Desempeño:\nObservación directa y sustentación práctica aplicando {tema_proc.lower()}.\n\n'
        f'Evidencias de Producto:\nInforme o entregable aplicado{aplica} que evidencie {tema_crit.lower()}.'
    )


def sintetizar_estrategias(tipo_competencia: str, nombre_competencia: str = '') -> str:
    """Devuelve las estrategias didácticas activas recomendadas por dominio y tipo."""
    clave = _clave(nombre_competencia)
    for palabras, texto in _ESTRATEGIAS_POR_DOMINIO:
        if any(p in clave for p in palabras):
            return texto
    if tipo_competencia in ('ingles', 'bilinguismo'):
        return _ESTRATEGIAS_POR_DOMINIO[1][1]
    if tipo_competencia == 'productiva':
        return 'Práctica productiva en contexto real empresarial o proyecto productivo con seguimiento y autogestión.'
    if tipo_competencia == 'tecnica':
        return 'Aprendizaje basado en proyectos, estudio de casos, taller práctico guiado, demostración y aprendizaje colaborativo.'
    return 'Aprendizaje basado en problemas, estudio de casos, talleres aplicados y trabajo colaborativo.'


def sintetizar_ambiente(modalidad: str, ambientes_pdf: dict[str, list[str]], tipo_competencia: str, regional_centro: str) -> str:
    """Describe el ambiente de formación según modalidad y dotación del diseño curricular."""
    if str(modalidad or '').lower() == 'virtual':
        return 'Ambiente virtual de aprendizaje (LMS institucional dispuesto por el SENA) y sesiones sincrónicas con conectividad.'
    cabecera = (
        'Ambiente de formación del Centro de Gestión Agroempresarial del Oriente (Subsede Vélez).'
        if 'agroempresarial' in str(regional_centro or '').lower()
        else f'Ambiente de formación ({regional_centro}).'
    )
    if tipo_competencia == 'tecnica' and ambientes_pdf:
        recursos = [r for k in ('maquinaria_equipo', 'software', 'tic') for r in (ambientes_pdf.get(k) or [])[:2]]
        if recursos:
            return cabecera + '\nDotación: ' + '; '.join(recursos[:4]) + '.'
    if tipo_competencia in ('ingles', 'bilinguismo'):
        return cabecera + '\nEquipos de cómputo, audio, pantalla/televisor, tablero y conectividad a internet.'
    return cabecera + '\nEquipos de cómputo, conectividad a internet, pantalla/proyector y mobiliario colaborativo.'


def sintetizar_materiales(modalidad: str, materiales_pdf: list[str], tipo_competencia: str, nombre_competencia: str = '') -> str:
    """Sugiere materiales consumibles o digitales coherentes con dominio y modalidad."""
    if materiales_pdf:
        return '\n'.join(materiales_pdf[:5])
    if str(modalidad or '').lower() == 'virtual':
        return 'Guía de aprendizaje digital, material interactivo en LMS, herramientas ofimáticas y recursos multimedia.'
    clave = _clave(nombre_competencia)
    for palabras, texto in _MATERIALES_POR_DOMINIO:
        if any(p in clave for p in palabras):
            return texto
    if tipo_competencia in ('ingles', 'bilinguismo'):
        return _MATERIALES_POR_DOMINIO[1][1]
    if tipo_competencia == 'tecnica':
        return 'Guía de aprendizaje, marcadores borrables, papel, recursos digitales de práctica y software especializado del área.'
    return 'Guía de aprendizaje, marcadores borrables, papel tamaño carta y material de apoyo didáctico.'


def sintetizar_instructores(
    nombre_competencia: str,
    tipo_competencia: str,
    perfil_instructor: dict,
    instructores_programados: list[str],
) -> str:
    """Construye la casilla de instructores responsables acorde al perfil del programa."""
    if instructores_programados:
        return f'1 Instructor ({", ".join(instructores_programados[:2])})'
    clave = _clave(nombre_competencia)
    if tipo_competencia in ('ingles', 'bilinguismo'):
        return '1 Instructor de Bilingüismo (Inglés)'
    if tipo_competencia == 'tecnica' and 'induccion' not in clave:
        return '1 Instructor técnico del área'
    for palabras, etiqueta in _PERFILES_POR_CLAVE:
        if any(p in clave for p in palabras):
            return etiqueta
    if re.search(r'\btic\b', clave):
        return '1 Instructor de TIC'
    req = (perfil_instructor or {}).get('requisitos_academicos') or ''
    return f'1 Instructor ({req.split(".")[0][:90].strip()})' if req else '1 Instructor transversal'
