"""[EXC] Jerarquía de excepciones del dominio.

Todas heredan de ErrorBiblioteca. Así la capa web puede atraparlas con un
solo manejador y traducirlas a una respuesta HTTP uniforme
(ver api/manejo_errores.py). El dominio NO conoce los códigos HTTP: solo
describe QUÉ salió mal con un código estable (por ejemplo, "SIN_EJEMPLARES").
"""


class ErrorBiblioteca(Exception):
    """Base de todos los errores esperados del sistema."""

    codigo = "ERROR_BIBLIOTECA"

    def __init__(self, mensaje: str):
        super().__init__(mensaje)
        self.mensaje = mensaje


# ---- Recursos ------------------------------------------------------------
class RecursoNoEncontrado(ErrorBiblioteca):
    codigo = "NO_ENCONTRADO"

    def __init__(self, recurso: str, identificador: object):
        super().__init__(f"{recurso} {identificador} no existe")


# ---- Reglas de negocio ([ACID-C]: protegen la consistencia) ---------------
class ReglaNegocioViolada(ErrorBiblioteca):
    codigo = "REGLA_NEGOCIO"


class SinEjemplaresDisponibles(ReglaNegocioViolada):
    codigo = "SIN_EJEMPLARES"

    def __init__(self, titulo: str):
        super().__init__(f"No quedan ejemplares disponibles de «{titulo}»")


class LimitePrestamosExcedido(ReglaNegocioViolada):
    codigo = "LIMITE_PRESTAMOS"

    def __init__(self, maximo: int, activos: int, solicitados: int):
        super().__init__(
            f"Límite de {maximo} préstamos activos: ya tienes {activos} y pides {solicitados}"
        )


class MultasPendientes(ReglaNegocioViolada):
    codigo = "MULTAS_PENDIENTES"

    def __init__(self, cantidad: int):
        super().__init__(f"Tienes {cantidad} multa(s) sin pagar. Págalas antes de pedir libros")


class LibroYaPrestado(ReglaNegocioViolada):
    codigo = "LIBRO_YA_PRESTADO"

    def __init__(self, titulo: str):
        super().__init__(f"Ya tienes un préstamo activo de «{titulo}»")


class PrestamoYaDevuelto(ReglaNegocioViolada):
    codigo = "PRESTAMO_YA_DEVUELTO"

    def __init__(self, prestamo_id: object):
        super().__init__(f"El préstamo {prestamo_id} ya fue devuelto")


class MultaYaPagada(ReglaNegocioViolada):
    codigo = "MULTA_YA_PAGADA"

    def __init__(self, multa_id: object):
        super().__init__(f"La multa {multa_id} ya fue pagada")


class Duplicado(ReglaNegocioViolada):
    codigo = "DUPLICADO"


class RolSinPoliticaDePrestamo(ReglaNegocioViolada):
    codigo = "ROL_NO_LECTOR"

    def __init__(self, rol: str):
        super().__init__(f"El rol «{rol}» no puede solicitar préstamos")


# ---- Autenticación y autorización [AUTH] ----------------------------------
class CredencialesInvalidas(ErrorBiblioteca):
    codigo = "CREDENCIALES_INVALIDAS"

    def __init__(self):
        # Mensaje genérico a propósito: no revela si el correo existe.
        super().__init__("Correo o contraseña incorrectos")


class TokenInvalido(ErrorBiblioteca):
    codigo = "TOKEN_INVALIDO"


class PermisoDenegado(ErrorBiblioteca):
    codigo = "PERMISO_DENEGADO"


# ---- Infraestructura y demostraciones -------------------------------------
class ServicioNoDisponible(ErrorBiblioteca):
    """La base de datos u otro componente externo no responde."""

    codigo = "SERVICIO_NO_DISPONIBLE"


class FalloSimulado(ErrorBiblioteca):
    """Fallo provocado a propósito para demostrar el rollback (atomicidad)."""

    codigo = "FALLO_SIMULADO"
