"""Raíz de composición: aquí se "arma" la aplicación.

[SOLID-D] Este es el ÚNICO lugar donde se eligen las implementaciones
concretas (PostgreSQL, bcrypt, JWT, reloj del sistema) y se inyectan en los
servicios, que solo conocen las abstracciones de dominio/puertos.py.
Para cambiar de base de datos o de algoritmo de hash, se cambia este archivo
y la infraestructura; los servicios y el dominio no se tocan.
"""
from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from ..aplicacion.servicio_administracion import ServicioAdministracion
from ..aplicacion.servicio_autenticacion import ServicioAutenticacion
from ..aplicacion.servicio_catalogo import ServicioCatalogo
from ..aplicacion.servicio_prestamos import ServicioPrestamos
from ..config import Configuracion
from ..dominio.entidades import Rol
from ..dominio.excepciones import PermisoDenegado, TokenInvalido
from ..dominio.politicas import FabricaPoliticas
from ..dominio.puertos import DatosToken, VerificadorTokens
from ..infraestructura.seguridad import HasherBcrypt, RelojSistema, ServicioJWT
from ..infraestructura.unidad_de_trabajo import FabricaUnidadDeTrabajoSQL


@dataclass
class Contenedor:
    fabrica_uow: FabricaUnidadDeTrabajoSQL
    hasher: HasherBcrypt
    reloj: RelojSistema
    politicas: FabricaPoliticas
    verificador: VerificadorTokens
    autenticacion: ServicioAutenticacion
    catalogo: ServicioCatalogo
    prestamos: ServicioPrestamos
    administracion: ServicioAdministracion


def construir_contenedor(cfg: Configuracion) -> Contenedor:
    fabrica_uow = FabricaUnidadDeTrabajoSQL(cfg.database_url)
    hasher = HasherBcrypt()
    reloj = RelojSistema()
    politicas = FabricaPoliticas()
    jwt_servicio = ServicioJWT(cfg.jwt_secreto, cfg.jwt_minutos_validez, cfg.jwt_emisor, fabrica_uow)
    return Contenedor(
        fabrica_uow=fabrica_uow, hasher=hasher, reloj=reloj, politicas=politicas,
        verificador=jwt_servicio,                                   # [SOLID-I] solo verifica
        autenticacion=ServicioAutenticacion(fabrica_uow, hasher, jwt_servicio),  # solo emite
        catalogo=ServicioCatalogo(fabrica_uow),
        prestamos=ServicioPrestamos(fabrica_uow, politicas, reloj),
        administracion=ServicioAdministracion(fabrica_uow, reloj),
    )


def contenedor(request: Request) -> Contenedor:
    return request.app.state.contenedor


# Atajos para inyectar cada servicio en las rutas con Depends(...)
def servicio_auth(c: Contenedor = Depends(contenedor)) -> ServicioAutenticacion:
    return c.autenticacion


def servicio_catalogo(c: Contenedor = Depends(contenedor)) -> ServicioCatalogo:
    return c.catalogo


def servicio_prestamos(c: Contenedor = Depends(contenedor)) -> ServicioPrestamos:
    return c.prestamos


def servicio_admin(c: Contenedor = Depends(contenedor)) -> ServicioAdministracion:
    return c.administracion


# ------------------------------------------------------------------ [AUTH]
_esquema_bearer = HTTPBearer(auto_error=False, description="Token JWT obtenido en /api/auth/login")


def usuario_actual(credenciales: HTTPAuthorizationCredentials | None = Depends(_esquema_bearer),
                   c: Contenedor = Depends(contenedor)) -> DatosToken:
    """Protege una ruta: exige la cabecera "Authorization: Bearer <token>" con un
    JWT válido (firma, expiración, emisor y no revocado). Si falta o es
    inválido, se lanza TokenInvalido -> HTTP 401."""
    if credenciales is None:
        raise TokenInvalido("Debes iniciar sesión: falta la cabecera Authorization: Bearer <token>")
    return c.verificador.verificar(credenciales.credentials)


def requiere_rol(*roles: Rol):
    """Autorización por rol: además de estar autenticado, el usuario debe tener
    uno de los roles indicados. Si no, PermisoDenegado -> HTTP 403."""

    def verificar(usuario: DatosToken = Depends(usuario_actual)) -> DatosToken:
        if usuario.rol not in roles:
            raise PermisoDenegado(
                f"Esta operación requiere el rol: {', '.join(r.value for r in roles)}")
        return usuario

    return verificar


lector = requiere_rol(Rol.ESTUDIANTE, Rol.DOCENTE)
personal = requiere_rol(Rol.BIBLIOTECARIO, Rol.ADMIN)
administrador = requiere_rol(Rol.ADMIN)
