"""Tablas de PostgreSQL y su mapeo a las entidades del dominio.

Se usa el "mapeo imperativo" de SQLAlchemy: las tablas se definen aquí y se
asocian a las clases de dominio/entidades.py SIN que esas clases hereden de
SQLAlchemy. Así el dominio sigue siendo independiente de la base de datos.
[SOLID-D]
"""
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    Text,
)
from sqlalchemy.orm import registry

from ..dominio.entidades import EstadoPrestamo, Libro, Movimiento, Multa, Prestamo, Rol, Usuario

metadata = MetaData()
mapeador = registry(metadata=metadata)

# [ACID-C] Consistencia: además de las validaciones del dominio, la base de
# datos impone las reglas con CHECK, UNIQUE, NOT NULL y claves foráneas.
# Aunque alguien se salte la aplicación, PostgreSQL no acepta datos inválidos.

usuarios = Table(
    "usuarios", metadata,
    Column("id", Integer, primary_key=True),
    Column("nombre", String(120), nullable=False),
    Column("email", String(160), nullable=False, unique=True),
    Column("hash_contrasena", String(100), nullable=False),
    Column("rol", Enum(Rol, name="rol", values_callable=lambda e: [x.value for x in e]),
           nullable=False),
    Column("activo", Boolean, nullable=False, default=True),
    Column("creado_en", DateTime(timezone=True), nullable=False),
)

libros = Table(
    "libros", metadata,
    Column("id", Integer, primary_key=True),
    Column("isbn", String(20), nullable=False, unique=True),
    Column("titulo", String(200), nullable=False),
    Column("autor", String(150), nullable=False),
    Column("anio", Integer, nullable=False),
    Column("ejemplares_total", Integer, nullable=False),
    Column("disponibles", Integer, nullable=False),
    CheckConstraint("ejemplares_total >= 1", name="ck_libros_total_positivo"),
    CheckConstraint("disponibles >= 0", name="ck_libros_disponibles_no_negativo"),
    CheckConstraint("disponibles <= ejemplares_total", name="ck_libros_disponibles_max"),
)

prestamos = Table(
    "prestamos", metadata,
    Column("id", Integer, primary_key=True),
    Column("usuario_id", ForeignKey("usuarios.id"), nullable=False, index=True),
    Column("libro_id", ForeignKey("libros.id"), nullable=False, index=True),
    Column("fecha_prestamo", Date, nullable=False),
    Column("fecha_vencimiento", Date, nullable=False),
    Column("fecha_devolucion", Date),
    Column("estado", Enum(EstadoPrestamo, name="estado_prestamo",
                          values_callable=lambda e: [x.value for x in e]), nullable=False),
    CheckConstraint("fecha_vencimiento >= fecha_prestamo", name="ck_prestamos_fechas"),
    CheckConstraint("(estado = 'devuelto') = (fecha_devolucion IS NOT NULL)",
                    name="ck_prestamos_devolucion_coherente"),
)

multas = Table(
    "multas", metadata,
    Column("id", Integer, primary_key=True),
    Column("prestamo_id", ForeignKey("prestamos.id"), nullable=False, unique=True),
    Column("usuario_id", ForeignKey("usuarios.id"), nullable=False, index=True),
    Column("monto", Numeric(8, 2), nullable=False),
    Column("dias_atraso", Integer, nullable=False),
    Column("pagada", Boolean, nullable=False, default=False),
    Column("creada_en", DateTime(timezone=True), nullable=False),
    Column("pagada_en", DateTime(timezone=True)),
    CheckConstraint("monto > 0", name="ck_multas_monto_positivo"),
)

movimientos = Table(
    "movimientos", metadata,
    Column("id", Integer, primary_key=True),
    Column("tipo", String(30), nullable=False),
    Column("usuario_id", ForeignKey("usuarios.id")),
    Column("detalle", Text, nullable=False),
    Column("creado_en", DateTime(timezone=True), nullable=False, index=True),
)

tokens_revocados = Table(
    "tokens_revocados", metadata,
    Column("jti", String(64), primary_key=True),
    Column("expira_en", DateTime(timezone=True), nullable=False),
)

_mapeado = False


def mapear_entidades() -> None:
    """Asocia cada clase del dominio con su tabla (solo una vez)."""
    global _mapeado
    if _mapeado:
        return
    mapeador.map_imperatively(Usuario, usuarios)
    mapeador.map_imperatively(Libro, libros)
    mapeador.map_imperatively(Prestamo, prestamos)
    mapeador.map_imperatively(Multa, multas)
    mapeador.map_imperatively(Movimiento, movimientos)
    _mapeado = True
