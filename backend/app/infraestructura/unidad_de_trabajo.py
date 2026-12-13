"""Unidad de Trabajo con SQLAlchemy + PostgreSQL: aquí viven las transacciones.

Este es el archivo clave para explicar ACID en la exposición.
"""
from __future__ import annotations

import logging

from sqlalchemy import create_engine
from sqlalchemy.exc import DBAPIError, IntegrityError, OperationalError
from sqlalchemy.orm import Session, sessionmaker

from ..dominio.excepciones import ReglaNegocioViolada, ServicioNoDisponible
from .repositorios import (
    RepositorioLibrosSQL,
    RepositorioMovimientosSQL,
    RepositorioMultasSQL,
    RepositorioPrestamosSQL,
    RepositorioTokensRevocadosSQL,
    RepositorioUsuariosSQL,
)

log = logging.getLogger("biblioteca.bd")


def crear_motor(url: str):
    # [ACID-I] Nivel de aislamiento READ COMMITTED (el de PostgreSQL por defecto):
    # cada consulta ve solo datos ya confirmados por otras transacciones (no hay
    # "lecturas sucias"). Las carreras sobre el stock se evitan además con
    # bloqueos de fila SELECT ... FOR UPDATE (ver repositorios.py).
    return create_engine(url, isolation_level="READ COMMITTED", pool_size=15,
                         max_overflow=10, pool_pre_ping=True)


class UnidadDeTrabajoSQL:
    """[PATRÓN] Unit of Work + [ACID-A] Atomicidad.

    - __enter__ abre una sesión y una transacción (BEGIN).
    - confirmar() hace COMMIT: todos los cambios quedan guardados juntos.
    - Si sale del bloque "with" por una excepción, o sin llamar a confirmar(),
      se hace ROLLBACK: NINGÚN cambio queda guardado.

    [ACID-D] Durabilidad: cuando PostgreSQL responde al COMMIT, ya escribió la
    transacción en su registro WAL en disco (synchronous_commit = on). Los
    datos sobreviven a reinicios porque viven en un volumen de Docker.

    [SOLID-S] Esta clase solo administra la transacción y entrega los
    repositorios; no contiene reglas de negocio.
    """

    def __init__(self, fabrica_sesiones: sessionmaker[Session]):
        self._fabrica = fabrica_sesiones
        self._sesion: Session | None = None
        self._confirmada = False

    def __enter__(self) -> "UnidadDeTrabajoSQL":
        self._sesion = self._fabrica()
        self._confirmada = False
        s = self._sesion
        self.libros = RepositorioLibrosSQL(s)
        self.usuarios = RepositorioUsuariosSQL(s)
        self.prestamos = RepositorioPrestamosSQL(s)
        self.multas = RepositorioMultasSQL(s)
        self.movimientos = RepositorioMovimientosSQL(s)
        self.tokens_revocados = RepositorioTokensRevocadosSQL(s)
        return self

    def __exit__(self, tipo_exc, exc, tb) -> None:
        try:
            if tipo_exc is not None:
                self.revertir()                    # ROLLBACK por error
        finally:
            # close() libera la conexión. Si no hubo COMMIT (por ejemplo, en una
            # consulta de solo lectura), la transacción abierta se descarta
            # igual que con un ROLLBACK. Los objetos ya cargados conservan sus
            # datos para poder devolverlos en la respuesta HTTP.
            self._sesion.close()
        if tipo_exc is not None and issubclass(tipo_exc, DBAPIError):
            # [EXC] Se traducen errores técnicos de la BD a errores del dominio.
            raise self._traducir(exc) from exc

    def enviar_cambios(self) -> None:
        try:
            self._sesion.flush()
        except DBAPIError as e:
            raise self._traducir(e) from e

    def confirmar(self) -> None:
        try:
            self._sesion.commit()                  # COMMIT [ACID-A] [ACID-D]
            self._confirmada = True
        except DBAPIError as e:
            self._sesion.rollback()
            raise self._traducir(e) from e

    def revertir(self) -> None:
        self._sesion.rollback()                    # ROLLBACK [ACID-A]

    @staticmethod
    def _traducir(error: DBAPIError) -> Exception:
        """[EXC] Convierte excepciones de PostgreSQL en excepciones del dominio."""
        if isinstance(error, IntegrityError):
            # [ACID-C] Un CHECK/UNIQUE/FK de PostgreSQL rechazó los datos.
            restriccion = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
            log.warning("Restricción de integridad violada: %s", restriccion)
            return ReglaNegocioViolada(
                f"La base de datos rechazó la operación por la restricción «{restriccion}»")
        if isinstance(error, OperationalError):
            log.error("Base de datos no disponible: %s", error.orig)
            return ServicioNoDisponible("La base de datos no está disponible. Intenta de nuevo.")
        log.error("Error de base de datos: %s", error.orig)
        return ServicioNoDisponible("Error inesperado de base de datos")


class FabricaUnidadDeTrabajoSQL:
    """Crea una Unidad de Trabajo nueva para cada operación."""

    def __init__(self, url: str):
        self.motor = crear_motor(url)
        # expire_on_commit=False: tras el COMMIT los objetos conservan sus valores.
        self._sesiones = sessionmaker(bind=self.motor, expire_on_commit=False)

    def __call__(self) -> UnidadDeTrabajoSQL:
        return UnidadDeTrabajoSQL(self._sesiones)
