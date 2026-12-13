"""Casos de uso de préstamos, devoluciones y multas.

Aquí está el núcleo transaccional del proyecto [ACID]. Cada método público es
UNA transacción: o se aplican todos sus cambios o ninguno.
"""
from __future__ import annotations

import logging
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import timedelta

from ..dominio.entidades import EstadoPrestamo, Movimiento, Multa, Prestamo
from ..dominio.excepciones import (
    FalloSimulado,
    LibroYaPrestado,
    LimitePrestamosExcedido,
    MultasPendientes,
    PermisoDenegado,
    RecursoNoEncontrado,
    ReglaNegocioViolada,
)
from ..dominio.politicas import FabricaPoliticas
from ..dominio.puertos import FabricaUnidadDeTrabajo, Reloj, UnidadDeTrabajo
from . import telemetria

log = logging.getLogger("biblioteca.prestamos")


@dataclass
class OpcionesDemo:
    """Opciones SOLO para demostrar ACID en la exposición (ver api/rutas_prestamos.py).

    - simular_fallo: lanza un error DESPUÉS de escribir en la BD y ANTES del
      commit, para mostrar el rollback. [ACID-A]
    - sin_bloqueo: lee los libros sin SELECT ... FOR UPDATE, para mostrar qué
      pasaría sin aislamiento (se presta más de lo que hay). [ACID-I]
    - pausa_segundos: alarga la transacción para que la carrera sea visible.
    """

    simular_fallo: bool = False
    sin_bloqueo: bool = False
    pausa_segundos: float = 0.0


@dataclass
class ResultadoPrestamo:
    prestamos: list[Prestamo] = field(default_factory=list)
    titulos: list[str] = field(default_factory=list)


