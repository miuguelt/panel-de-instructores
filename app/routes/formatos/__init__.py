"""Informes y formatos institucionales por ficha.

El paquete agrupa el área de formatos: el panel general y el de cada ficha en
este módulo, las actas GOR-F-084 en ``actas`` y los formatos documentales
GD-F-003 y GD-F-004 en ``documentales``. Todos registran sus rutas sobre el
mismo blueprint para conservar los endpoints ``formatos.*`` que usan las
plantillas.
"""

from __future__ import annotations

import io

from flask import (
    Blueprint,
    current_app,
    flash,
    redirect,
    render_template,
    send_file,
    url_for,
)
from flask_login import login_required

from app import db
from app.models.acta import (
    ActaFicha,
    ESTADO_ACTA_APROBADA,
    ORDEN_TIPOS_ACTA,
    TIPO_ACTA_AVANCE,
    TIPOS_ACTA,
)
from app.models.aprendiz import Aprendiz
from app.models.corte import Corte
from app.models.ficha import Ficha
from app.models.planeacion_pedagogica import PlaneacionPedagogica
from app.services.expediente_aprendiz import ordenar_aprendices
from app.services.permisos import puede_gestionar_ficha
from app.services.planeacion_publicacion import obtener_planeacion_vigente

formatos_bp = Blueprint('formatos', __name__)

MIMETYPE_XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
MIMETYPE_ZIP = 'application/zip'

CATALOGO_FORMATOS = (
    {
        'id': 'actas_ficha',
        'titulo': 'Actas por ficha (GOR-F-084 V02)',
        'descripcion': (
            'Genera, edita, aprueba y descarga por separado el acta de inicio, '
            'las actas de avance y el acta de cierre de cada ficha.'
        ),
        'estado': 'disponible',
    },
    {
        'id': 'inventario_documental',
        'titulo': 'Inventario documental (GD-F-004 V06)',
        'descripcion': (
            'Diligencia el Formato Único de Inventario Documental por ficha: la serie '
            'Historias académicas-ejecución con una fila por cada aprendiz matriculado.'
        ),
        'estado': 'disponible',
    },
    {
        'id': 'hoja_control',
        'titulo': 'Hoja de control por aprendiz (GD-F-003 V04)',
        'descripcion': (
            'Diligencia la hoja de control de cada expediente con la identificación del '
            'aprendiz; se descarga por persona o en un paquete ZIP con toda la ficha.'
        ),
        'estado': 'disponible',
    },
    {
        'id': 'planeacion_pedagogica',
        'titulo': 'Planeación pedagógica (GFPI-F-134 V05)',
        'descripcion': (
            'Genera, edita y publica el formato oficial GFPI-F-134 Versión 05 a partir '
            'del diseño curricular y el reporte de juicios evaluativos.'
        ),
        'estado': 'disponible',
    },
)


def _cargar_ficha_autorizada(ficha_id: int) -> Ficha | None:
    ficha = db.session.get(Ficha, ficha_id)
    if not puede_gestionar_ficha(ficha):
        return None
    return ficha


def _cargar_acta_autorizada(ficha_id: int, acta_id: int) -> tuple[Ficha, ActaFicha] | tuple[None, None]:
    ficha = _cargar_ficha_autorizada(ficha_id)
    if not ficha:
        return None, None
    acta = ActaFicha.query.filter_by(id=acta_id, ficha_id=ficha.id).first()
    if not acta:
        return ficha, None
    return ficha, acta


def _rutas_imagenes_de_acta(acta: ActaFicha) -> set[str]:
    rutas = set()
    for item in acta.compromisos:
        if item.get('firma_imagen_ruta'):
            rutas.add(item['firma_imagen_ruta'])
    for item in acta.asistentes:
        if item.get('firma_imagen_ruta'):
            rutas.add(item['firma_imagen_ruta'])
    for item in acta.anexos_imagenes:
        if item.get('ruta'):
            rutas.add(item['ruta'])
    return rutas


def _plantilla_no_encontrada(ficha: Ficha):
    """Responde la descarga cuando falta la plantilla del formato en disco."""
    current_app.logger.exception(
        'No se encontró la plantilla del formato documental para la ficha %s.', ficha.id
    )
    flash('No se encontró la plantilla del formato. Contacta al administrador.', 'error')
    return redirect(url_for('formatos.ficha_formatos', ficha_id=ficha.id))


