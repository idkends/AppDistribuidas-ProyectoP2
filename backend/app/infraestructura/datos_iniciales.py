"""Crea las tablas y carga datos de ejemplo la primera vez que arranca el sistema."""
from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy import text

from ..dominio.entidades import EstadoPrestamo, Libro, Movimiento, Prestamo, Rol, Usuario
from ..dominio.puertos import HasherContrasenas, Reloj
from .modelos import metadata
from .unidad_de_trabajo import FabricaUnidadDeTrabajoSQL

log = logging.getLogger("biblioteca.datos_iniciales")

# Usuarios de prueba (contraseñas solo para desarrollo, documentadas en el README).
USUARIOS = [
    ("Ana Torres", "ana@biblioteca.test", "Estudiante123", Rol.ESTUDIANTE),
    ("Bruno Paredes", "bruno@biblioteca.test", "Estudiante123", Rol.ESTUDIANTE),
    ("Diego Salazar", "diego@biblioteca.test", "Docente123", Rol.DOCENTE),
    ("Luis Andrade", "luis@biblioteca.test", "Biblio123", Rol.BIBLIOTECARIO),
    ("Carla Mena", "carla@biblioteca.test", "Admin123", Rol.ADMIN),
]

LIBROS = [
    ("978-0132143011", "Sistemas distribuidos: principios y paradigmas", "Andrew S. Tanenbaum", 2008, 3),
    ("978-1449373320", "Designing Data-Intensive Applications", "Martin Kleppmann", 2017, 2),
    ("978-0134494166", "Clean Architecture", "Robert C. Martin", 2017, 2),
    ("978-0201633610", "Design Patterns", "Erich Gamma et al.", 1994, 2),
    ("978-1492034025", "Building Microservices", "Sam Newman", 2021, 2),
    ("978-1617293276", "OAuth 2 in Action", "Justin Richer y Antonio Sanso", 2017, 1),
    ("978-1492034018", "Observability Engineering", "Charity Majors et al.", 2022, 2),
    ("978-0321125217", "Domain-Driven Design", "Eric Evans", 2003, 1),
]


def preparar_base_de_datos(fabrica: FabricaUnidadDeTrabajoSQL, hasher: HasherContrasenas,
                           reloj: Reloj, cargar_ejemplos: bool) -> None:
    # Un candado de PostgreSQL evita que dos procesos creen las tablas a la vez.
    with fabrica.motor.begin() as conexion:
        conexion.execute(text("SELECT pg_advisory_xact_lock(4242)"))
        metadata.create_all(conexion)

    if not cargar_ejemplos:
        return
    with fabrica() as uow:
        if uow.usuarios.listar():
            return  # ya hay datos: no se vuelve a sembrar (los cambios persisten) [ACID-D]
        usuarios = {}
        for nombre, email, clave, rol in USUARIOS:
            u = Usuario(nombre=nombre, email=email, hash_contrasena=hasher.hashear(clave), rol=rol)
            uow.usuarios.agregar(u)
            usuarios[email] = u
        libros = []
        for isbn, titulo, autor, anio, n in LIBROS:
            libro = Libro(isbn=isbn, titulo=titulo, autor=autor, anio=anio,
                          ejemplares_total=n, disponibles=n)
            uow.libros.agregar(libro)
            libros.append(libro)
        uow.enviar_cambios()

        # Un préstamo VENCIDO de Bruno, para demostrar la multa al devolverlo.
        hoy = reloj.hoy()
        vencido = libros[2]
        vencido.prestar_ejemplar()
        uow.prestamos.agregar(Prestamo(
            usuario_id=usuarios["bruno@biblioteca.test"].id, libro_id=vencido.id,
            fecha_prestamo=hoy - timedelta(days=20), fecha_vencimiento=hoy - timedelta(days=6),
            estado=EstadoPrestamo.ACTIVO))
        uow.movimientos.registrar(Movimiento(tipo="SISTEMA", detalle="Carga de datos iniciales"))
        uow.confirmar()
    log.info("Datos iniciales cargados", extra={"usuarios": len(USUARIOS), "libros": len(LIBROS)})
