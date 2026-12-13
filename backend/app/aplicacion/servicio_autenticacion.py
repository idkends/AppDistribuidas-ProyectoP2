"""[AUTH] Casos de uso de autenticación: registro, inicio y cierre de sesión."""
from __future__ import annotations

import logging
import re

from ..dominio.entidades import Movimiento, Rol, Usuario
from ..dominio.excepciones import CredencialesInvalidas, Duplicado, ReglaNegocioViolada
from ..dominio.puertos import (
    DatosToken,
    EmisorTokens,
    FabricaUnidadDeTrabajo,
    HasherContrasenas,
    TokenEmitido,
)
from . import telemetria

log = logging.getLogger("biblioteca.auth")
_PATRON_CONTRASENA = re.compile(r"^(?=.*[A-Za-z])(?=.*\d).{8,}$")


class ServicioAutenticacion:
    """[SOLID-S] Solo gestiona la identidad del usuario (registro y sesión).

    [SOLID-I] [SOLID-D] Depende de EmisorTokens (solo necesita EMITIR) y de
    HasherContrasenas, no de PyJWT ni de bcrypt directamente. Si mañana se
    cambia bcrypt por Argon2, este archivo no se toca.
    """

    def __init__(self, fabrica_uow: FabricaUnidadDeTrabajo, hasher: HasherContrasenas,
                 emisor: EmisorTokens):
        self._uow = fabrica_uow
        self._hasher = hasher
        self._emisor = emisor
        # Hash de una contraseña inexistente, calculado una sola vez (ver iniciar_sesion).
        self._hash_ficticio = hasher.hashear("contrasena-ficticia-123")

    def registrar(self, nombre: str, email: str, contrasena: str,
                  rol: Rol = Rol.ESTUDIANTE) -> Usuario:
        if not _PATRON_CONTRASENA.match(contrasena):
            raise ReglaNegocioViolada("La contraseña debe tener al menos 8 caracteres, letras y números")
        email = email.strip().lower()
        with self._uow() as uow:
            if uow.usuarios.por_email(email):
                raise Duplicado(f"Ya existe una cuenta con el correo {email}")
            # La contraseña NUNCA se guarda en texto plano: solo su hash bcrypt.
            usuario = Usuario(nombre=nombre.strip(), email=email,
                              hash_contrasena=self._hasher.hashear(contrasena), rol=rol)
            uow.usuarios.agregar(usuario)
            uow.enviar_cambios()  # para obtener el id generado por PostgreSQL
            uow.movimientos.registrar(Movimiento(
                tipo="REGISTRO", usuario_id=usuario.id, detalle=f"Nueva cuenta {email} ({rol.value})"))
            uow.confirmar()
        log.info("Usuario registrado", extra={"usuario": email, "rol": rol.value})
        return usuario

    def iniciar_sesion(self, email: str, contrasena: str) -> tuple[TokenEmitido, Usuario]:
        email = email.strip().lower()
        with telemetria.tracer.start_as_current_span("auth.iniciar_sesion"):
            with self._uow() as uow:
                usuario = uow.usuarios.por_email(email)
            # Se verifica el hash aunque el usuario no exista (con un hash
            # ficticio) para no revelar por el tiempo de respuesta qué
            # correos están registrados.
            hash_guardado = usuario.hash_contrasena if usuario else self._hash_ficticio
            valida = self._hasher.verificar(contrasena, hash_guardado)
            if not usuario or not valida or not usuario.activo:
                telemetria.intentos_login.add(1, {"resultado": "fallido"})
                log.warning("Inicio de sesión rechazado", extra={"usuario": email})
                raise CredencialesInvalidas()

            token = self._emisor.emitir(usuario)
        telemetria.intentos_login.add(1, {"resultado": "exitoso"})
        log.info("Inicio de sesión exitoso", extra={"usuario": email, "rol": usuario.rol.value})
        return token, usuario

    def cerrar_sesion(self, datos: DatosToken) -> None:
        """Los JWT no se pueden "borrar": se guarda su identificador (jti) en una
        lista de revocados hasta que expire. La API rechaza los tokens revocados."""
        with self._uow() as uow:
            uow.tokens_revocados.revocar(datos.jti, datos.expira_en)
            uow.movimientos.registrar(Movimiento(
                tipo="LOGOUT", usuario_id=datos.usuario_id, detalle=f"Cierre de sesión de {datos.email}"))
            uow.confirmar()
        log.info("Sesión cerrada (token revocado)", extra={"usuario": datos.email})
