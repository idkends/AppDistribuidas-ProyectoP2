"""Esquemas de entrada y salida de la API (validación con Pydantic).

[EXC] Pydantic rechaza automáticamente datos mal formados (correo inválido,
año fuera de rango, lista vacía...) antes de llegar a los servicios -> HTTP 422.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from ..dominio.entidades import EstadoPrestamo, Rol

# Formato básico de correo, validado con una expresión regular propia porque
# el validador estándar rechaza dominios reservados como ".test", que se usan
# para los usuarios de prueba.
PATRON_EMAIL = r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$"


class _Salida(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ------------------------------------------------------------------ auth
class Registro(BaseModel):
    nombre: str = Field(min_length=3, max_length=120, examples=["María López"])
    email: str = Field(pattern=PATRON_EMAIL, max_length=160, examples=["maria@biblioteca.test"])
    contrasena: str = Field(min_length=8, max_length=72, examples=["Segura123"])


class Login(BaseModel):
    email: str = Field(pattern=PATRON_EMAIL, max_length=160, examples=["ana@biblioteca.test"])
    contrasena: str = Field(min_length=1, max_length=72, examples=["Estudiante123"])


class UsuarioSalida(_Salida):
    id: int
    nombre: str
    email: str
    rol: Rol


class TokenSalida(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expira_en: datetime
    usuario: UsuarioSalida


# ------------------------------------------------------------------ libros
class LibroNuevo(BaseModel):
    isbn: str = Field(min_length=10, max_length=20, examples=["978-0596007126"])
    titulo: str = Field(min_length=2, max_length=200, examples=["Head First Design Patterns"])
    autor: str = Field(min_length=2, max_length=150, examples=["Eric Freeman"])
    anio: int = Field(ge=1450, le=2100, examples=[2004])
    ejemplares: int = Field(ge=1, le=100, examples=[2])


class Ejemplares(BaseModel):
    cantidad: int = Field(ge=1, le=100)


class LibroSalida(_Salida):
    id: int
    isbn: str
    titulo: str
    autor: str
    anio: int
    ejemplares_total: int
    disponibles: int


# ------------------------------------------------------------------ préstamos
class SolicitudPrestamo(BaseModel):
    libro_ids: list[int] = Field(min_length=1, max_length=5, examples=[[1, 2]])


class PrestamoSalida(_Salida):
    id: int
    usuario_id: int
    libro_id: int
    titulo: str | None = None
    lector: str | None = None
    fecha_prestamo: date
    fecha_vencimiento: date
    fecha_devolucion: date | None
    estado: EstadoPrestamo
    vencido: bool = False


class ResultadoPrestamoSalida(BaseModel):
    mensaje: str
    prestamos: list[PrestamoSalida]


class MultaSalida(_Salida):
    id: int
    prestamo_id: int
    monto: Decimal
    dias_atraso: int
    pagada: bool
    creada_en: datetime


class DevolucionSalida(BaseModel):
    prestamo: PrestamoSalida
    multa: MultaSalida | None


class MovimientoSalida(_Salida):
    id: int
    tipo: str
    detalle: str
    usuario_id: int | None
    creado_en: datetime


class ResumenSalida(_Salida):
    titulos: int
    ejemplares: int
    disponibles: int
    prestamos_activos: int
    prestamos_vencidos: int
    multas_pendientes: int
    monto_multas_pendientes: Decimal
    usuarios: int


class PoliticaSalida(BaseModel):
    rol: str
    plazo_dias: int
    max_prestamos_activos: int
    descripcion: str
