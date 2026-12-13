"""[OBS] Instrumentos de observabilidad usados por los servicios.

Solo se usa la API de OpenTelemetry (independiente del proveedor). Si no hay
SDK configurado (por ejemplo, en las pruebas) estas llamadas no hacen nada.
El SDK y el envío a Grafana se configuran en infraestructura/observabilidad.py.
"""
from opentelemetry import metrics, trace

tracer = trace.get_tracer("biblioteca.aplicacion")
_medidor = metrics.get_meter("biblioteca.aplicacion")

# [OBS-MÉTRICAS] Indicadores de negocio (además de las métricas HTTP automáticas).
transacciones = _medidor.create_counter(
    "biblioteca.transacciones",
    description="Transacciones de negocio terminadas, por operación y resultado (commit/rollback)",
)
prestamos_creados = _medidor.create_counter(
    "biblioteca.prestamos.creados", description="Préstamos creados (libros entregados)"
)
multas_generadas = _medidor.create_counter(
    "biblioteca.multas.generadas", unit="USD", description="Monto total de multas generadas"
)
intentos_login = _medidor.create_counter(
    "biblioteca.auth.intentos", description="Intentos de inicio de sesión por resultado"
)
duracion_transaccion = _medidor.create_histogram(
    "biblioteca.transaccion.duracion", unit="ms",
    description="Duración de las transacciones de negocio",
)