class ServicioPrestamos:
    """[SOLID-S] Responsabilidad única: coordinar las reglas de préstamo,
    devolución y multas. No sabe de HTTP (eso es api/), ni de SQL
    (eso es infraestructura/), ni de cómo se calcula cada multa (eso es la
    política). Solo cambia si cambian las reglas de préstamo.

    [SOLID-D] Recibe sus dependencias por el constructor y todas son
    abstracciones: una fábrica de Unidades de Trabajo, la fábrica de políticas
    y un reloj. No importa SQLAlchemy en ningún lugar.
    """

    def __init__(self, fabrica_uow: FabricaUnidadDeTrabajo, politicas: FabricaPoliticas,
                 reloj: Reloj):
        self._uow = fabrica_uow
        self._politicas = politicas
        self._reloj = reloj

    # ------------------------------------------------------------------ util
    @contextmanager
    def _transaccion(self, operacion: str):
        """Abre la Unidad de Trabajo y deja constancia (logs, métricas y traza)
        de si terminó en COMMIT o en ROLLBACK. [OBS] [ACID-A]"""
        inicio = time.perf_counter()
        with telemetria.tracer.start_as_current_span(f"transaccion.{operacion}") as span:
            try:
                with self._uow() as uow:          # BEGIN
                    yield uow
            except Exception as e:
                # La Unidad de Trabajo ya ejecutó ROLLBACK al salir del "with".
                span.set_attribute("transaccion.resultado", "rollback")
                telemetria.transacciones.add(1, {"operacion": operacion, "resultado": "rollback"})
                log.warning("Transacción %s revertida (ROLLBACK): %s", operacion, e,
                            extra={"operacion": operacion, "resultado": "rollback",
                                   "error": type(e).__name__})
                raise
            else:
                span.set_attribute("transaccion.resultado", "commit")
                telemetria.transacciones.add(1, {"operacion": operacion, "resultado": "commit"})
            finally:
                telemetria.duracion_transaccion.record(
                    (time.perf_counter() - inicio) * 1000, {"operacion": operacion})

    # ------------------------------------------------------------------ préstamo
    def solicitar_prestamos(self, usuario_id: int, libro_ids: list[int],
                            demo: OpcionesDemo | None = None) -> ResultadoPrestamo:
        """Presta VARIOS libros en una sola transacción.

        [ACID-A] Atomicidad: si UNO de los libros no se puede prestar (sin
        ejemplares, límite superado, fallo simulado...), no se presta NINGUNO.
        El estudiante nunca queda con la mitad de su pedido registrada.
        """
        demo = demo or OpcionesDemo()
        ids = sorted(set(libro_ids))
        if not ids:
            raise ReglaNegocioViolada("Debes elegir al menos un libro")

        with self._transaccion("prestamo") as uow:
            usuario = uow.usuarios.obtener(usuario_id)
            if usuario is None:
                raise RecursoNoEncontrado("Usuario", usuario_id)

            # [SOLID-O] [SOLID-L] El servicio pide "la política del rol" y la usa
            # igual, sea de estudiante, docente o cualquier política futura.
            politica = self._politicas.para(usuario.rol)
            self._validar_lector(uow, usuario_id, ids, politica.max_prestamos_activos)

            # [ACID-I] Aislamiento: SELECT ... FOR UPDATE bloquea las filas de
            # estos libros hasta el COMMIT/ROLLBACK. Si otra persona intenta
            # prestar el mismo libro al mismo tiempo, su transacción ESPERA y
            # luego ve el stock ya actualizado. Se bloquean en orden de id para
            # evitar interbloqueos (deadlocks).
            libros = uow.libros.obtener_para_actualizar(ids, bloquear=not demo.sin_bloqueo)
            encontrados = {libro.id for libro in libros}
            faltantes = [i for i in ids if i not in encontrados]
            if faltantes:
                raise RecursoNoEncontrado("Libro", faltantes[0])

            if demo.pausa_segundos:
                time.sleep(demo.pausa_segundos)   # ventana de carrera visible (solo demo)

            hoy = self._reloj.hoy()
            resultado = ResultadoPrestamo()
            for libro in libros:
                libro.prestar_ejemplar()          # [ACID-C] nunca baja de 0
                prestamo = Prestamo(
                    usuario_id=usuario_id, libro_id=libro.id, fecha_prestamo=hoy,
                    fecha_vencimiento=hoy + timedelta(days=politica.plazo_dias))
                uow.prestamos.agregar(prestamo)
                resultado.prestamos.append(prestamo)
                resultado.titulos.append(libro.titulo)

            uow.movimientos.registrar(Movimiento(
                tipo="PRESTAMO", usuario_id=usuario_id,
                detalle=f"{usuario.email} pidió {len(libros)} libro(s): {', '.join(resultado.titulos)}"))

            # Se envían los UPDATE/INSERT a PostgreSQL (aún sin confirmar).
            uow.enviar_cambios()
            if demo.simular_fallo:
                # [ACID-A] Los cambios YA están en la base de datos dentro de la
                # transacción, pero como fallamos antes del COMMIT, PostgreSQL
                # los descarta todos con ROLLBACK.
                raise FalloSimulado("Fallo simulado después de escribir y antes del COMMIT")

            uow.confirmar()                       # COMMIT [ACID-D]

        telemetria.prestamos_creados.add(len(resultado.prestamos), {"rol": usuario.rol.value})
        log.info("Préstamo confirmado", extra={
            "usuario": usuario.email, "libros": ids, "cantidad": len(ids)})
        return resultado

    def _validar_lector(self, uow: UnidadDeTrabajo, usuario_id: int, ids: list[int],
                        maximo: int) -> None:
        """[ACID-C] Reglas de negocio que deben cumplirse ANTES de escribir."""
        pendientes = uow.multas.pendientes_de_usuario(usuario_id)
        if pendientes:
            raise MultasPendientes(len(pendientes))
        activos = uow.prestamos.activos_de_usuario(usuario_id)
        if len(activos) + len(ids) > maximo:
            raise LimitePrestamosExcedido(maximo, len(activos), len(ids))
        repetidos = {p.libro_id for p in activos}.intersection(ids)
        if repetidos:
            libro = uow.libros.obtener(next(iter(repetidos)))
            raise LibroYaPrestado(libro.titulo if libro else str(repetidos))

    # ------------------------------------------------------------------ devolución
    def registrar_devolucion(self, prestamo_id: int, responsable_id: int) -> tuple[Prestamo, Multa | None]:
        """Devuelve el libro y, si hay atraso, genera la multa.

        [ACID-A] Tres escrituras en una sola transacción: el préstamo pasa a
        "devuelto", el libro recupera un ejemplar y (si aplica) se crea la multa.
        """
        with self._transaccion("devolucion") as uow:
            prestamo = uow.prestamos.obtener_para_actualizar(prestamo_id)
            if prestamo is None:
                raise RecursoNoEncontrado("Préstamo", prestamo_id)
            usuario = uow.usuarios.obtener(prestamo.usuario_id)
            [libro] = uow.libros.obtener_para_actualizar([prestamo.libro_id])

            dias_atraso = prestamo.registrar_devolucion(self._reloj.hoy())
            libro.recibir_ejemplar()

            multa = None
            monto = self._politicas.para(usuario.rol).calcular_multa(dias_atraso)
            if monto > 0:
                multa = Multa(prestamo_id=prestamo.id, usuario_id=usuario.id,
                              monto=monto, dias_atraso=dias_atraso)
                uow.multas.agregar(multa)

            uow.movimientos.registrar(Movimiento(
                tipo="DEVOLUCION", usuario_id=responsable_id,
                detalle=f"Devolución de «{libro.titulo}» de {usuario.email}"
                        + (f" con {dias_atraso} día(s) de atraso: multa ${monto}" if multa else "")))
            uow.confirmar()

        if multa:
            telemetria.multas_generadas.add(float(multa.monto), {"rol": usuario.rol.value})
            log.warning("Devolución con atraso: multa generada", extra={
                "prestamo_id": prestamo_id, "usuario": usuario.email,
                "dias_atraso": dias_atraso, "monto": float(multa.monto)})
        else:
            log.info("Devolución registrada", extra={"prestamo_id": prestamo_id})
        return prestamo, multa

    # ------------------------------------------------------------------ multas
    def pagar_multa(self, multa_id: int, usuario_id: int) -> Multa:
        with self._transaccion("pago_multa") as uow:
            multa = uow.multas.obtener_para_actualizar(multa_id)
            if multa is None:
                raise RecursoNoEncontrado("Multa", multa_id)
            if multa.usuario_id != usuario_id:
                raise PermisoDenegado("Solo puedes pagar tus propias multas")
            multa.pagar()
            uow.movimientos.registrar(Movimiento(
                tipo="PAGO_MULTA", usuario_id=usuario_id,
                detalle=f"Pago de la multa {multa_id} por ${multa.monto}"))
            uow.confirmar()
        log.info("Multa pagada", extra={"multa_id": multa_id, "monto": float(multa.monto)})
        return multa

    # ------------------------------------------------------------------ consultas
    def prestamos_de(self, usuario_id: int) -> list[Prestamo]:
        with self._uow() as uow:
            return uow.prestamos.de_usuario(usuario_id)

    def multas_de(self, usuario_id: int) -> list[Multa]:
        with self._uow() as uow:
            return uow.multas.de_usuario(usuario_id)

    def todos_los_prestamos(self, solo_activos: bool = False) -> list[Prestamo]:
        with self._uow() as uow:
            return uow.prestamos.listar(solo_activos)

    @staticmethod
    def esta_vencido(prestamo: Prestamo, hoy) -> bool:
        return prestamo.estado is EstadoPrestamo.ACTIVO and prestamo.fecha_vencimiento < hoy
