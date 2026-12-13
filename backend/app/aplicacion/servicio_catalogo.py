"""Casos de uso del catálogo de libros."""
from __future__ import annotations

import logging

from ..dominio.entidades import Libro, Movimiento
from ..dominio.excepciones import Duplicado, RecursoNoEncontrado
from ..dominio.puertos import FabricaUnidadDeTrabajo

log = logging.getLogger("biblioteca.catalogo")


class ServicioCatalogo:
    """[SOLID-S] Solo gestiona el catálogo: consultar, registrar libros y
    agregar ejemplares. Los préstamos son responsabilidad de ServicioPrestamos."""

    def __init__(self, fabrica_uow: FabricaUnidadDeTrabajo):
        self._uow = fabrica_uow

    def buscar(self, texto: str | None = None) -> list[Libro]:
        with self._uow() as uow:
            # [SOLID-I] Aquí solo se usan métodos de lectura (LectorCatalogo).
            return uow.libros.buscar(texto)

    def obtener(self, libro_id: int) -> Libro:
        with self._uow() as uow:
            libro = uow.libros.obtener(libro_id)
        if libro is None:
            raise RecursoNoEncontrado("Libro", libro_id)
        return libro

    def registrar_libro(self, isbn: str, titulo: str, autor: str, anio: int,
                        ejemplares: int, responsable_id: int) -> Libro:
        # El constructor de Libro valida las reglas [ACID-C] antes de tocar la BD.
        libro = Libro(isbn=isbn.strip(), titulo=titulo.strip(), autor=autor.strip(),
                      anio=anio, ejemplares_total=ejemplares, disponibles=ejemplares)
        with self._uow() as uow:
            if uow.libros.existe_isbn(libro.isbn):
                raise Duplicado(f"Ya existe un libro con ISBN {libro.isbn}")
            uow.libros.agregar(libro)
            uow.movimientos.registrar(Movimiento(
                tipo="ALTA_LIBRO", usuario_id=responsable_id,
                detalle=f"Registro de «{libro.titulo}» ({ejemplares} ejemplares)"))
            uow.confirmar()
        log.info("Libro registrado", extra={"isbn": libro.isbn, "ejemplares": ejemplares})
        return libro

    def agregar_ejemplares(self, libro_id: int, cantidad: int, responsable_id: int) -> Libro:
        with self._uow() as uow:
            libros = uow.libros.obtener_para_actualizar([libro_id])
            if not libros:
                raise RecursoNoEncontrado("Libro", libro_id)
            libro = libros[0]
            libro.agregar_ejemplares(cantidad)
            uow.movimientos.registrar(Movimiento(
                tipo="EJEMPLARES", usuario_id=responsable_id,
                detalle=f"+{cantidad} ejemplar(es) de «{libro.titulo}»"))
            uow.confirmar()
        return libro
