"""Escenarios prácticos para DEMOSTRAR ACID en la exposición.

Se ejecuta dentro del contenedor del backend:

    docker compose exec backend python -m scripts.demo_acid atomicidad
    docker compose exec backend python -m scripts.demo_acid aislamiento
    docker compose exec backend python -m scripts.demo_acid aislamiento --sin-bloqueo
    docker compose exec backend python -m scripts.demo_acid durabilidad

Usa la API real (HTTP), igual que lo haría el frontend.
"""
from __future__ import annotations

import argparse
import sys
import threading
import time
import uuid

import httpx

API = "http://localhost:8000/api"
VERDE, ROJO, AMARILLO, GRIS, FIN = "\033[92m", "\033[91m", "\033[93m", "\033[90m", "\033[0m"


def titulo(texto: str) -> None:
    print(f"\n{AMARILLO}=== {texto} ==={FIN}")


def login(email: str, clave: str) -> dict:
    r = httpx.post(f"{API}/auth/login", json={"email": email, "contrasena": clave})
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def libro(cab: dict, libro_id: int) -> dict:
    return httpx.get(f"{API}/libros/{libro_id}", headers=cab).json()


def crear_libro(cab_biblio: dict, ejemplares: int) -> dict:
    sufijo = uuid.uuid4().hex[:8]
    r = httpx.post(f"{API}/libros", headers=cab_biblio, json={
        "isbn": f"DEMO-{sufijo}", "titulo": f"Libro de demostración {sufijo}",
        "autor": "Demo ACID", "anio": 2026, "ejemplares": ejemplares})
    r.raise_for_status()
    return r.json()


def crear_estudiante(n: int) -> dict:
    email = f"demo{n}-{uuid.uuid4().hex[:6]}@biblioteca.test"
    httpx.post(f"{API}/auth/registro", json={"nombre": f"Estudiante demo {n}", "email": email,
                                              "contrasena": "Demo12345"}).raise_for_status()
    return login(email, "Demo12345")


# ---------------------------------------------------------------- A
def atomicidad() -> None:
    biblio = login("luis@biblioteca.test", "Biblio123")
    hay = crear_libro(biblio, 2)
    agotado = crear_libro(biblio, 1)
    ana = crear_estudiante(0)
    otro = crear_estudiante(1)
    httpx.post(f"{API}/prestamos", headers=otro, json={"libro_ids": [agotado["id"]]}).raise_for_status()

    titulo("ATOMICIDAD 1: pedido de 2 libros donde UNO está agotado")
    print(f"Antes:   «{hay['titulo']}» disponibles = {libro(biblio, hay['id'])['disponibles']}"
          f" | agotado disponibles = {libro(biblio, agotado['id'])['disponibles']}")
    r = httpx.post(f"{API}/prestamos", headers=ana, json={"libro_ids": [hay["id"], agotado["id"]]})
    print(f"Respuesta HTTP {r.status_code}: {r.json()['error']['mensaje']}")
    print(f"Después: «{hay['titulo']}» disponibles = {libro(biblio, hay['id'])['disponibles']}"
          f"  {VERDE}<- no cambió: no se prestó NINGUNO (todo o nada){FIN}")

    titulo("ATOMICIDAD 2: fallo DESPUÉS de escribir y ANTES del COMMIT")
    r = httpx.post(f"{API}/prestamos", headers={**ana, "X-Demo-Simular-Fallo": "true"},
                   json={"libro_ids": [hay["id"]]})
    err = r.json()["error"]
    print(f"Respuesta HTTP {r.status_code}: {err['mensaje']}")
    print(f"Disponibles = {libro(biblio, hay['id'])['disponibles']}  {VERDE}<- PostgreSQL hizo ROLLBACK del UPDATE y del INSERT{FIN}")
    print(f"{GRIS}Busca la traza en Grafana > Explore > Tempo con el trace_id {err['trace_id']}{FIN}")


