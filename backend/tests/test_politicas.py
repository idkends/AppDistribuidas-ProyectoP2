"""[SOLID-L] Prueba de contrato: TODAS las políticas registradas deben poder
sustituir a la clase base PoliticaPrestamo sin romper sus garantías."""
from decimal import Decimal

import pytest

from app.dominio.entidades import Rol
from app.dominio.politicas import FabricaPoliticas, PoliticaDocente, PoliticaEstudiante, PoliticaPrestamo

TODAS = FabricaPoliticas().todas()


@pytest.mark.parametrize("politica", TODAS, ids=lambda p: p.nombre)
def test_contrato_de_politica(politica: PoliticaPrestamo):
    assert isinstance(politica, PoliticaPrestamo)
    assert politica.plazo_dias > 0 and politica.max_prestamos_activos > 0
    assert politica.calcular_multa(0) == Decimal("0.00")
    for dias in range(0, 200, 7):
        assert politica.calcular_multa(dias) >= 0
        assert politica.calcular_multa(dias) <= politica.tope_multa


def test_multas_por_politica():
    assert PoliticaEstudiante().calcular_multa(3) == Decimal("1.50")
    assert PoliticaEstudiante().calcular_multa(100) == Decimal("10.00")   # tope
    assert PoliticaDocente().calcular_multa(3) == Decimal("0.00")         # días de gracia
    assert PoliticaDocente().calcular_multa(7) == Decimal("1.00")


def test_abierto_cerrado_nueva_politica_sin_modificar_el_servicio():
    """[SOLID-O] Se agrega un tipo de lector nuevo solo registrándolo."""

    class PoliticaVisitante(PoliticaPrestamo):
        nombre, plazo_dias, max_prestamos_activos = "visitante", 7, 1
        tarifa_diaria, tope_multa = Decimal("1.00"), Decimal("20.00")

        def descripcion(self):
            return "7 días, 1 libro"

    fabrica = FabricaPoliticas()
    fabrica.registrar(Rol.ADMIN, PoliticaVisitante())
    assert fabrica.para(Rol.ADMIN).plazo_dias == 7