def _respuesta_archivo(contenido: bytes, nombre: str, mimetype: str):
    """Envía como descarga un archivo generado en memoria."""
    return send_file(
        io.BytesIO(contenido),
        as_attachment=True,
        download_name=nombre,
        mimetype=mimetype,
    )


@formatos_bp.route('/formatos')
@login_required
def index():
    """Área general de Informes y formatos con selector de ficha."""
    from app.routes.instructor import obtener_fichas

    fichas = obtener_fichas()
    ficha_ids = [f.id for f in fichas]
    resumen_actas = {}
    if ficha_ids:
        actas = (
            ActaFicha.query
            .filter(ActaFicha.ficha_id.in_(ficha_ids), ActaFicha.es_vigente.is_(True))
            .order_by(ActaFicha.actualizada_en.desc())
            .all()
        )
        for acta in actas:
            info = resumen_actas.setdefault(
                acta.ficha_id,
                {'inicio': None, 'avance': [], 'cierre': None, 'aprobadas': 0},
            )
            if acta.estado == ESTADO_ACTA_APROBADA:
                info['aprobadas'] += 1
            if acta.tipo == TIPO_ACTA_AVANCE:
                info['avance'].append(acta)
            else:
                info[acta.tipo] = acta

    resumen_aprendices = {}
    resumen_planeaciones = {}
    if ficha_ids:
        conteos = (
            db.session.query(Aprendiz.ficha_id, db.func.count(Aprendiz.id))
            .filter(Aprendiz.ficha_id.in_(ficha_ids))
            .group_by(Aprendiz.ficha_id)
            .all()
        )
        resumen_aprendices = dict(conteos)
        planes = (
            PlaneacionPedagogica.query
            .filter(
                PlaneacionPedagogica.ficha_id.in_(ficha_ids),
                PlaneacionPedagogica.es_vigente.is_(True),
            )
            .all()
        )
        for plan in planes:
            resumen_planeaciones[plan.ficha_id] = plan

    return render_template(
        'formatos/index.html',
        fichas=fichas,
        resumen_actas=resumen_actas,
        resumen_aprendices=resumen_aprendices,
        resumen_planeaciones=resumen_planeaciones,
        catalogo_formatos=CATALOGO_FORMATOS,
    )


@formatos_bp.route('/fichas/<int:ficha_id>/formatos')
@login_required
def ficha_formatos(ficha_id: int):
    """Panel de informes y formatos de una ficha (Inicio, Avance y Cierre)."""
    ficha = _cargar_ficha_autorizada(ficha_id)
    if not ficha:
        flash('Ficha no encontrada.', 'error')
        return redirect(url_for('formatos.index'))

    todas = (
        ActaFicha.query
        .filter_by(ficha_id=ficha.id)
        .order_by(ActaFicha.fecha_reunion.desc(), ActaFicha.version.desc(), ActaFicha.id.desc())
        .all()
    )
    por_tipo = {tipo: [] for tipo in ORDEN_TIPOS_ACTA}
    for acta in todas:
        if acta.tipo in por_tipo:
            por_tipo[acta.tipo].append(acta)

    cortes = Corte.query.filter_by(ficha_id=ficha.id).order_by(Corte.fecha_inicio.asc()).all()
    aprendices = ordenar_aprendices(Aprendiz.query.filter_by(ficha_id=ficha.id).all())
    planeacion_v05 = obtener_planeacion_vigente(ficha.id)
    return render_template(
        'formatos/ficha.html',
        ficha=ficha,
        por_tipo=por_tipo,
        tipos_acta=TIPOS_ACTA,
        orden_tipos=ORDEN_TIPOS_ACTA,
        cortes=cortes,
        aprendices=aprendices,
        total_aprendices=len(aprendices),
        planeacion_v05=planeacion_v05,
        catalogo_formatos=CATALOGO_FORMATOS,
    )


from . import actas, documentales, planeacion_pedagogica  # noqa: E402,F401  (registran sus rutas en el blueprint)
