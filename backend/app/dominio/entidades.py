"""Entidades del dominio de la biblioteca.

Son clases de Python puras: no saben nada de FastAPI, SQL ni Docker.
La capa de infraestructura las "mapea" a tablas sin modificarlas
(ver infraestructura/modelos.py).

Convención de etiquetas usada en todo el proyecto (buscar con grep):
    [SOLID-S] [SOLID-O] [SOLID-L] [SOLID-I] [SOLID-D]
    [ACID-A] [ACID-C] [ACID-I] [ACID-D]
    [EXC] manejo de excepciones · [OBS] observabilidad · [AUTH] autenticación
    [PATRÓN] patrón de diseño (refactoring.guru)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import StrEnum

from .excepciones import (
    MultaYaPagada,
    PrestamoYaDevuelto,
    ReglaNegocioViolada,
    SinEjemplaresDisponibles,
)


class Rol(StrEnum):
    """Roles del sistema. Estudiante y docente son lectores (pueden pedir préstamos)."""

    ESTUDIANTE = "estudiante"
    DOCENTE = "docente"
    BIBLIOTECARIO = "bibliotecario"
    ADMIN = "admin"


class EstadoPrestamo(StrEnum):
    ACTIVO = "activo"
    DEVUELTO = "devuelto"


def ahora_utc() -> datetime:
    return datetime.now(timezone.utc)


# [SOLID-S] Cada entidad tiene una sola responsabilidad: proteger SUS propias
# reglas de negocio (invariantes). No guarda en base de datos, no valida HTTP
# y no escribe logs; eso lo hacen otras clases.


@dataclass(eq=False)
class Usuario:
    nombre: str
    email: str
    hash_contrasena: str
    rol: Rol = Rol.ESTUDIANTE
    activo: bool = True
    creado_en: datetime = field(default_factory=ahora_utc)
    id: int | None = None

    @property
    def es_lector(self) -> bool:
        return self.rol in (Rol.ESTUDIANTE, Rol.DOCENTE)


@dataclass(eq=False)
class Libro:
    isbn: str
    titulo: str
    autor: str
    anio: int
    ejemplares_total: int
    disponibles: int
    id: int | None = None

    def __post_init__(self) -> None:
        # [ACID-C] Regla de consistencia validada en el dominio. La base de datos
        # repite la misma regla con un CHECK (defensa en profundidad).
        if self.ejemplares_total < 1:
            raise ReglaNegocioViolada("Un libro debe tener al menos un ejemplar")
        if not 0 <= self.disponibles <= self.ejemplares_total:
            raise ReglaNegocioViolada("Los disponibles deben estar entre 0 y el total de ejemplares")

    def prestar_ejemplar(self) -> None:
        """Descuenta un ejemplar. Falla si no queda ninguno (nunca queda negativo)."""
        if self.disponibles < 1:
            raise SinEjemplaresDisponibles(self.titulo)
        self.disponibles -= 1

    def recibir_ejemplar(self) -> None:
        if self.disponibles >= self.ejemplares_total:
            raise ReglaNegocioViolada(f"«{self.titulo}» ya tiene todos sus ejemplares en estantería")
        self.disponibles += 1

    def agregar_ejemplares(self, cantidad: int) -> None:
        if cantidad < 1:
            raise ReglaNegocioViolada("La cantidad de ejemplares a agregar debe ser positiva")
        self.ejemplares_total += cantidad
        self.disponibles += cantidad


@dataclass(eq=False)
class Prestamo:
    usuario_id: int
    libro_id: int
    fecha_prestamo: date
    fecha_vencimiento: date
    estado: EstadoPrestamo = EstadoPrestamo.ACTIVO
    fecha_devolucion: date | None = None
    id: int | None = None

    def dias_de_atraso(self, fecha: date) -> int:
        return max(0, (fecha - self.fecha_vencimiento).days)

    def registrar_devolucion(self, fecha: date) -> int:
        """Marca el préstamo como devuelto y devuelve los días de atraso."""
        if self.estado is EstadoPrestamo.DEVUELTO:
            raise PrestamoYaDevuelto(self.id)
        self.estado = EstadoPrestamo.DEVUELTO
        self.fecha_devolucion = fecha
        return self.dias_de_atraso(fecha)


@dataclass(eq=False)
class Multa:
    prestamo_id: int
    usuario_id: int
    monto: Decimal
    dias_atraso: int
    pagada: bool = False
    creada_en: datetime = field(default_factory=ahora_utc)
    pagada_en: datetime | None = None
    id: int | None = None

    def pagar(self) -> None:
        if self.pagada:
            raise MultaYaPagada(self.id)
        self.pagada = True
        self.pagada_en = ahora_utc()


@dataclass(eq=False)
class Movimiento:
    """Registro de auditoría. Se guarda en la MISMA transacción que la operación
    que describe: si la operación se revierte, el movimiento tampoco queda. [ACID-A]"""

    tipo: str
    detalle: str
    usuario_id: int | None = None
    creado_en: datetime = field(default_factory=ahora_utc)
    id: int | None = None
