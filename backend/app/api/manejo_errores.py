"""[EXC] Manejo centralizado de excepciones.

Todas las respuestas de error tienen la misma forma:
    {"error": {"codigo": "SIN_EJEMPLARES", "mensaje": "...", "trace_id": "..."}}
El trace_id permite buscar en Grafana (Tempo y Loki) qué pasó exactamente.

Capas de manejo:
 1. Errores esperados del dominio (ErrorBiblioteca y subclases) -> 4xx/503.
 2. Errores de validación de datos de entrada (Pydantic)        -> 422.
 3. Errores HTTP de FastAPI (ruta inexistente, método no permitido).
 4. Cualquier otra excepción no prevista                        -> 500 genérico
    (el detalle técnico va al log, nunca al cliente).
"""
from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from opentelemetry import metrics, trace
from opentelemetry.trace import Status, StatusCode
from starlette.exceptions import HTTPException as StarletteHTTPException

from ..dominio import excepciones as ex

log = logging.getLogger("biblioteca.errores")
_errores = metrics.get_meter("biblioteca.api").create_counter(
    "biblioteca.errores", description="Errores devueltos por la API, por código")

# [SOLID-O] Tabla de traducción excepción -> código HTTP. Para un nuevo tipo
# de error basta con crear la excepción (heredando de una existente) o añadir
# una línea aquí; los manejadores no cambian. Se busca por herencia (MRO), así
# que SinEjemplaresDisponibles hereda el 409 de ReglaNegocioViolada.
CODIGOS_HTTP: dict[type[ex.ErrorBiblioteca], int] = {
    ex.RecursoNoEncontrado: 404,
    ex.ReglaNegocioViolada: 409,
    ex.CredencialesInvalidas: 401,
    ex.TokenInvalido: 401,
    ex.PermisoDenegado: 403,
    ex.ServicioNoDisponible: 503,
    ex.FalloSimulado: 500,
    ex.ErrorBiblioteca: 400,
}


def _codigo_http(error: ex.ErrorBiblioteca) -> int:
    for clase in type(error).__mro__:
        if clase in CODIGOS_HTTP:
            return CODIGOS_HTTP[clase]
    return 400


def _trace_id() -> str | None:
    contexto = trace.get_current_span().get_span_context()
    return format(contexto.trace_id, "032x") if contexto.is_valid else None


def _respuesta(estado: int, codigo: str, mensaje: str, **extra) -> JSONResponse:
    _errores.add(1, {"codigo": codigo, "estado": estado})
    cuerpo = {"error": {"codigo": codigo, "mensaje": mensaje, "trace_id": _trace_id(), **extra}}
    cabeceras = {"WWW-Authenticate": "Bearer"} if estado == 401 else None
    return JSONResponse(cuerpo, status_code=estado, headers=cabeceras)


def registrar_manejadores(app: FastAPI) -> None:
    @app.exception_handler(ex.ErrorBiblioteca)
    async def error_dominio(request: Request, error: ex.ErrorBiblioteca):
        estado = _codigo_http(error)
        nivel = logging.ERROR if estado >= 500 else logging.WARNING
        log.log(nivel, "%s: %s", error.codigo, error.mensaje,
                extra={"codigo": error.codigo, "estado": estado, "ruta": request.url.path})
        span = trace.get_current_span()
        span.record_exception(error)
        if estado >= 500:
            span.set_status(Status(StatusCode.ERROR, error.mensaje))
        return _respuesta(estado, error.codigo, error.mensaje)

    @app.exception_handler(RequestValidationError)
    async def error_validacion(request: Request, error: RequestValidationError):
        campos = [{"campo": ".".join(str(p) for p in e["loc"][1:]), "problema": e["msg"]}
                  for e in error.errors()]
        log.warning("Datos de entrada inválidos", extra={"ruta": request.url.path, "campos": campos})
        return _respuesta(422, "DATOS_INVALIDOS", "Los datos enviados no son válidos", campos=campos)

    @app.exception_handler(StarletteHTTPException)
    async def error_http(request: Request, error: StarletteHTTPException):
        return _respuesta(error.status_code, f"HTTP_{error.status_code}", str(error.detail))

    @app.exception_handler(Exception)
    async def error_inesperado(request: Request, error: Exception):
        # El cliente recibe un mensaje genérico; el detalle (con la traza de
        # la pila) queda en el log y en Tempo, enlazado por el trace_id.
        log.exception("Error inesperado en %s", request.url.path)
        trace.get_current_span().set_status(Status(StatusCode.ERROR, type(error).__name__))
        return _respuesta(500, "ERROR_INTERNO", "Ocurrió un error inesperado. Ya quedó registrado.")
