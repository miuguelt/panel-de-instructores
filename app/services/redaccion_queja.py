"""Redacción profesional del formato de queja o informe para el comité.

Funciones puras: reciben causales (de ``causales_comite``) y datos ya
consultados, y devuelven párrafos en español de Colombia listos para el
formato. La redacción es objetiva: describe hechos verificables, cita la norma
presuntamente infringida y evita calificar a la persona (Art. 50: presunción
de inocencia y contradicción).
"""

from app.services.causales_comite import fecha_texto, lista_fechas
from app.services.normativa_sena import obtener_fundamento

MESES = ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto',
         'septiembre', 'octubre', 'noviembre', 'diciembre')

INTRO_CAUSAL = {
    'desercion_consecutivas': (
        'El aprendiz registra inasistencias continuas a las sesiones programadas sin que haya '
        'presentado justificación dentro de los cinco días hábiles que concede el reglamento.'
    ),
    'desercion_acumuladas': (
        'El aprendiz acumula inasistencias no continuas sin justificación válida presentada en '
        'el plazo reglamentario.'
    ),
    'incumplimiento_evidencias': (
        'El aprendiz no ha entregado, entregó fuera de plazo o le fueron rechazadas evidencias '
        'de aprendizaje previstas en la planeación pedagógica y el cronograma de la ficha.'
    ),
    'plan_incumplido': (
        'Agotados los llamados de atención, se concertó un plan de mejoramiento cuyo término '
        'venció sin que el aprendiz cumpliera las actividades y evidencias pactadas.'
    ),
    'raps_no_aprobados': (
        'Al terminar la etapa lectiva, el aprendiz conserva resultados de aprendizaje sin juicio '
        'evaluativo aprobado.'
    ),
    'conducta_reiterada': (
        'Se han registrado en el observador del aprendiz conductas reiteradas contrarias a los '
        'deberes del reglamento.'
    ),
    'impuntualidad_reiterada': (
        'El aprendiz llega tarde de forma reiterada a las actividades de formación, en contravía '
        'del deber de asistir con puntualidad.'
    ),
    'productiva_no_culminada': (
        'La ficha terminó por fechas y el aprendiz no ha culminado ni formalizado su etapa '
        'productiva dentro del plazo límite.'
    ),
    'productiva_sin_seguimiento': (
        'Durante la etapa productiva no ha sido posible establecer comunicación con el aprendiz '
        'ni registrar los momentos de seguimiento exigidos para su valoración.'
    ),
    'incumplimiento_aseo': (
        'El aprendiz no ha cumplido los turnos de aseo y cuidado del ambiente de formación que le '
        'fueron asignados, en contravía del deber de hacer uso apropiado de los ambientes y '
        'colaborar con su conservación.'
    ),
    'retiro_no_formalizado': (
        'El aprendiz solicitó su retiro voluntario o manifestó que no continuaría, dejó de asistir '
        'y no completó el procedimiento de la novedad establecido en el reglamento.'
    ),
    'reintegro_no_gestionado': (
        'Terminado el aplazamiento autorizado, el aprendiz no gestionó su reintegro en el plazo '
        'reglamentario.'
    ),
}


def fecha_larga(fecha):
    """'9 de noviembre de 2026'."""
    return f'{fecha.day} de {MESES[fecha.month - 1]} de {fecha.year}'


def encabezado_informe(lugar, fecha, instructor, programas, fichas, plural):
    """Párrafo inicial del formato institucional, en primera persona del instructor."""
    personas = 'de las personas que listo a continuación' if plural else 'de la persona que relaciono a continuación'
    grupo = 'a los grupos con fichas' if len(fichas) > 1 else 'al grupo con ficha'
    return (
        f'En {lugar or "el centro de formación"}, a los {fecha.day} días del mes de '
        f'{MESES[fecha.month - 1]} de {fecha.year}, yo, {instructor}, en calidad de instructor(a) '
        f'del programa de formación {" y ".join(programas)}, que corresponde {grupo} '
        f'{" y ".join(fichas)}, me permito presentar queja o informe de presunto incumplimiento '
        f'del Reglamento del Aprendiz SENA {personas}:'
    )


