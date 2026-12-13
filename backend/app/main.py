"""Punto de entrada del backend (FastAPI).

Arquitectura en capas (inspirada en la arquitectura hexagonal / limpia):

    api/              -> HTTP: rutas, esquemas, autenticación, manejo de errores
    aplicacion/       -> casos de uso (servicios) y métricas de negocio
    dominio/          -> entidades, reglas, políticas, excepciones y puertos
    infraestructura/  -> PostgreSQL, Unit of Work, bcrypt, JWT, OpenTelemetry

Las dependencias apuntan hacia adentro: api -> aplicacion -> dominio <- infraestructura.
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from .api.dependencias import construir_contenedor
from .api.manejo_errores import registrar_manejadores
from .api.rutas import admin, auth, libros, prestamos, sistema
from .config import configuracion
from .infraestructura.datos_iniciales import preparar_base_de_datos
from .infraestructura.modelos import mapear_entidades
from .infraestructura.observabilidad import configurar_observabilidad

cfg = configuracion()
mapear_entidades()
contenedor = construir_contenedor(cfg)


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI):
    preparar_base_de_datos(contenedor.fabrica_uow, contenedor.hasher, contenedor.reloj,
                           cfg.cargar_datos_iniciales)
    logging.getLogger("biblioteca").info("Backend listo", extra={"entorno": cfg.entorno})
    yield


app = FastAPI(
    title="Biblioteca Universitaria - API",
    description=(
        "Proyecto final del Parcial 2 (Arquitectura de Software). "
        "Pulsa **Authorize** y pega el `access_token` de `/api/auth/login` para usar las rutas protegidas."
    ),
    version="1.0.0",
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
    lifespan=ciclo_de_vida,
)
app.state.contenedor = contenedor

configurar_observabilidad(app, contenedor.fabrica_uow.motor, cfg.servicio_nombre, cfg.entorno)
registrar_manejadores(app)
for router in (auth, libros, prestamos, admin, sistema):
    app.include_router(router)
