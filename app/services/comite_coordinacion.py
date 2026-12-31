"""Bandeja de coordinación: remisiones a comité de todo el centro y estado del aprendiz por ficha."""

from app.helpers import fecha_hoy_colombia

from sqlalchemy import func

from app import db
from app.models.alertas import Alerta, LlamadoAtencion, PlanMejoramiento
from app.models.aprendiz import Aprendiz, etiqueta_estado
from app.models.comite import (
    ESTADO_ANULADA, ESTADO_BORRADOR, ESTADO_CERRADA, ESTADO_CITADA, ESTADO_CUMPLIMIENTO,
    ESTADO_RADICADA, ESTADOS_ACTIVOS, RemisionCausal, RemisionComite,
)
from app.models.ficha import Ficha
from app.services.debido_proceso import plazos_comite

FILTROS_ESTADO = {
    'activas': ESTADOS_ACTIVOS,
    'por_citar': (ESTADO_RADICADA,),
    'citadas': (ESTADO_CITADA,),
    'cumplimiento': (ESTADO_CUMPLIMIENTO,),
    'cerradas': (ESTADO_CERRADA, ESTADO_ANULADA),
}


def semaforo_plazo(remision, hoy=None):
    """Urgencia según el Art. 51: citación en 3 días hábiles y sesión en 10."""
    hoy = hoy or fecha_hoy_colombia()
    if remision.estado == ESTADO_CUMPLIMIENTO and remision.fecha_limite_cumplimiento:
        if hoy > remision.fecha_limite_cumplimiento:
            return {'nivel': 'danger', 'texto': 'Venció el plazo de cumplimiento: verifique y saque del comité'}
        return {'nivel': 'info', 'texto': f'Cumplimiento hasta {remision.fecha_limite_cumplimiento:%d/%m/%Y}'}
    if not remision.fecha_informe or remision.estado not in (ESTADO_RADICADA, ESTADO_CITADA):
        return {'nivel': 'neutral', 'texto': ''}
    plazos = plazos_comite(remision.fecha_informe)
    if remision.estado == ESTADO_RADICADA:
        if hoy > plazos['citacion_limite']:
            return {'nivel': 'danger', 'texto': f"Citación vencida desde el {plazos['citacion_limite']:%d/%m/%Y}"}
        return {'nivel': 'warning', 'texto': f"Citar a más tardar el {plazos['citacion_limite']:%d/%m/%Y}"}
    if hoy > plazos['sesion_limite'] and (not remision.fecha_citacion or remision.fecha_citacion < hoy):
        return {'nivel': 'danger', 'texto': 'Sesión pendiente de decisión fuera del plazo de 10 días hábiles'}
    return {'nivel': 'info', 'texto': f'Sesión el {remision.fecha_citacion:%d/%m/%Y}' if remision.fecha_citacion else ''}


def bandeja(filtros, hoy=None):
    """Remisiones visibles para coordinación con filtros de estado, ficha, instructor, causal y texto."""
    hoy = hoy or fecha_hoy_colombia()
    consulta = (RemisionComite.query.join(Aprendiz, RemisionComite.aprendiz_id == Aprendiz.id)
                .join(Ficha, RemisionComite.ficha_id == Ficha.id)
                .filter(RemisionComite.estado != ESTADO_BORRADOR))
    estado = filtros.get('estado') or 'activas'
    if estado in FILTROS_ESTADO:
        consulta = consulta.filter(RemisionComite.estado.in_(FILTROS_ESTADO[estado]))
    if filtros.get('ficha'):
        consulta = consulta.filter(Ficha.codigo.ilike(f"%{filtros['ficha']}%"))
    if filtros.get('programa'):
        consulta = consulta.filter(Ficha.nombre_programa.ilike(f"%{filtros['programa']}%"))
    if filtros.get('instructor'):
        consulta = consulta.filter(RemisionComite.creada_por == int(filtros['instructor']))
    if filtros.get('causal'):
        consulta = consulta.filter(RemisionComite.causales.any(RemisionCausal.clave == filtros['causal']))
    if filtros.get('q'):
        texto = f"%{filtros['q']}%"
        consulta = consulta.filter(db.or_(Aprendiz.nombre.ilike(texto), Aprendiz.apellidos.ilike(texto),
                                          Aprendiz.documento.ilike(texto)))
    remisiones = consulta.order_by(RemisionComite.fecha_informe.asc(), RemisionComite.id.asc()).all()
    filas = [{'remision': r, 'semaforo': semaforo_plazo(r, hoy)} for r in remisiones]
    orden = {'danger': 0, 'warning': 1, 'info': 2, 'neutral': 3}
    filas.sort(key=lambda f: orden.get(f['semaforo']['nivel'], 3))
    if filtros.get('vencidas'):
        filas = [f for f in filas if f['semaforo']['nivel'] == 'danger']
    return filas


