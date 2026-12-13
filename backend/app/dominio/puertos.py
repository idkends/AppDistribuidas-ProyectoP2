"""Puertos: las abstracciones de las que dependen los servicios.

[SOLID-D] Inversión de dependencias: los servicios de la capa de aplicación
(alto nivel) dependen de estas interfaces, NO de SQLAlchemy, bcrypt o PyJWT
(bajo nivel). Las implementaciones concretas viven en infraestructura/ y se
"inyectan" desde api/dependencias.py. Por eso las pruebas pueden usar
repositorios en memoria sin levantar PostgreSQL.

[SOLID-I] Segregación de interfaces: en lugar de un único "RepositorioGeneral"
con 30 métodos, cada cliente depende solo de lo que usa:
  - ServicioCatalogo solo LEE libros  -> LectorCatalogo
  - ServicioPrestamos además los BLOQUEA y MODIFICA -> RepositorioLibros
  - El login solo EMITE tokens -> EmisorTokens; la API solo los VERIFICA ->
    VerificadorTokens. Ninguno se ve obligado a depender de métodos que no usa.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol, Self

from .entidades import Libro, Movimiento, Multa, Prestamo, Rol, Usuario


# ------------------------------------------------------------------ libros
class LectorCatalogo(Protocol):
    def obtener(self, libro_id: int) -> Libro | None: ...
    def buscar(self, texto: str | None) -> list[Libro]: ...


class RepositorioLibros(LectorCatalogo, Protocol):
    def agregar(self, libro: Libro) -> None: ...
    def existe_isbn(self, isbn: str) -> bool: ...

    def obtener_para_actualizar(self, ids: list[int], bloquear: bool = True) -> list[Libro]:
        """Lee los libros que se van a modificar. Con bloquear=True usa
        SELECT ... FOR UPDATE para aislar transacciones concurrentes. [ACID-I]"""
        ...


# ------------------------------------------------------------------ usuarios
class RepositorioUsuarios(Protocol):
    def obtener(self, usuario_id: int) -> Usuario | None: ...
    def por_email(self, email: str) -> Usuario | None: ...
    def agregar(self, usuario: Usuario) -> None: ...
    def listar(self) -> list[Usuario]: ...


# ------------------------------------------------------------------ préstamos
class RepositorioPrestamos(Protocol):
    def agregar(self, prestamo: Prestamo) -> None: ...
    def obtener_para_actualizar(self, prestamo_id: int) -> Prestamo | None: ...
    def activos_de_usuario(self, usuario_id: int) -> list[Prestamo]: ...
    def de_usuario(self, usuario_id: int) -> list[Prestamo]: ...
    def listar(self, solo_activos: bool = False) -> list[Prestamo]: ...


class RepositorioMultas(Protocol):
    def agregar(self, multa: Multa) -> None: ...
    def obtener_para_actualizar(self, multa_id: int) -> Multa | None: ...
    def pendientes_de_usuario(self, usuario_id: int) -> list[Multa]: ...
    def de_usuario(self, usuario_id: int) -> list[Multa]: ...


class RepositorioMovimientos(Protocol):
    def registrar(self, movimiento: Movimiento) -> None: ...
    def recientes(self, limite: int = 50) -> list[Movimiento]: ...


class RepositorioTokensRevocados(Protocol):
    def revocar(self, jti: str, expira_en: datetime) -> None: ...
    def esta_revocado(self, jti: str) -> bool: ...


# ------------------------------------------------------------------ transacción
class UnidadDeTrabajo(Protocol):
    """[PATRÓN] Unit of Work: agrupa todas las escrituras de una operación de
    negocio en UNA transacción de base de datos.

    Uso:
        with fabrica_uow() as uow:      # BEGIN
            ...                         # lecturas y escrituras
            uow.confirmar()             # COMMIT
        # Si ocurre una excepción o no se llama a confirmar(): ROLLBACK [ACID-A]
    """

    libros: RepositorioLibros
    usuarios: RepositorioUsuarios
    prestamos: RepositorioPrestamos
    multas: RepositorioMultas
    movimientos: RepositorioMovimientos
    tokens_revocados: RepositorioTokensRevocados

    def __enter__(self) -> Self: ...
    def __exit__(self, *exc) -> None: ...
    def confirmar(self) -> None: ...
    def revertir(self) -> None: ...
    def enviar_cambios(self) -> None:
        """Envía los cambios pendientes a la BD (flush) SIN confirmarlos."""
        ...


class FabricaUnidadDeTrabajo(Protocol):
    def __call__(self) -> UnidadDeTrabajo: ...


# ------------------------------------------------------------------ seguridad [AUTH]
class HasherContrasenas(Protocol):
    def hashear(self, contrasena: str) -> str: ...
    def verificar(self, contrasena: str, hash_guardado: str) -> bool: ...


@dataclass(frozen=True)
class DatosToken:
    """Lo que la API necesita saber de un token ya verificado."""

    usuario_id: int
    email: str
    nombre: str
    rol: Rol
    jti: str
    expira_en: datetime


@dataclass(frozen=True)
class TokenEmitido:
    token: str
    expira_en: datetime


class EmisorTokens(Protocol):
    def emitir(self, usuario: Usuario) -> TokenEmitido: ...


class VerificadorTokens(Protocol):
    def verificar(self, token: str) -> DatosToken: ...


# ------------------------------------------------------------------ tiempo
class Reloj(Protocol):
    """Abstracción de la fecha actual: permite probar préstamos vencidos."""

    def hoy(self) -> date: ...
