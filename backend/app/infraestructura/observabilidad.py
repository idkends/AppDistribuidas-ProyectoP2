"""[OBS] Configuración de los tres pilares de la observabilidad con OpenTelemetry.

Todo se envía por OTLP al contenedor "observabilidad" (grafana/otel-lgtm), que
incluye Loki (logs), Prometheus (métricas), Tempo (trazas) y Grafana (paneles).

- [OBS-LOGS]     Logs estructurados en JSON (consola) + envío a Loki, con el
                 trace_id para saltar del log a su traza.
- [OBS-MÉTRICAS] Métricas HTTP automáticas (cantidad, duración, códigos de
                 estado) + métricas de negocio (aplicacion/telemetria.py).
- [OBS-TRAZAS]   Spans automáticos de FastAPI y de cada consulta SQL a
                 PostgreSQL, + spans propios por transacción de negocio.
"""
from __future__ import annotations

import atexit
import json
import logging
import sys
from datetime import datetime, timezone

from fastapi import FastAPI
from opentelemetry import metrics, trace
from opentelemetry.exporter.otlp.proto.grpc.log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.logging.handler import LoggingHandler
from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
from opentelemetry.logs import set_logger_provider
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

_ESTANDAR = set(vars(logging.makeLogRecord({}))) | {"message", "asctime", "taskName"}


class FormateadorJSON(logging.Formatter):
    """[OBS-LOGS] Cada log es una línea JSON con nivel, mensaje, contexto y trace_id."""

    def __init__(self, servicio: str):
        super().__init__()
        self._servicio = servicio

    def format(self, registro: logging.LogRecord) -> str:
        evento = {
            "timestamp": datetime.fromtimestamp(registro.created, tz=timezone.utc).isoformat(),
            "nivel": registro.levelname,
            "servicio": self._servicio,
            "logger": registro.name,
            "mensaje": registro.getMessage(),
        }
        contexto = trace.get_current_span().get_span_context()
        if contexto.is_valid:
            evento["trace_id"] = format(contexto.trace_id, "032x")
            evento["span_id"] = format(contexto.span_id, "016x")
        for clave, valor in vars(registro).items():   # campos de extra={...}
            if clave not in _ESTANDAR and not clave.startswith("_"):
                evento[clave] = valor
        if registro.exc_info:
            evento["excepcion"] = self.formatException(registro.exc_info)
        return json.dumps(evento, ensure_ascii=False, default=str)


def configurar_observabilidad(app: FastAPI, motor_bd, servicio: str, entorno: str) -> None:
    recurso = Resource.create({
        "service.name": servicio,
        "service.namespace": "biblioteca",
        "service.version": "1.0.0",
        "deployment.environment": entorno,
    })

    # [OBS-TRAZAS]
    proveedor_trazas = TracerProvider(resource=recurso)
    proveedor_trazas.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(proveedor_trazas)

    # [OBS-MÉTRICAS] se exportan cada 10 segundos
    lector = PeriodicExportingMetricReader(OTLPMetricExporter(), export_interval_millis=10_000)
    proveedor_metricas = MeterProvider(resource=recurso, metric_readers=[lector])
    metrics.set_meter_provider(proveedor_metricas)

    # [OBS-LOGS] consola en JSON + Loki
    proveedor_logs = LoggerProvider(resource=recurso)
    proveedor_logs.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter()))
    set_logger_provider(proveedor_logs)

    raiz = logging.getLogger()
    raiz.handlers.clear()
    raiz.setLevel(logging.INFO)
    consola = logging.StreamHandler(sys.stdout)
    consola.setFormatter(FormateadorJSON(servicio))
    raiz.addHandler(consola)
    raiz.addHandler(LoggingHandler(level=logging.INFO, logger_provider=proveedor_logs))
    logging.getLogger("uvicorn.access").disabled = True   # ya quedan como spans y métricas

    # Instrumentación automática: cada petición HTTP y cada consulta SQL
    # aparecen como spans de la misma traza.
    FastAPIInstrumentor.instrument_app(app, excluded_urls="salud,metrics")
    SQLAlchemyInstrumentor().instrument(engine=motor_bd, enable_commenter=False)

    @atexit.register
    def _vaciar() -> None:
        proveedor_trazas.shutdown()
        proveedor_logs.shutdown()
        proveedor_metricas.shutdown()