def referencias(claves):
    """Referencias normativas legibles para una lista de claves de fundamento."""
    return [obtener_fundamento(clave)['referencia'] for clave in claves]


def parrafo_causal(causal, numero=None):
    """Párrafo de una causal: hechos, evidencia cuantificada y norma presuntamente infringida."""
    prefijo = f'{numero}. ' if numero else ''
    partes = [f"{prefijo}{causal['titulo']}."]
    intro = INTRO_CAUSAL.get(causal['clave'])
    if intro:
        partes.append(intro)
    if causal.get('resumen'):
        partes.append(f"Hechos: {causal['resumen']}")
    descripcion = (causal.get('descripcion_instructor') or '').strip()
    if descripcion and descripcion != causal.get('resumen'):
        partes.append(f'Precisión del instructor: {descripcion}')
    normas = referencias(causal.get('fundamentos') or [])
    if normas:
        partes.append('Normas presuntamente infringidas: ' + '; '.join(normas) + '.')
    return ' '.join(partes)


def detalle_evidencia(causal):
    """Líneas de detalle (fechas, actividades, anotaciones) para anexar bajo la causal."""
    evidencia = causal.get('evidencia') or {}
    lineas = []
    if evidencia.get('fechas'):
        lineas.append('Fechas registradas: ' + lista_fechas(evidencia['fechas'], maximo=40) + '.')
    for linea in evidencia.get('detalle') or []:
        lineas.append(linea)
    if evidencia.get('momentos_faltantes'):
        lineas.append('Momentos de seguimiento sin registrar: '
                      + ', '.join(evidencia['momentos_faltantes']) + '.')
    return lineas


def parrafo_medidas(llamados, planes):
    """Trazabilidad de las medidas formativas previas (Art. 46)."""
    if not llamados and not planes:
        return ('No se registran en la plataforma llamados de atención escritos ni planes de '
                'mejoramiento previos para este aprendiz.')
    lineas = []
    for llamado in llamados:
        tipo = 'académico' if llamado.get('tipo') == 'academico' else 'disciplinario'
        texto = (f"Llamado de atención {tipo} n.º {llamado.get('numero')} del "
                 f"{fecha_texto(llamado.get('fecha'))}: {llamado.get('descripcion') or ''}".strip())
        if llamado.get('descargos'):
            texto += f" Descargos del aprendiz: {llamado['descargos']}"
        lineas.append(texto)
    for plan in planes:
        lineas.append(
            f"Plan de mejoramiento del {fecha_texto(plan.get('fecha_creacion'))} con límite "
            f"{fecha_texto(plan.get('fecha_limite')) or 'sin fecha'}, estado "
            f"«{plan.get('estado')}»: {plan.get('actividades') or ''}".strip()
        )
    return '\n'.join(lineas)


def relato_sugerido(nombre, causales, programa, ficha, etapa):
    """Circunstancias de tiempo, modo y lugar para un aprendiz (remisión individual)."""
    etapa_texto = {'productiva': 'etapa productiva', 'finalizada': 'cierre de la ficha'}.get(etapa, 'etapa lectiva')
    if not causales:
        return (
            f'Durante el desarrollo de la {etapa_texto} del programa {programa} (ficha {ficha}), '
            f'el aprendiz {nombre} presentó las situaciones que se describen a continuación.'
        )
    titulos = '; '.join(c['titulo'].lower() for c in causales)
    return (
        f'Durante el desarrollo de la {etapa_texto} del programa {programa} (ficha {ficha}), '
        f'se evidenciaron en el proceso de formación del aprendiz {nombre} situaciones que podrían '
        f'constituir incumplimiento del Reglamento del Aprendiz SENA, a saber: {titulos}. '
        'Las situaciones se identificaron a partir de los registros de asistencia, evidencias, '
        'seguimiento y observador consignados en la plataforma de seguimiento de la ficha, y se '
        'detallan con sus fechas y soportes en el presente informe.'
    )


