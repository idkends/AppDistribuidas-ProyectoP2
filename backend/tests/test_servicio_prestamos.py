"""Pruebas unitarias de las reglas de préstamo, sin base de datos (repositorios en memoria)."""
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.aplicacion.servicio_prestamos import OpcionesDemo, ServicioPrestamos
from app.dominio.entidades import EstadoPrestamo, Libro, Rol, Usuario
from app.dominio.excepciones import (
    FalloSimulado,
    LimitePrestamosExcedido,
    MultasPendientes,
    PermisoDenegado,
    PrestamoYaDevuelto,
    RolSinPoliticaDePrestamo,
    SinEjemplaresDisponibles,
)
from app.dominio.politicas import FabricaPoliticas

from .fakes import BaseEnMemoria, RelojFijo, UnidadDeTrabajoFalsa

HOY = date(2026, 12, 1)


@pytest.fixture
def base():
    b = BaseEnMemoria()
    b.usuarios.agregar(Usuario("Ana", "ana@t.test", "h", Rol.ESTUDIANTE))       # id 1
    b.usuarios.agregar(Usuario("Diego", "diego@t.test", "h", Rol.DOCENTE))      # id 2
    b.usuarios.agregar(Usuario("Luis", "luis@t.test", "h", Rol.BIBLIOTECARIO))  # id 3
    for i, n in enumerate([2, 1, 3, 1], start=1):
        b.libros.agregar(Libro(f"isbn-{i}", f"Libro {i}", "Autor", 2020, n, n))
    return b


@pytest.fixture
def reloj():
    return RelojFijo(HOY)


@pytest.fixture
def servicio(base, reloj):
    return ServicioPrestamos(lambda: UnidadDeTrabajoFalsa(base), FabricaPoliticas(), reloj)


def test_prestamo_exitoso_descuenta_ejemplares_y_fija_vencimiento(servicio, base):
    r = servicio.solicitar_prestamos(1, [1, 3])
    assert len(r.prestamos) == 2
    assert base.libros.filas[1].disponibles == 1
    assert base.libros.filas[3].disponibles == 2
    assert r.prestamos[0].fecha_vencimiento == HOY + timedelta(days=14)  # política de estudiante


def test_atomicidad_si_un_libro_no_tiene_stock_no_se_presta_ninguno(servicio, base):
    servicio.solicitar_prestamos(2, [2])                       # se agota el libro 2
    with pytest.raises(SinEjemplaresDisponibles):
        servicio.solicitar_prestamos(1, [1, 2])                # libro 1 sí hay, libro 2 no
    assert base.libros.filas[1].disponibles == 2               # el libro 1 NO se descontó
    assert servicio.prestamos_de(1) == []


def test_atomicidad_fallo_simulado_revierte_todo(servicio, base):
    with pytest.raises(FalloSimulado):
        servicio.solicitar_prestamos(1, [1, 3], OpcionesDemo(simular_fallo=True))
    assert base.libros.filas[1].disponibles == 2
    assert base.libros.filas[3].disponibles == 3
    assert not base.prestamos.filas and not base.movimientos.filas


def test_limite_de_prestamos_por_politica(servicio):
    with pytest.raises(LimitePrestamosExcedido):
        servicio.solicitar_prestamos(1, [1, 2, 3, 4])          # estudiante: máximo 3


def test_docente_tiene_mas_plazo(servicio):
    r = servicio.solicitar_prestamos(2, [1, 2, 3, 4])          # docente: máximo 5
    assert r.prestamos[0].fecha_vencimiento == HOY + timedelta(days=30)


def test_bibliotecario_no_puede_pedir_prestamos(servicio):
    with pytest.raises(RolSinPoliticaDePrestamo):
        servicio.solicitar_prestamos(3, [1])


def test_devolucion_con_atraso_genera_multa_y_bloquea_nuevos_prestamos(servicio, base, reloj):
    [p] = servicio.solicitar_prestamos(1, [1]).prestamos
    reloj.dia = HOY + timedelta(days=14 + 4)                   # 4 días tarde
    prestamo, multa = servicio.registrar_devolucion(p.id, responsable_id=3)
    assert prestamo.estado is EstadoPrestamo.DEVUELTO
    assert multa.monto == Decimal("2.00")                      # 4 x $0.50
    assert base.libros.filas[1].disponibles == 2
    with pytest.raises(MultasPendientes):
        servicio.solicitar_prestamos(1, [3])
    servicio.pagar_multa(multa.id, usuario_id=1)
    assert servicio.solicitar_prestamos(1, [3]).prestamos


def test_no_se_puede_devolver_dos_veces(servicio):
    [p] = servicio.solicitar_prestamos(1, [1]).prestamos
    servicio.registrar_devolucion(p.id, 3)
    with pytest.raises(PrestamoYaDevuelto):
        servicio.registrar_devolucion(p.id, 3)


def test_solo_el_dueno_paga_su_multa(servicio, reloj):
    [p] = servicio.solicitar_prestamos(1, [1]).prestamos
    reloj.dia = HOY + timedelta(days=20)
    _, multa = servicio.registrar_devolucion(p.id, 3)
    with pytest.raises(PermisoDenegado):
        servicio.pagar_multa(multa.id, usuario_id=2)
