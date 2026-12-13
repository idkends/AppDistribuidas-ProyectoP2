"""[OBS] Generador de tráfico para que el dashboard de Grafana tenga datos.

Simula lectores y bibliotecarios usando la API real: inicios de sesión
(algunos fallidos), búsquedas, préstamos, devoluciones, algún fallo simulado
(ROLLBACK) y peticiones sin permiso. Así se ven logs INFO/WARN/ERROR,
métricas y trazas sin tener que hacer clics durante la exposición.

    docker compose exec backend python -m scripts.trafico            # 3 minutos
    docker compose exec backend python -m scripts.trafico --minutos 10
"""
from __future__ import annotations

import argparse
import random
import time
import uuid

import httpx

API = "http://localhost:8000/api"


def login(c: httpx.Client, email: str, clave: str) -> dict | None:
    r = c.post(f"{API}/auth/login", json={"email": email, "contrasena": clave})
    return {"Authorization": f"Bearer {r.json()['access_token']}"} if r.status_code == 200 else None


def main(minutos: float) -> None:
    c = httpx.Client(timeout=30)
    lectores = []
    for i in range(3):
        email = f"trafico{i}-{uuid.uuid4().hex[:5]}@biblioteca.test"
        c.post(f"{API}/auth/registro", json={"nombre": f"Lector de tráfico {i}", "email": email, "contrasena": "Trafico123"})
        lectores.append(login(c, email, "Trafico123"))
    biblio = login(c, "luis@biblioteca.test", "Biblio123")
    fin = time.time() + minutos * 60
    n = 0
    while time.time() < fin:
        n += 1
        lector = random.choice(lectores)
        accion = random.random()
        libros = c.get(f"{API}/libros", headers=lector).json()
        if accion < 0.45:                                   # pedir 1 o 2 libros disponibles
            # Se ignoran los libros DEMO-...: la demo "sin bloqueo" los deja inconsistentes a propósito.
            disponibles = [l["id"] for l in libros if l["disponibles"] > 0 and not l["isbn"].startswith("DEMO-")]
            if disponibles:
                ids = random.sample(disponibles, min(len(disponibles), random.choice([1, 1, 2])))
                cab = {**lector, "X-Demo-Simular-Fallo": "true"} if random.random() < 0.12 else lector
                c.post(f"{API}/prestamos", headers=cab, json={"libro_ids": ids})
        elif accion < 0.75:                                 # el bibliotecario registra devoluciones
            # Solo los préstamos de los lectores de tráfico: no toca los datos de las demos.
            activos = [p for p in c.get(f"{API}/prestamos?activos=true", headers=biblio).json()
                       if (p["lector"] or "").startswith("Lector de tráfico")]
            for p in random.sample(activos, min(len(activos), 2)):
                c.post(f"{API}/prestamos/{p['id']}/devolucion", headers=biblio)
        elif accion < 0.85:                                 # credenciales incorrectas -> 401
            login(c, "ana@biblioteca.test", "clave-equivocada")
        elif accion < 0.92:                                 # un lector intenta entrar a administración -> 403
            c.get(f"{API}/admin/resumen", headers=lector)
        else:                                               # libro inexistente -> 404
            c.get(f"{API}/libros/{random.randint(900, 999)}", headers=lector)
        c.get(f"{API}/prestamos/mios", headers=lector)
        if n % 10 == 0:
            print(f"{n} iteraciones...", flush=True)
        time.sleep(random.uniform(0.3, 1.2))
    print(f"Listo: {n} iteraciones de tráfico simulado.")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--minutos", type=float, default=3)
    main(p.parse_args().minutos)
