"""Consultas para el panel de administración."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from ..dominio.entidades import EstadoPrestamo, Movimiento, Usuario
from ..dominio.puertos import FabricaUnidadDeTrabajo, Reloj


@dataclass
class Resumen:
    titulos: int
    ejemplares: int
    disponibles: int
    prestamos_activos: int
    prestamos_vencidos: int
    multas_pendientes: int
    monto_multas_pendientes: Decimal
    usuarios: int


class ServicioAdministracion:
    """[SOLID-S] Solo lectura de indicadores y auditoría para el administrador."""

    def __init__(self, fabrica_uow: FabricaUnidadDeTrabajo, reloj: Reloj):
        self._uow = fabrica_uow
        self._reloj = reloj

    def resumen(self) -> Resumen:
        hoy = self._reloj.hoy()
        with self._uow() as uow:
            libros = uow.libros.buscar(None)
            activos = uow.prestamos.listar(solo_activos=True)
            usuarios = uow.usuarios.listar()
            pendientes = [m for u in usuarios for m in uow.multas.pendientes_de_usuario(u.id)]
        return Resumen(
            titulos=len(libros),
            ejemplares=sum(l.ejemplares_total for l in libros),
            disponibles=sum(l.disponibles for l in libros),
            prestamos_activos=len(activos),
            prestamos_vencidos=sum(1 for p in activos
                                   if p.estado is EstadoPrestamo.ACTIVO and p.fecha_vencimiento < hoy),
            multas_pendientes=len(pendientes),
            monto_multas_pendientes=sum((m.monto for m in pendientes), Decimal("0.00")),
            usuarios=len(usuarios),
        )

    def auditoria(self, limite: int = 50) -> list[Movimiento]:
        with self._uow() as uow:
            return uow.movimientos.recientes(limite)

    def usuarios(self) -> list[Usuario]:
        with self._uow() as uow:
            return uow.usuarios.listar()
