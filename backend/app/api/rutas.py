"""Rutas HTTP de la API.

[SOLID-S] Las rutas solo traducen HTTP <-> casos de uso: leen la petición,
llaman al servicio correspondiente y convierten el resultado a JSON. No
contienen reglas de negocio ni SQL.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy import text

from ..aplicacion.servicio_administracion import ServicioAdministracion
from ..aplicacion.servicio_autenticacion import ServicioAutenticacion
from ..aplicacion.servicio_catalogo import ServicioCatalogo
from ..aplicacion.servicio_prestamos import OpcionesDemo, ServicioPrestamos
from ..config import configuracion
from ..dominio.entidades import Prestamo
from ..dominio.excepciones import PermisoDenegado, ServicioNoDisponible
from ..dominio.puertos import DatosToken
from . import esquemas as e
from .dependencias import (
    Contenedor,
    administrador,
    contenedor,
    lector,
    personal,
    servicio_admin,
    servicio_auth,
    servicio_catalogo,
    servicio_prestamos,
    usuario_actual,
)

auth = APIRouter(prefix="/api/auth", tags=["1. Autenticación"])
libros = APIRouter(prefix="/api/libros", tags=["2. Catálogo"])
prestamos = APIRouter(prefix="/api", tags=["3. Préstamos y multas"])
admin = APIRouter(prefix="/api/admin", tags=["4. Administración"])
sistema = APIRouter(prefix="/api", tags=["5. Sistema"])


# ================================================================== [AUTH]
@auth.post("/registro", response_model=e.UsuarioSalida, status_code=201,
           summary="Crear una cuenta de estudiante (público)")
def registrar(datos: e.Registro, s: ServicioAutenticacion = Depends(servicio_auth)):
    return s.registrar(datos.nombre, datos.email, datos.contrasena)


@auth.post("/login", response_model=e.TokenSalida, summary="Iniciar sesión y obtener un JWT (público)")
def login(datos: e.Login, s: ServicioAutenticacion = Depends(servicio_auth)):
    token, usuario = s.iniciar_sesion(datos.email, datos.contrasena)
    return e.TokenSalida(access_token=token.token, expira_en=token.expira_en,
                         usuario=e.UsuarioSalida.model_validate(usuario))


@auth.get("/yo", summary="Datos del usuario autenticado (protegida)")
def quien_soy(u: DatosToken = Depends(usuario_actual)):
    return {"id": u.usuario_id, "nombre": u.nombre, "email": u.email, "rol": u.rol,
            "token_expira_en": u.expira_en}


@auth.post("/logout", status_code=204, summary="Cerrar sesión: revoca el token actual")
def logout(u: DatosToken = Depends(usuario_actual), s: ServicioAutenticacion = Depends(servicio_auth)):
    s.cerrar_sesion(u)


# ================================================================== catálogo
@libros.get("", response_model=list[e.LibroSalida], summary="Buscar libros (requiere sesión)")
def buscar_libros(q: str | None = Query(None, max_length=100), _: DatosToken = Depends(usuario_actual),
                  s: ServicioCatalogo = Depends(servicio_catalogo)):
    return s.buscar(q)


@libros.get("/{libro_id}", response_model=e.LibroSalida, summary="Detalle de un libro")
def obtener_libro(libro_id: int, _: DatosToken = Depends(usuario_actual),
                  s: ServicioCatalogo = Depends(servicio_catalogo)):
    return s.obtener(libro_id)


@libros.post("", response_model=e.LibroSalida, status_code=201,
             summary="Registrar un libro (bibliotecario o admin)")
def registrar_libro(datos: e.LibroNuevo, u: DatosToken = Depends(personal),
                    s: ServicioCatalogo = Depends(servicio_catalogo)):
    return s.registrar_libro(datos.isbn, datos.titulo, datos.autor, datos.anio,
                             datos.ejemplares, u.usuario_id)


@libros.post("/{libro_id}/ejemplares", response_model=e.LibroSalida,
             summary="Agregar ejemplares (bibliotecario o admin)")
def agregar_ejemplares(libro_id: int, datos: e.Ejemplares, u: DatosToken = Depends(personal),
                       s: ServicioCatalogo = Depends(servicio_catalogo)):
    return s.agregar_ejemplares(libro_id, datos.cantidad, u.usuario_id)


# ================================================================== préstamos [ACID]
def _salida_prestamos(lista: list[Prestamo], c: Contenedor) -> list[e.PrestamoSalida]:
    titulos = {l.id: l.titulo for l in c.catalogo.buscar(None)}
    nombres = {u.id: u.nombre for u in c.administracion.usuarios()}
    hoy = c.reloj.hoy()
    return [e.PrestamoSalida.model_validate(p).model_copy(update={
        "titulo": titulos.get(p.libro_id), "lector": nombres.get(p.usuario_id),
        "vencido": ServicioPrestamos.esta_vencido(p, hoy)}) for p in lista]


def _opciones_demo(simular_fallo: bool, sin_bloqueo: bool, pausa: float) -> OpcionesDemo:
    if not configuracion().demos_habilitadas and (simular_fallo or sin_bloqueo or pausa):
        raise PermisoDenegado("Las cabeceras de demostración están desactivadas")
    return OpcionesDemo(simular_fallo=simular_fallo, sin_bloqueo=sin_bloqueo,
                        pausa_segundos=min(max(pausa, 0.0), 5.0))


@prestamos.post("/prestamos", response_model=e.ResultadoPrestamoSalida, status_code=201,
                summary="Pedir prestados uno o varios libros en UNA transacción (estudiante o docente)")
def solicitar_prestamo(
    datos: e.SolicitudPrestamo,
    u: DatosToken = Depends(lector),
    x_demo_simular_fallo: bool = Header(False, description="Demo ACID-A: falla antes del COMMIT"),
    x_demo_sin_bloqueo: bool = Header(False, description="Demo ACID-I: desactiva SELECT FOR UPDATE"),
    x_demo_pausa: float = Header(0.0, description="Demo ACID-I: segundos de espera dentro de la transacción"),
    c: Contenedor = Depends(contenedor),
):
    demo = _opciones_demo(x_demo_simular_fallo, x_demo_sin_bloqueo, x_demo_pausa)
    resultado = c.prestamos.solicitar_prestamos(u.usuario_id, datos.libro_ids, demo)
    return e.ResultadoPrestamoSalida(
        mensaje=f"Préstamo confirmado: {', '.join(resultado.titulos)}",
        prestamos=_salida_prestamos(resultado.prestamos, c))


@prestamos.get("/prestamos/mios", response_model=list[e.PrestamoSalida],
               summary="Mis préstamos (estudiante o docente)")
def mis_prestamos(u: DatosToken = Depends(lector), c: Contenedor = Depends(contenedor)):
    return _salida_prestamos(c.prestamos.prestamos_de(u.usuario_id), c)


@prestamos.get("/prestamos", response_model=list[e.PrestamoSalida],
               summary="Todos los préstamos (bibliotecario o admin)")
def todos_los_prestamos(activos: bool = False, _: DatosToken = Depends(personal),
                        c: Contenedor = Depends(contenedor)):
    return _salida_prestamos(c.prestamos.todos_los_prestamos(activos), c)


@prestamos.post("/prestamos/{prestamo_id}/devolucion", response_model=e.DevolucionSalida,
                summary="Registrar la devolución y generar la multa si hay atraso (bibliotecario o admin)")
def devolver(prestamo_id: int, u: DatosToken = Depends(personal), c: Contenedor = Depends(contenedor)):
    prestamo, multa = c.prestamos.registrar_devolucion(prestamo_id, u.usuario_id)
    return e.DevolucionSalida(prestamo=_salida_prestamos([prestamo], c)[0],
                              multa=e.MultaSalida.model_validate(multa) if multa else None)


@prestamos.get("/multas/mias", response_model=list[e.MultaSalida], summary="Mis multas")
def mis_multas(u: DatosToken = Depends(lector), s: ServicioPrestamos = Depends(servicio_prestamos)):
    return s.multas_de(u.usuario_id)


@prestamos.post("/multas/{multa_id}/pago", response_model=e.MultaSalida, summary="Pagar una multa propia")
def pagar_multa(multa_id: int, u: DatosToken = Depends(lector),
                s: ServicioPrestamos = Depends(servicio_prestamos)):
    return s.pagar_multa(multa_id, u.usuario_id)


@prestamos.get("/politicas", response_model=list[e.PoliticaSalida],
               summary="Políticas de préstamo por tipo de lector (público)")
def politicas(c: Contenedor = Depends(contenedor)):
    return [e.PoliticaSalida(rol=p.nombre, plazo_dias=p.plazo_dias,
                             max_prestamos_activos=p.max_prestamos_activos,
                             descripcion=p.descripcion()) for p in c.politicas.todas()]


# ================================================================== admin
@admin.get("/resumen", response_model=e.ResumenSalida, summary="Indicadores generales (admin)")
def resumen(_: DatosToken = Depends(administrador), s: ServicioAdministracion = Depends(servicio_admin)):
    return s.resumen()


@admin.get("/auditoria", response_model=list[e.MovimientoSalida], summary="Últimos movimientos (admin)")
def auditoria(limite: int = Query(50, ge=1, le=500), _: DatosToken = Depends(administrador),
              s: ServicioAdministracion = Depends(servicio_admin)):
    return s.auditoria(limite)


@admin.get("/usuarios", response_model=list[e.UsuarioSalida], summary="Usuarios registrados (admin)")
def usuarios(_: DatosToken = Depends(administrador), s: ServicioAdministracion = Depends(servicio_admin)):
    return s.usuarios()


# ================================================================== sistema
@sistema.get("/salud", summary="Estado del servicio y de la base de datos (público)")
def salud(c: Contenedor = Depends(contenedor)):
    try:
        with c.fabrica_uow.motor.connect() as conexion:
            conexion.execute(text("SELECT 1"))
    except Exception as error:
        raise ServicioNoDisponible("La base de datos no responde") from error
    return {"estado": "ok", "base_de_datos": "ok"}