def relato_comun_sugerido(programa, fichas, total, causales_por_aprendiz):
    """Introducción del informe masivo: hechos comunes a los aprendices relacionados."""
    conteo = {}
    for causales in causales_por_aprendiz:
        for causal in causales:
            conteo[causal['titulo']] = conteo.get(causal['titulo'], 0) + 1
    situaciones = '; '.join(
        f'{titulo.lower()} ({cantidad} {"aprendices" if cantidad > 1 else "aprendiz"})'
        for titulo, cantidad in sorted(conteo.items(), key=lambda par: (-par[1], par[0]))
    )
    return (
        f'Durante el desarrollo del programa {programa} ({", ".join(fichas)}) se identificaron '
        f'{total} aprendices con situaciones que podrían constituir incumplimiento del Reglamento '
        f'del Aprendiz SENA: {situaciones or "situaciones descritas por el instructor"}. '
        'A continuación se presentan, por aprendiz y en orden alfabético, las causales, los hechos '
        'verificables, las medidas formativas previas y los soportes disponibles.'
    )


def soportes_sugeridos(causales, evidencias):
    """Lista de documentación y soportes (sección III del formato institucional)."""
    claves = {c['clave'] for c in causales}
    soportes = []
    if claves & {'desercion_consecutivas', 'desercion_acumuladas', 'impuntualidad_reiterada', 'retiro_no_formalizado'}:
        soportes.append('Registro de asistencia de la ficha con las fechas de inasistencia o retardo.')
    if claves & {'incumplimiento_evidencias', 'raps_no_aprobados', 'incumplimiento_compromisos'}:
        soportes.append('Reporte de actividades, evidencias y juicios evaluativos del aprendiz.')
    if 'plan_incumplido' in claves:
        soportes.append('Plan de mejoramiento concertado y constancia de su incumplimiento.')
    if 'incumplimiento_aseo' in claves:
        soportes.append('Programación y registro de cumplimiento de los turnos de aseo.')
    if 'conducta_reiterada' in claves:
        soportes.append('Anotaciones del observador del aprendiz.')
    if claves & {'productiva_no_culminada', 'productiva_sin_seguimiento', 'reintegro_no_gestionado'}:
        soportes.append('Registro de seguimiento de la etapa productiva y de novedades del aprendiz.')
    soportes.append('Llamados de atención escritos y descargos del aprendiz, cuando existan.')
    for evidencia in evidencias:
        descripcion = (evidencia.get('descripcion') or '').strip()
        if evidencia.get('tipo') == 'enlace' and evidencia.get('url'):
            soportes.append(f"{descripcion} ({evidencia['url']})")
        elif descripcion:
            soportes.append(f'Anexo: {descripcion}')
    return soportes


SOLICITUD_COMITE = (
    'Por lo anterior, remito la presente situación al Comité de Evaluación y Seguimiento para '
    'que sea analizada conforme al procedimiento del Artículo 51 del Acuerdo 009 de 2024, con '
    'garantía del debido proceso: citación del aprendiz dentro de los tres (3) días hábiles '
    'siguientes al recibo de este informe, presentación de descargos y pruebas, y sesión del '
    'comité dentro de los diez (10) días hábiles siguientes, para que se recomiende a la '
    'Subdirección del Centro lo pertinente.'
)

GENERALIDADES = (
    'El presente formato tiene como objetivo recibir las quejas o informes que corresponden a '
    'incumplimientos en la ejecución de la formación profesional por parte de los aprendices '
    'SENA, o peticiones que apliquen al proceso académico de los aprendices, conforme con el '
    'Artículo 51 (Procedimiento para la aplicación de sanciones) del Acuerdo 009 de 2024 — '
    'Reglamento del Aprendiz SENA.'
)