def indicadores(hoy=None):
    hoy = hoy or fecha_hoy_colombia()
    conteos = dict(db.session.query(RemisionComite.estado, func.count(RemisionComite.id))
                   .group_by(RemisionComite.estado).all())
    activas = RemisionComite.query.filter(RemisionComite.estado.in_(ESTADOS_ACTIVOS)).all()
    vencidas = sum(1 for r in activas if semaforo_plazo(r, hoy)['nivel'] == 'danger')
    inicio_mes = hoy.replace(day=1)
    cerradas_mes = RemisionComite.query.filter(
        RemisionComite.estado == ESTADO_CERRADA, RemisionComite.fecha_cierre >= inicio_mes).count()
    return {
        'por_citar': conteos.get(ESTADO_RADICADA, 0),
        'citadas': conteos.get(ESTADO_CITADA, 0),
        'cumplimiento': conteos.get(ESTADO_CUMPLIMIENTO, 0),
        'vencidas': vencidas,
        'cerradas_mes': cerradas_mes,
        'activas': len(activas),
    }


def contar_pendientes_comite(hoy=None):
    """Total único de remisiones radicadas por citar o activas con plazo vencido."""
    hoy = hoy or fecha_hoy_colombia()
    activas = RemisionComite.query.filter(RemisionComite.estado.in_(ESTADOS_ACTIVOS)).all()
    pendientes = {
        r.id for r in activas
        if r.estado == ESTADO_RADICADA or semaforo_plazo(r, hoy)['nivel'] == 'danger'
    }
    return len(pendientes)


def estado_por_ficha(aprendiz):
    """Situación del aprendiz en cada ficha donde está matriculado (mismo documento)."""
    from app.services.alertas_timeline import obtener_indicadores_caso

    registros = Aprendiz.query.filter(Aprendiz.documento == aprendiz.documento).all()
    resultado = []
    for registro in registros:
        ficha = db.session.get(Ficha, registro.ficha_id)
        indicadores_ficha = obtener_indicadores_caso(registro.id, registro.ficha_id)
        llamados = LlamadoAtencion.query.filter(
            LlamadoAtencion.aprendiz_id == registro.id, LlamadoAtencion.anulado_en.is_(None)).count()
        planes = [p for p in PlanMejoramiento.query.filter_by(aprendiz_id=registro.id).all() if p.vigente]
        alertas = Alerta.query.filter(Alerta.aprendiz_id == registro.id,
                                      Alerta.estado.in_(('activa', 'escalada_comite'))).count()
        remisiones = RemisionComite.query.filter(RemisionComite.aprendiz_id == registro.id,
                                                 RemisionComite.estado != ESTADO_BORRADOR).count()
        resultado.append({
            'aprendiz': registro,
            'ficha': ficha,
            'estado': etiqueta_estado(registro.estado),
            'asistencia': indicadores_ficha['asistencia'],
            'faltas': indicadores_ficha['faltas'],
            'consecutivas': indicadores_ficha['consecutivas'],
            'tareas_incumplidas': indicadores_ficha['tareas_incumplidas'],
            'llamados': llamados,
            'planes_vigentes': sum(1 for p in planes if p.estado in ('pendiente', 'requiere_ajustes')),
            'planes_vencidos': sum(1 for p in planes if p.estado == 'vencido'),
            'alertas_abiertas': alertas,
            'remisiones': remisiones,
            'es_actual': registro.id == aprendiz.id,
        })
    resultado.sort(key=lambda fila: (not fila['es_actual'], fila['ficha'].codigo if fila['ficha'] else ''))
    return resultado
