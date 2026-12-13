"""Políticas de préstamo por tipo de lector.

[PATRÓN] Strategy (refactoring.guru/es/design-patterns/strategy):
cada tipo de lector tiene su propia "estrategia" con el plazo, el límite de
préstamos y el cálculo de la multa. El servicio de préstamos usa la estrategia
sin saber cuál es.

[PATRÓN] Factory (refactoring.guru/es/design-patterns/factory-method):
FabricaPoliticas decide qué estrategia corresponde a cada rol.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from decimal import ROUND_HALF_UP, Decimal

from .entidades import Rol
from .excepciones import RolSinPoliticaDePrestamo


class PoliticaPrestamo(ABC):
    """Contrato que toda política debe cumplir.

    [SOLID-L] Liskov: cualquier subclase puede reemplazar a esta sin que el
    servicio de préstamos se rompa, porque todas respetan el mismo contrato:
      - plazo_dias y max_prestamos_activos siempre son enteros positivos;
      - calcular_multa(0) devuelve 0 y nunca devuelve montos negativos;
      - ninguna subclase exige precondiciones más fuertes (acepta cualquier
        número de días >= 0) ni lanza excepciones nuevas.
    Las pruebas de tests/test_politicas.py verifican este contrato para TODAS
    las subclases registradas.
    """

    nombre: str = "base"
    plazo_dias: int
    max_prestamos_activos: int
    tarifa_diaria: Decimal
    tope_multa: Decimal

    def calcular_multa(self, dias_atraso: int) -> Decimal:
        """Plantilla común: tarifa por día con un tope. Las subclases pueden
        sobrescribirla, pero sin romper el contrato anterior."""
        if dias_atraso <= 0:
            return Decimal("0.00")
        monto = min(self.tarifa_diaria * dias_atraso, self.tope_multa)
        return monto.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    @abstractmethod
    def descripcion(self) -> str: ...


class PoliticaEstudiante(PoliticaPrestamo):
    nombre = "estudiante"
    plazo_dias = 14
    max_prestamos_activos = 3
    tarifa_diaria = Decimal("0.50")
    tope_multa = Decimal("10.00")

    def descripcion(self) -> str:
        return "14 días, hasta 3 libros, $0.50 por día de atraso (máx. $10)"


class PoliticaDocente(PoliticaPrestamo):
    nombre = "docente"
    plazo_dias = 30
    max_prestamos_activos = 5
    tarifa_diaria = Decimal("0.25")
    tope_multa = Decimal("5.00")

    def calcular_multa(self, dias_atraso: int) -> Decimal:
        # Los docentes tienen 3 días de gracia. Sigue cumpliendo el contrato
        # [SOLID-L]: con 0 días devuelve 0 y nunca es negativo.
        return super().calcular_multa(max(0, dias_atraso - 3))

    def descripcion(self) -> str:
        return "30 días, hasta 5 libros, 3 días de gracia y $0.25 por día (máx. $5)"


class FabricaPoliticas:
    """[SOLID-O] Abierto/Cerrado: para soportar un nuevo tipo de lector
    (por ejemplo, "investigador externo") se crea una nueva subclase de
    PoliticaPrestamo y se registra aquí. El ServicioPrestamos NO se modifica:
    está abierto a extensión y cerrado a modificación."""

    def __init__(self) -> None:
        self._por_rol: dict[Rol, PoliticaPrestamo] = {
            Rol.ESTUDIANTE: PoliticaEstudiante(),
            Rol.DOCENTE: PoliticaDocente(),
        }

    def registrar(self, rol: Rol, politica: PoliticaPrestamo) -> None:
        self._por_rol[rol] = politica

    def para(self, rol: Rol) -> PoliticaPrestamo:
        try:
            return self._por_rol[rol]
        except KeyError:
            raise RolSinPoliticaDePrestamo(rol) from None

    def todas(self) -> list[PoliticaPrestamo]:
        return list(self._por_rol.values())
