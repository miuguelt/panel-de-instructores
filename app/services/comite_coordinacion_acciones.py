"""Acciones de coordinación sobre varias remisiones: citación conjunta, avisos y exportación."""

from app.helpers import fecha_hoy_colombia
import io

from openpyxl import Workbook

from app.models.comite import ESTADO_CUMPLIMIENTO, ESTADO_RADICADA
from app.services.debido_proceso import ReglaDebidoProceso
from app.services.remisiones_comite import _notificar_instructor, _notificar_lider_equipo, registrar_citacion
from app.services.reporte_coordinacion import _hoja
from app.services.seguimiento_casos import DECISIONES_COMITE

COLUMNAS_EXCEL = (
    'Urgencia', 'Aprendiz', 'Documento', 'Ficha', 'Programa', 'Causales', 'Tipo de falta',
    'Calificación', 'Estado', 'Radicó', 'Fecha del informe', 'Sesión del comité', 'Decisión',
    'Condiciones', 'Cumplimiento hasta',
)


def cumplimientos_vencidos(remisiones, hoy=None):
    """Remisiones en cumplimiento cuyo plazo ya pasó."""
    hoy = hoy or fecha_hoy_colombia()
    return [r for r in remisiones if r.estado == ESTADO_CUMPLIMIENTO
            and r.fecha_limite_cumplimiento and r.fecha_limite_cumplimiento < hoy]


def avisar_cumplimientos_vencidos(remisiones, hoy=None):
    """Notifica una sola vez al instructor y líder del equipo cada plazo vencido."""
    vencidas = cumplimientos_vencidos(remisiones, hoy)
    for remision in vencidas:
        mensaje = (
            f'Venció el plazo de cumplimiento de {remision.aprendiz.nombre_completo} '
            f'({remision.fecha_limite_cumplimiento:%d/%m/%Y}): verifique y saque al aprendiz del comité.'
        )
        clave = f'remision-cumplimiento-vencido:{remision.id}:{remision.fecha_limite_cumplimiento}'
        _notificar_instructor(remision, mensaje, clave)
        _notificar_lider_equipo(
            remision, mensaje, clave,
            excluir_ids={remision.creada_por} if remision.creada_por else (),
        )
    return len(vencidas)


def citar_en_bloque(remisiones, fecha_citacion, lugar_hora, actor_id):
    """Cita varias remisiones a la misma sesión; si una no puede citarse, no se cita ninguna."""
    if not remisiones:
        raise ReglaDebidoProceso('Seleccione al menos una remisión para citar.')
    no_citables = [r for r in remisiones if r.estado != ESTADO_RADICADA]
    if no_citables:
        nombres = ', '.join(r.aprendiz.nombre_completo for r in no_citables)
        raise ReglaDebidoProceso(f'Solo se citan remisiones radicadas y sin citar. Revise: {nombres}.')
    for remision in remisiones:
        registrar_citacion(remision, fecha_citacion, lugar_hora, actor_id)
    return remisiones


def _fecha(valor):
    return valor.strftime('%d/%m/%Y') if valor else ''


def fila_excel(fila):
    remision = fila['remision']
    return [
        fila['semaforo']['texto'] or '',
        remision.aprendiz.nombre_completo,
        remision.aprendiz.documento,
        remision.ficha.codigo,
        remision.ficha.nombre_programa,
        '; '.join(c.titulo for c in remision.causales),
        remision.etiqueta_tipo_falta,
        remision.etiqueta_calificacion,
        remision.etiqueta_estado,
        remision.autor.nombre if remision.autor else '',
        _fecha(remision.fecha_informe),
        _fecha(remision.fecha_citacion),
        DECISIONES_COMITE.get(remision.decision, remision.decision or ''),
        remision.condiciones_salida or '',
        _fecha(remision.fecha_limite_cumplimiento),
    ]


def exportar_bandeja(filas):
    """Bytes de un .xlsx con las filas de la bandeja tal como están filtradas."""
    libro = Workbook()
    _hoja(libro, 'Remisiones a comité', list(COLUMNAS_EXCEL), [fila_excel(f) for f in filas], primera=True)
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()
