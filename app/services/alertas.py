"""Fachada del servicio de alertas, planes de mejoramiento y líneas de tiempo.

Reexporta los símbolos públicos y privados desde los submódulos cohesivos bajo
``app/services/alertas_*.py`` para mantener compatibilidad total de imports y
parches en pruebas.
"""

from app.services.alertas_contexto import (  # noqa: F401
    _SIN_CARGAR,
    ContextoFicha,
    _contexto,
    _instructores_ficha,
    fecha_colombia,
    obtener_config_asistencia,
    obtener_config_comite,
    plazo_justificacion_efectivo,
)
from app.services.alertas_evaluacion import (  # noqa: F401
    VENTANA_REVISION_FICHAS_TERMINADAS,
    actualizar_alertas_ficha,
    auto_escalar_casos_pendientes,
    ejecutar_revision_automatica,
)
from app.services.alertas_notificaciones import (  # noqa: F401
    _crear_alerta,
    _enviar_correo_opcional,
    _notificar_instructores,
    _url_panel_aprendiz,
    registrar_notificacion,
)
from app.services.alertas_planes import (  # noqa: F401
    crear_plan_mejoramiento,
    cumplir_plan_mejoramiento,
    vencer_planes_pendientes,
)
from app.services.alertas_recordatorios import (  # noqa: F401
    asegurar_resumen_semanal,
    crear_recordatorios_aprendiz,
    notificar_calificacion,
    notificar_juicios_importados,
)
from app.services.alertas_reglas import (  # noqa: F401
    _con_fundamento,
    _consecutivas_injustificadas,
    _evaluar_aprendiz,
    _fase_ficha,
    _incumplimientos_academicos,
    _obtener_cronograma,
    _porcentaje_asistencia,
    _registros_consolidados,
)
from app.services.alertas_timeline import (  # noqa: F401
    obtener_casos,
    obtener_indicadores_caso,
    obtener_linea_tiempo,
    obtener_lineas_tiempo,
)
