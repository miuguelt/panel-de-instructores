"""Importación de plantillas de aprendices y reportes oficiales de juicios SENA."""

import tempfile  # noqa: F401 (re-exportado para pruebas con patch.object)

from app.services.importacion_formatos import (  # noqa: F401
    _TablaHTMLParser,
    _decodificar_html,
    _leer_archivo,
    _leer_como_html_tabla,
    _leer_con_openpyxl,
    _leer_con_xlrd,
    leer_metadata_archivo,
)
from app.services.importacion_juicios import (  # noqa: F401
    _actualizar_datos_juicio,
    _clave_juicio,
    _huella_juicio,
)
from app.services.importacion_lectura import (  # noqa: F401
    _ErrorApertura,
    _RegistrosDisco,
    _directorio_temporal,
    _iterar_registros,
    _parse_rows,
)
from app.services.importacion_lotes import (  # noqa: F401
    _importar_lote,
    importar_archivo,
)
from app.services.importacion_metadata import (  # noqa: F401
    _asegurar_configuraciones,
    _buscar_ficha,
    _extraer_metadata,
    _metadata_fila,
    _resolver_ficha,
    aplicar_metadata_excel_a_ficha,
    es_reporte_oficial,
    validar_reporte_ficha,
)
from app.services.importacion_resumen import (  # noqa: F401
    _acumular_rap_evaluado,
    _agrupar_raps_evaluados,
    _aprendices_pendientes_evaluacion,
    _construir_resumen_modal,
    formatear_detalle_archivo,
    resumen_importacion_texto,
)
from app.services.importacion_texto import (  # noqa: F401
    _INGLES_KEYWORDS,
    _JUICIOS_PENDIENTES,
    _TECHNICAL_KEYWORDS,
    _TRANSVERSAL_KEYWORDS,
    ErrorImportacion,
    _clave,
    _codigo_programa,
    _estado_aprendiz,
    _fecha,
    _formatear_fecha_colombia,
    _juicio_evaluado,
    _nombres_programa_compatibles,
    _texto,
    clasificar_competencia,
)

__all__ = [
    'ErrorImportacion',
    'aplicar_metadata_excel_a_ficha',
    'clasificar_competencia',
    'es_reporte_oficial',
    'formatear_detalle_archivo',
    'importar_archivo',
    'leer_metadata_archivo',
    'resumen_importacion_texto',
    'validar_reporte_ficha',
]
