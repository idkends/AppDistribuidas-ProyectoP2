"""[AUTH] Implementaciones concretas de seguridad: bcrypt y JWT."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from ..dominio.entidades import Rol, Usuario
from ..dominio.excepciones import TokenInvalido
from ..dominio.puertos import DatosToken, FabricaUnidadDeTrabajo, TokenEmitido


class HasherBcrypt:
    """Guarda las contraseñas como hash bcrypt (con sal aleatoria y costo 12).
    Aunque alguien robe la base de datos, no obtiene las contraseñas."""

    def __init__(self, costo: int = 12):
        self._costo = costo

    def hashear(self, contrasena: str) -> str:
        return bcrypt.hashpw(contrasena.encode(), bcrypt.gensalt(self._costo)).decode()

    def verificar(self, contrasena: str, hash_guardado: str) -> bool:
        return bcrypt.checkpw(contrasena.encode(), hash_guardado.encode())


class ServicioJWT:
    """Emite y verifica JSON Web Tokens firmados con HS256.

    [SOLID-I] Esta clase implementa DOS puertos separados (EmisorTokens y
    VerificadorTokens). Cada cliente recibe solo el que necesita: el login
    usa emitir(); la protección de rutas usa verificar().
    """

    ALGORITMO = "HS256"

    def __init__(self, secreto: str, minutos_validez: int, emisor: str,
                 fabrica_uow: FabricaUnidadDeTrabajo):
        if len(secreto) < 32:
            raise ValueError("El secreto JWT debe tener al menos 32 caracteres")
        self._secreto = secreto
        self._validez = timedelta(minutes=minutos_validez)
        self._emisor = emisor
        self._uow = fabrica_uow

    def emitir(self, usuario: Usuario) -> TokenEmitido:
        ahora = datetime.now(timezone.utc)
        expira = ahora + self._validez
        claims = {
            "sub": str(usuario.id),          # a quién pertenece el token
            "email": usuario.email,
            "nombre": usuario.nombre,
            "rol": usuario.rol.value,        # se usa para autorizar por rol
            "iss": self._emisor,             # quién lo emitió
            "iat": ahora,                    # cuándo se emitió
            "exp": expira,                   # cuándo deja de ser válido
            "jti": uuid.uuid4().hex,         # id único (permite revocarlo al cerrar sesión)
        }
        return TokenEmitido(jwt.encode(claims, self._secreto, algorithm=self.ALGORITMO), expira)

    def verificar(self, token: str) -> DatosToken:
        try:
            # Verifica firma, expiración (exp) y emisor (iss). Si alguien cambia
            # un solo carácter del token (por ejemplo, su rol), la firma no coincide.
            claims = jwt.decode(token, self._secreto, algorithms=[self.ALGORITMO],
                                issuer=self._emisor,
                                options={"require": ["sub", "exp", "iat", "jti", "rol"]})
        except jwt.ExpiredSignatureError:
            raise TokenInvalido("El token expiró. Inicia sesión de nuevo") from None
        except jwt.InvalidTokenError:
            raise TokenInvalido("Token inválido") from None

        with self._uow() as uow:
            if uow.tokens_revocados.esta_revocado(claims["jti"]):
                raise TokenInvalido("La sesión fue cerrada. Inicia sesión de nuevo")

        return DatosToken(usuario_id=int(claims["sub"]), email=claims["email"],
                          nombre=claims["nombre"], rol=Rol(claims["rol"]), jti=claims["jti"],
                          expira_en=datetime.fromtimestamp(claims["exp"], timezone.utc))


class RelojSistema:
    def hoy(self):
        return datetime.now(timezone.utc).date()
