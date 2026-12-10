"""Registro de filtros de plantilla Jinja para la aplicación Flask."""

from __future__ import annotations

from datetime import timezone
from zoneinfo import ZoneInfo


def registrar_filtros_jinja(app):
    @app.template_filter('contador_compacto')
    def _contador_compacto(valor, tope=99):
        try:
            cantidad = max(int(valor), 0)
        except (TypeError, ValueError):
            cantidad = 0
        return f'{tope}+' if cantidad > tope else str(cantidad)

    @app.template_filter('juicio_aprobado')
    def filtro_juicio_aprobado(texto):
        from app.services.emparejamiento_juicios import es_aprobado
        return bool(texto) and es_aprobado(texto)

    @app.template_filter('detalle_archivo_legible')
    def filtro_detalle_archivo_legible(detalle):
        from app.services.importacion_ficha import formatear_detalle_archivo
        return formatear_detalle_archivo(detalle)

    @app.template_filter('tipo_competencia')
    def filtro_tipo_competencia(nombre):
        from app.services.importacion_ficha import clasificar_competencia
        return clasificar_competencia(nombre)

    @app.template_filter('etiqueta_estado')
    def filtro_etiqueta_estado(estado):
        from app.models.aprendiz import etiqueta_estado
        return etiqueta_estado(estado)

    @app.template_filter('tono_estado')
    def filtro_tono_estado(estado):
        from app.models.aprendiz import tono_estado
        return tono_estado(estado)

    @app.template_filter('format_size')
    def format_size_filter(bytes_val):
        if not bytes_val or bytes_val < 0:
            return '0 B'
        units = ['B', 'KB', 'MB', 'GB', 'TB']
        i = 0
        val = float(bytes_val)
        while val >= 1024 and i < len(units) - 1:
            val /= 1024
            i += 1
        return f'{val:.1f} {units[i]}'

    @app.template_filter('fecha_hora_colombia')
    def fecha_hora_colombia_filter(dt):
        if dt is None:
            return ''
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(ZoneInfo('America/Bogota')).strftime('%d/%m/%Y %I:%M %p')
