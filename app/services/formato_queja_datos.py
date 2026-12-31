"""Prepara los datos del formato de queja a partir de una o varias remisiones."""

from app.helpers import fecha_hoy_colombia

from app.models.comite import CALIFICACIONES, TIPOS_FALTA
from app.services.causales_comite import (
    CATALOGO_CAUSALES, fecha_texto, fundamentos_unicos, madurez_debido_proceso,
)
from app.services.causales_comite_datos import llamados_por_aprendiz, planes_por_aprendiz
from app.services.normativa_sena import fundamentos_de
from app.services.redaccion_queja import (
    detalle_evidencia, parrafo_causal, parrafo_medidas, soportes_sugeridos,
)


MAXIMO_CRONOLOGIA = 25


def _cronologias(remisiones):
    """{aprendiz_id: [(dd/mm/aaaa, hecho)]} con los últimos hechos registrados en la plataforma."""
    from app.services.causales_comite_datos import hechos_de_ficha
    from app.services.causales_sugerencias import cronologia_caso

    por_ficha = {}
    for remision in remisiones:
        por_ficha.setdefault(remision.ficha_id, (remision.ficha, []))[1].append(remision.aprendiz)
    resultado = {}
    for ficha, aprendices in por_ficha.values():
        hechos, _umbrales = hechos_de_ficha(ficha, aprendices)
        for aprendiz_id, datos in hechos.items():
            resultado[aprendiz_id] = [(fecha_texto(fecha), texto)
                                      for fecha, texto in cronologia_caso(datos, maximo=MAXIMO_CRONOLOGIA)]
    return resultado


def _causal_dict(causal):
    return {
        'clave': causal.clave, 'titulo': causal.titulo, 'tipo_falta': causal.tipo_falta,
        'resumen': causal.redaccion, 'descripcion_instructor': causal.descripcion_instructor,
        'fundamentos': list(causal.fundamentos_json or []), 'evidencia': causal.evidencia_json or {},
    }


def _madurez(causales, llamados, planes):
    pendientes = []
    for causal in causales:
        base = CATALOGO_CAUSALES.get(causal['clave'], {})
        madurez = madurez_debido_proceso(causal['tipo_falta'], base.get('requiere_medidas', False),
                                         llamados, planes)
        if madurez['estado'] == 'incompleto':
            pendientes.append(f"{causal['titulo']}: falta {' y '.join(madurez['faltantes'])}")
    if not pendientes:
        return None
    return ('Observación sobre el debido proceso (Art. 46): ' + '; '.join(pendientes)
            + '. El instructor deja constancia de esta situación para la valoración del comité.')


def datos_formato(remisiones, instructor_nombre, *, lugar=None, fecha=None, relato_comun=None, codigo=None):
    """Diccionario listo para ``comite_queja_docx.generar_docx_queja``."""
    from app.services.debido_proceso import plazos_comite

    remisiones = sorted(remisiones, key=lambda r: (r.aprendiz.apellidos.lower(), r.aprendiz.nombre.lower()))
    por_ficha = {}
    for remision in remisiones:
        por_ficha.setdefault(remision.ficha_id, []).append(remision.aprendiz_id)
    llamados, planes = {}, {}
    cronologias = _cronologias(remisiones)
    for ficha_id, ids in por_ficha.items():
        llamados.update(llamados_por_aprendiz(ficha_id, ids))
        planes.update(planes_por_aprendiz(ficha_id, ids))

    aprendices, todas = [], []
    for remision in remisiones:
        aprendiz = remision.aprendiz
        causales = [_causal_dict(c) for c in remision.causales]
        todas.extend(causales)
        llamados_a = llamados.get(aprendiz.id, [])
        planes_a = planes.get(aprendiz.id, [])
        evidencias = [{'tipo': e.tipo, 'ruta': e.ruta, 'url': e.url, 'descripcion': e.descripcion}
                      for e in remision.evidencias]
        soportes = soportes_sugeridos(causales, evidencias)
        soportes += [linea.strip() for linea in (remision.soportes_texto or '').split('\n') if linea.strip()]
        aprendices.append({
            'nombre': aprendiz.nombre_completo.upper(),
            'documento': aprendiz.documento,
            'tipo_documento': aprendiz.tipo_documento,
            'correo': aprendiz.correo,
            'celular': '',
            'ficha': remision.ficha.codigo,
            'programa': remision.ficha.nombre_programa,
            'tipo_falta': TIPOS_FALTA.get(remision.tipo_falta, remision.tipo_falta),
            'calificacion': CALIFICACIONES.get(remision.calificacion_provisional, remision.calificacion_provisional),
            'relato': remision.relato_hechos,
            'causales': [
                {'titulo': c['titulo'], 'parrafo': parrafo_causal(c, numero), 'detalle': detalle_evidencia(c)}
                for numero, c in enumerate(causales, start=1)
            ],
            'medidas': parrafo_medidas(llamados_a, planes_a),
            'madurez': _madurez(causales, llamados_a, planes_a),
            'soportes': soportes,
            'evidencias': evidencias,
            'cronologia': cronologias.get(aprendiz.id, []),
        })

    fichas = []
    programas = []
    for remision in remisiones:
        if remision.ficha.codigo not in fichas:
            fichas.append(remision.ficha.codigo)
        if remision.ficha.nombre_programa not in programas:
            programas.append(remision.ficha.nombre_programa)
    fecha_informe = min((r.fecha_informe for r in remisiones if r.fecha_informe), default=None)
    primera = remisiones[0] if remisiones else None
    return {
        'lugar': lugar or (primera.lugar if primera else None),
        'fecha': fecha or fecha_informe or fecha_hoy_colombia(),
        'instructor': instructor_nombre,
        'programas': programas,
        'fichas': fichas,
        'masivo': len(remisiones) > 1,
        'relato_comun': relato_comun if relato_comun is not None else (
            primera.lote.relato_comun if primera and primera.lote else None),
        'aprendices': aprendices,
        'fundamentos': fundamentos_de(*fundamentos_unicos(todas)),
        'plazos': plazos_comite(fecha_informe) if fecha_informe else None,
        'codigo': codigo,
    }


def generar_formato(remisiones, instructor_nombre, **opciones):
    """(bytes, sha256) del formato para las remisiones dadas."""
    from app.services.actas_ciclo_adjuntos import resolver_imagen_acta
    from app.services.comite_queja_docx import generar_docx_queja

    datos = datos_formato(remisiones, instructor_nombre, **opciones)
    return generar_docx_queja(datos, resolver_imagen=resolver_imagen_acta)


def nombre_descarga(remisiones, borrador=False):
    prefijo = 'BORRADOR_' if borrador else ''
    if len(remisiones) == 1:
        aprendiz = remisiones[0].aprendiz
        base = f"Queja_comite_{remisiones[0].ficha.codigo}_{aprendiz.documento}"
    else:
        base = f"Queja_comite_ficha_{remisiones[0].ficha.codigo}_{len(remisiones)}_aprendices"
    return f'{prefijo}{base}.docx'
