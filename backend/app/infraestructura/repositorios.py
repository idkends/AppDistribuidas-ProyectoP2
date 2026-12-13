"""Implementaciones con SQLAlchemy de los repositorios (puertos del dominio).

[PATRÓN] Repository: esconden las consultas SQL detrás de métodos con nombres
del negocio ("activos_de_usuario", "pendientes_de_usuario"...).

[SOLID-L] Estas clases pueden sustituir a cualquier otra implementación del
mismo puerto (por ejemplo, los repositorios en memoria de tests/fakes.py) sin
que los servicios noten la diferencia.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from ..dominio.entidades import EstadoPrestamo, Libro, Movimiento, Multa, Prestamo, Usuario
from .modelos import tokens_revocados


class _BaseRepositorio:
    def __init__(self, sesion: Session):
        self._s = sesion


class RepositorioLibrosSQL(_BaseRepositorio):
    def obtener(self, libro_id: int) -> Libro | None:
        return self._s.get(Libro, libro_id)

    def buscar(self, texto: str | None) -> list[Libro]:
        consulta = select(Libro).order_by(Libro.titulo)
        if texto:
            patron = f"%{texto.strip()}%"
            consulta = consulta.where(or_(Libro.titulo.ilike(patron), Libro.autor.ilike(patron),
                                          Libro.isbn.ilike(patron)))
        return list(self._s.scalars(consulta))

    def agregar(self, libro: Libro) -> None:
        self._s.add(libro)

    def existe_isbn(self, isbn: str) -> bool:
        return self._s.scalar(select(Libro.id).where(Libro.isbn == isbn)) is not None

    def obtener_para_actualizar(self, ids: list[int], bloquear: bool = True) -> list[Libro]:
        consulta = select(Libro).where(Libro.id.in_(ids)).order_by(Libro.id)
        if bloquear:
            # [ACID-I] SELECT ... FOR UPDATE: bloqueo pesimista de las filas.
            # Otra transacción que quiera las mismas filas espera hasta nuestro
            # COMMIT/ROLLBACK. populate_existing refresca los objetos que ya
            # estuvieran en la sesión con los valores recién bloqueados.
            consulta = consulta.with_for_update().execution_options(populate_existing=True)
        return list(self._s.scalars(consulta))


class RepositorioUsuariosSQL(_BaseRepositorio):
    def obtener(self, usuario_id: int) -> Usuario | None:
        return self._s.get(Usuario, usuario_id)

    def por_email(self, email: str) -> Usuario | None:
        return self._s.scalar(select(Usuario).where(Usuario.email == email))

    def agregar(self, usuario: Usuario) -> None:
        self._s.add(usuario)

    def listar(self) -> list[Usuario]:
        return list(self._s.scalars(select(Usuario).order_by(Usuario.id)))


class RepositorioPrestamosSQL(_BaseRepositorio):
    def agregar(self, prestamo: Prestamo) -> None:
        self._s.add(prestamo)

    def obtener_para_actualizar(self, prestamo_id: int) -> Prestamo | None:
        # [ACID-I] Evita que dos bibliotecarios registren la misma devolución a la vez.
        return self._s.scalar(select(Prestamo).where(Prestamo.id == prestamo_id).with_for_update())

    def activos_de_usuario(self, usuario_id: int) -> list[Prestamo]:
        return list(self._s.scalars(select(Prestamo).where(
            Prestamo.usuario_id == usuario_id, Prestamo.estado == EstadoPrestamo.ACTIVO)))

    def de_usuario(self, usuario_id: int) -> list[Prestamo]:
        return list(self._s.scalars(select(Prestamo).where(Prestamo.usuario_id == usuario_id)
                                    .order_by(Prestamo.id.desc())))

    def listar(self, solo_activos: bool = False) -> list[Prestamo]:
        consulta = select(Prestamo).order_by(Prestamo.id.desc())
        if solo_activos:
            consulta = consulta.where(Prestamo.estado == EstadoPrestamo.ACTIVO)
        return list(self._s.scalars(consulta))


class RepositorioMultasSQL(_BaseRepositorio):
    def agregar(self, multa: Multa) -> None:
        self._s.add(multa)

    def obtener_para_actualizar(self, multa_id: int) -> Multa | None:
        return self._s.scalar(select(Multa).where(Multa.id == multa_id).with_for_update())

    def pendientes_de_usuario(self, usuario_id: int) -> list[Multa]:
        return list(self._s.scalars(select(Multa).where(
            Multa.usuario_id == usuario_id, Multa.pagada.is_(False))))

    def de_usuario(self, usuario_id: int) -> list[Multa]:
        return list(self._s.scalars(select(Multa).where(Multa.usuario_id == usuario_id)
                                    .order_by(Multa.id.desc())))


class RepositorioMovimientosSQL(_BaseRepositorio):
    def registrar(self, movimiento: Movimiento) -> None:
        self._s.add(movimiento)

    def recientes(self, limite: int = 50) -> list[Movimiento]:
        return list(self._s.scalars(select(Movimiento).order_by(Movimiento.id.desc()).limit(limite)))


class RepositorioTokensRevocadosSQL(_BaseRepositorio):
    def revocar(self, jti: str, expira_en: datetime) -> None:
        # De paso se limpian los tokens revocados que ya expiraron.
        self._s.execute(delete(tokens_revocados).where(
            tokens_revocados.c.expira_en < datetime.now(timezone.utc)))
        self._s.execute(tokens_revocados.insert().values(jti=jti, expira_en=expira_en))

    def esta_revocado(self, jti: str) -> bool:
        return self._s.scalar(select(tokens_revocados.c.jti).where(
            tokens_revocados.c.jti == jti)) is not None
