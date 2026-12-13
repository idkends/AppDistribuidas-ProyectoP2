"""[AUTH] Pruebas del registro, login y JWT (sin base de datos)."""
import pytest

from app.aplicacion.servicio_autenticacion import ServicioAutenticacion
from app.dominio.excepciones import CredencialesInvalidas, Duplicado, ReglaNegocioViolada, TokenInvalido
from app.infraestructura.seguridad import ServicioJWT

from .fakes import BaseEnMemoria, HasherFalso, UnidadDeTrabajoFalsa

SECRETO = "s" * 40


@pytest.fixture
def piezas():
    base = BaseEnMemoria()
    uow = lambda: UnidadDeTrabajoFalsa(base)  # noqa: E731
    jwt = ServicioJWT(SECRETO, 5, "pruebas", uow)
    return ServicioAutenticacion(uow, HasherFalso(), jwt), jwt


def test_registro_login_y_verificacion(piezas):
    auth, jwt = piezas
    auth.registrar("Ana Torres", "Ana@T.test", "Segura123")
    token, usuario = auth.iniciar_sesion("ana@t.test", "Segura123")
    datos = jwt.verificar(token.token)
    assert datos.email == "ana@t.test" and datos.usuario_id == usuario.id


def test_credenciales_incorrectas(piezas):
    auth, _ = piezas
    auth.registrar("Ana Torres", "ana@t.test", "Segura123")
    with pytest.raises(CredencialesInvalidas):
        auth.iniciar_sesion("ana@t.test", "otra-clave1")
    with pytest.raises(CredencialesInvalidas):
        auth.iniciar_sesion("nadie@t.test", "Segura123")


def test_correo_duplicado_y_contrasena_debil(piezas):
    auth, _ = piezas
    auth.registrar("Ana Torres", "ana@t.test", "Segura123")
    with pytest.raises(Duplicado):
        auth.registrar("Otra", "ana@t.test", "Segura123")
    with pytest.raises(ReglaNegocioViolada):
        auth.registrar("Bruno", "bruno@t.test", "corta")


def test_token_alterado_o_revocado_es_rechazado(piezas):
    auth, jwt = piezas
    auth.registrar("Ana Torres", "ana@t.test", "Segura123")
    token, _ = auth.iniciar_sesion("ana@t.test", "Segura123")
    with pytest.raises(TokenInvalido):
        jwt.verificar(token.token[:-3] + "abc")
    auth.cerrar_sesion(jwt.verificar(token.token))
    with pytest.raises(TokenInvalido):
        jwt.verificar(token.token)
