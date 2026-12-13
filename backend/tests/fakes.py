"""Implementaciones EN MEMORIA de los puertos, para las pruebas unitarias.

[SOLID-L] Estas clases sustituyen a los repositorios de PostgreSQL y a la
Unidad de Trabajo SQL sin que los servicios noten la diferencia: cumplen el
mismo contrato (mismos métodos y el mismo comportamiento de commit/rollback).
[SOLID-D] Esto solo es posible porque los servicios dependen de abstracciones.
"""
from __future__ import annotations

import copy
from datetime import date

from app.dominio.entidades import EstadoPrestamo


class _Tabla:
    def __init__(self):
        self.filas: dict[int, object] = {}
        self._sig = 1

    def agregar(self, obj):
        if obj.id is None:
            obj.id = self._sig
            self._sig += 1
        self.filas[obj.id] = obj


class BaseEnMemoria:
    """Estado compartido (la "base de datos" en memoria)."""

    def __init__(self):
        self.libros, self.usuarios = _Tabla(), _Tabla()
        self.prestamos, self.multas, self.movimientos = _Tabla(), _Tabla(), _Tabla()
        self.revocados: dict[str, object] = {}


class UnidadDeTrabajoFalsa:
    """Trabaja sobre una COPIA del estado; solo al confirmar() la copia
    reemplaza al original. Así se reproduce la atomicidad del COMMIT/ROLLBACK."""

    def __init__(self, base: BaseEnMemoria):
        self._base = base

    def __enter__(self):
        self._copia = copy.deepcopy(self._base)
        c = self._copia
        self.libros = _RepoLibros(c)
        self.usuarios = _RepoUsuarios(c)
        self.prestamos = _RepoPrestamos(c)
        self.multas = _RepoMultas(c)
        self.movimientos = _RepoMovimientos(c)
        self.tokens_revocados = _RepoRevocados(c)
        return self

    def __exit__(self, *exc):
        return None  # sin confirmar() la copia se descarta = ROLLBACK

    def enviar_cambios(self):
        pass

    def confirmar(self):
        self._base.__dict__.update(self._copia.__dict__)

    def revertir(self):
        pass


class _Repo:
    def __init__(self, base: BaseEnMemoria):
        self._b = base


class _RepoLibros(_Repo):
    def obtener(self, i):
        return self._b.libros.filas.get(i)

    def buscar(self, texto):
        return sorted(self._b.libros.filas.values(), key=lambda l: l.titulo)

    def agregar(self, libro):
        self._b.libros.agregar(libro)

    def existe_isbn(self, isbn):
        return any(l.isbn == isbn for l in self._b.libros.filas.values())

    def obtener_para_actualizar(self, ids, bloquear=True):
        return [self._b.libros.filas[i] for i in sorted(ids) if i in self._b.libros.filas]


class _RepoUsuarios(_Repo):
    def obtener(self, i):
        return self._b.usuarios.filas.get(i)

    def por_email(self, email):
        return next((u for u in self._b.usuarios.filas.values() if u.email == email), None)

    def agregar(self, u):
        self._b.usuarios.agregar(u)

    def listar(self):
        return list(self._b.usuarios.filas.values())


class _RepoPrestamos(_Repo):
    def agregar(self, p):
        self._b.prestamos.agregar(p)

    def obtener_para_actualizar(self, i):
        return self._b.prestamos.filas.get(i)

    def activos_de_usuario(self, uid):
        return [p for p in self._b.prestamos.filas.values()
                if p.usuario_id == uid and p.estado is EstadoPrestamo.ACTIVO]

    def de_usuario(self, uid):
        return [p for p in self._b.prestamos.filas.values() if p.usuario_id == uid]

    def listar(self, solo_activos=False):
        return [p for p in self._b.prestamos.filas.values()
                if not solo_activos or p.estado is EstadoPrestamo.ACTIVO]


class _RepoMultas(_Repo):
    def agregar(self, m):
        self._b.multas.agregar(m)

    def obtener_para_actualizar(self, i):
        return self._b.multas.filas.get(i)

    def pendientes_de_usuario(self, uid):
        return [m for m in self._b.multas.filas.values() if m.usuario_id == uid and not m.pagada]

    def de_usuario(self, uid):
        return [m for m in self._b.multas.filas.values() if m.usuario_id == uid]


class _RepoMovimientos(_Repo):
    def registrar(self, m):
        self._b.movimientos.agregar(m)

    def recientes(self, limite=50):
        return list(self._b.movimientos.filas.values())[-limite:]


class _RepoRevocados(_Repo):
    def revocar(self, jti, expira_en):
        self._b.revocados[jti] = expira_en

    def esta_revocado(self, jti):
        return jti in self._b.revocados


class RelojFijo:
    def __init__(self, dia: date):
        self.dia = dia

    def hoy(self):
        return self.dia


class HasherFalso:
    def hashear(self, c):
        return "hash:" + c

    def verificar(self, c, h):
        return h == "hash:" + c