# ---------------------------------------------------------------- I
def aislamiento(sin_bloqueo: bool, personas: int = 5) -> None:
    modo = "SIN bloqueo (FOR UPDATE desactivado)" if sin_bloqueo else "CON bloqueo SELECT ... FOR UPDATE"
    titulo(f"AISLAMIENTO: {personas} estudiantes piden el ÚLTIMO ejemplar a la vez — {modo}")
    biblio = login("luis@biblioteca.test", "Biblio123")
    unico = crear_libro(biblio, 1)
    estudiantes = [crear_estudiante(i) for i in range(personas)]
    cabecera_demo = {"X-Demo-Pausa": "1"}
    if sin_bloqueo:
        cabecera_demo["X-Demo-Sin-Bloqueo"] = "true"

    resultados: list[tuple[int, int, float]] = []
    barrera = threading.Barrier(personas)

    def pedir(i: int, cab: dict) -> None:
        barrera.wait()                     # todos salen al mismo tiempo
        t0 = time.perf_counter()
        r = httpx.post(f"{API}/prestamos", headers={**cab, **cabecera_demo},
                       json={"libro_ids": [unico["id"]]}, timeout=30)
        resultados.append((i, r.status_code, time.perf_counter() - t0))

    hilos = [threading.Thread(target=pedir, args=(i, c)) for i, c in enumerate(estudiantes)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()

    for i, estado, seg in sorted(resultados):
        color = VERDE if estado == 201 else ROJO
        print(f"  Estudiante {i}: {color}HTTP {estado}{FIN} en {seg:.2f} s")
    exitosos = sum(1 for _, e, _ in resultados if e == 201)
    prestamos = [p for p in httpx.get(f"{API}/prestamos", headers=biblio).json()
                 if p["libro_id"] == unico["id"]]
    print(f"Ejemplares: 1 | Préstamos creados: {len(prestamos)} | "
          f"Disponibles ahora: {libro(biblio, unico['id'])['disponibles']}")
    if exitosos == 1:
        print(f"{VERDE}Correcto: solo uno obtuvo el libro. Los demás esperaron el bloqueo y "
              f"luego vieron 0 disponibles (409).{FIN}")
    else:
        print(f"{ROJO}Problema de aislamiento: se prestaron {exitosos} libros con 1 solo ejemplar "
              f"(actualización perdida). Por eso se usa SELECT ... FOR UPDATE.{FIN}")


# ---------------------------------------------------------------- D
def durabilidad() -> None:
    titulo("DURABILIDAD: el préstamo confirmado sobrevive al reinicio de PostgreSQL")
    biblio = login("luis@biblioteca.test", "Biblio123")
    nuevo = crear_libro(biblio, 1)
    est = crear_estudiante(0)
    r = httpx.post(f"{API}/prestamos", headers=est, json={"libro_ids": [nuevo["id"]]})
    p = r.json()["prestamos"][0]
    print(f"COMMIT confirmado: préstamo #{p['id']} de «{p['titulo']}» (HTTP {r.status_code})")
    print("Ahora ejecuta:  docker compose restart db   (o docker compose down && docker compose up -d)")
    print(f"y después:      docker compose exec backend python -m scripts.demo_acid verificar {p['id']}")


def verificar(prestamo_id: int) -> None:
    biblio = login("luis@biblioteca.test", "Biblio123")
    todos = httpx.get(f"{API}/prestamos", headers=biblio).json()
    encontrado = next((p for p in todos if p["id"] == prestamo_id), None)
    if encontrado:
        print(f"{VERDE}El préstamo #{prestamo_id} («{encontrado['titulo']}») sigue guardado "
              f"después del reinicio: DURABILIDAD.{FIN}")
    else:
        print(f"{ROJO}No se encontró el préstamo #{prestamo_id}{FIN}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("escenario", choices=["atomicidad", "aislamiento", "durabilidad", "verificar"])
    p.add_argument("id", nargs="?", type=int)
    p.add_argument("--sin-bloqueo", action="store_true")
    a = p.parse_args()
    try:
        if a.escenario == "atomicidad":
            atomicidad()
        elif a.escenario == "aislamiento":
            aislamiento(a.sin_bloqueo)
        elif a.escenario == "durabilidad":
            durabilidad()
        else:
            verificar(a.id)
    except httpx.HTTPError as e:
        print(f"{ROJO}Error al llamar a la API: {e}{FIN}")
        sys.exit(1)
