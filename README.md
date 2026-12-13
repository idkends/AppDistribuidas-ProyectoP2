# Biblioteca universitaria — Proyecto final Parcial 2

**Asignatura:** Aplicaciones Distribuidas (NRC 36880) · **Docente:** Jordy Corrales · **Estudiante:** Kenned Sigcha
**Universidad de las Fuerzas Armadas ESPE**

Sistema web para gestionar los préstamos de una biblioteca universitaria. Aplica en un solo proyecto los temas del parcial:

- principios **SOLID**;
- transacciones **ACID** sobre PostgreSQL;
- **manejo de excepciones** centralizado;
- **observabilidad** con logs, métricas y trazas (OpenTelemetry + Grafana);
- **autenticación** con JWT y autorización por roles;
- despliegue completo con **Docker Compose**.

![Panel del administrador](docs/capturas/07-resumen-admin.png)

---

## Contenido

1. [Problema que resuelve](#1-problema-que-resuelve)
2. [Requerimientos funcionales](#2-requerimientos-funcionales)
3. [Tecnologías](#3-tecnologías)
4. [Arquitectura](#4-arquitectura)
5. [Instalación y ejecución con Docker](#5-instalación-y-ejecución-con-docker)
6. [Dónde se aplica cada requisito del proyecto](#6-dónde-se-aplica-cada-requisito-del-proyecto)
7. [Demostraciones paso a paso](#7-demostraciones-paso-a-paso)
8. [Capturas de pantalla](#8-capturas-de-pantalla)
9. [Pruebas automáticas](#9-pruebas-automáticas)
10. [Solución de problemas](#10-solución-de-problemas)

---

## 1. Problema que resuelve

En una biblioteca universitaria varios estudiantes pueden querer el **mismo libro al mismo tiempo**, y cada préstamo modifica varias tablas a la vez: baja el número de ejemplares disponibles, crea el préstamo y deja un registro de auditoría. Si el sistema falla a la mitad, o si dos personas se llevan el último ejemplar a la vez, los datos quedan inconsistentes: libros "fantasma", préstamos sin ejemplar o multas que no se cobran.

El sistema resuelve esto con:

- transacciones que se confirman completas o no se confirman (**ACID**);
- reglas de préstamo distintas según el tipo de lector;
- control de acceso por rol;
- telemetría para saber qué pasó en cada operación.

## 2. Requerimientos funcionales

| Código | Requerimiento | Rol |
|---|---|---|
| RF-01 | Registrarse como estudiante con nombre, correo y contraseña (mínimo 8 caracteres, con letras y números). | Público |
| RF-02 | Iniciar sesión con correo y contraseña y recibir un token JWT válido por 60 minutos. | Todos |
| RF-03 | Cerrar sesión, con el token revocado en el servidor. | Todos |
| RF-04 | Buscar libros del catálogo por título, autor o ISBN y ver los ejemplares disponibles. | Usuario autenticado |
| RF-05 | Pedir prestados **uno o varios libros en una sola operación**: o se prestan todos o ninguno. | Estudiante, docente |
| RF-06 | Aplicar la política del lector: estudiante 14 días y hasta 3 libros; docente 30 días, hasta 5 libros y 3 días de gracia. | Sistema |
| RF-07 | Impedir préstamos si el lector tiene multas sin pagar, supera su límite o ya tiene ese libro. | Sistema |
| RF-08 | Consultar mis préstamos con los días que faltan para la devolución. | Estudiante, docente |
| RF-09 | Registrar la devolución de un préstamo y generar la multa automáticamente si hay atraso. | Bibliotecario, admin |
| RF-10 | Consultar y pagar mis multas. | Estudiante, docente |
| RF-11 | Registrar libros nuevos y agregar ejemplares. | Bibliotecario, admin |
| RF-12 | Ver el resumen de la biblioteca: ejemplares prestados, préstamos vencidos y multas pendientes. | Admin |
| RF-13 | Consultar la auditoría (cada operación confirmada) y la lista de usuarios. | Admin |

**Requerimientos no funcionales**

- RNF-01: consistencia ante fallos y ante concurrencia (ACID).
- RNF-02: contraseñas guardadas con hash bcrypt.
- RNF-03: errores con un formato único y un `trace_id` para buscarlos en Grafana.
- RNF-04: el sistema se levanta con un solo comando de Docker Compose.

## 3. Tecnologías

| Capa | Tecnología | Para qué |
|---|---|---|
| Backend | Python 3.12, **FastAPI** 0.168, Uvicorn | API REST y documentación Swagger automática |
| Acceso a datos | **SQLAlchemy** 2.1 (mapeo imperativo) + psycopg 3 | Repositorios, Unit of Work y transacciones |
| Base de datos | **PostgreSQL 17** | Transacciones ACID, `SELECT … FOR UPDATE`, restricciones `CHECK` |
| Autenticación | **PyJWT** (HS256) + **bcrypt** | Tokens de acceso, hash de contraseñas, revocación al cerrar sesión |
| Validación | Pydantic 2 / pydantic-settings | Datos de entrada y configuración por variables de entorno |
| Observabilidad | **OpenTelemetry** SDK + `grafana/otel-lgtm` (Grafana, Loki, Prometheus, Tempo) | Logs, métricas y trazas |
| Frontend | HTML, CSS y JavaScript sin frameworks, servido por **nginx** | Interfaz web; nginx reenvía `/api` al backend |
| Pruebas | pytest | Pruebas unitarias con repositorios en memoria |
| Despliegue | **Docker** y **Docker Compose** | 4 contenedores reproducibles |

## 4. Arquitectura

```mermaid
flowchart LR
    U[Navegador] -->|http://localhost:8088| F[frontend<br/>nginx + HTML/JS]
    F -->|/api/*| B[backend<br/>FastAPI]
    B -->|SQL, transacciones| D[(db<br/>PostgreSQL 17<br/>volumen datos-postgres)]
    B -->|OTLP gRPC :4317<br/>logs, métricas, trazas| O[observabilidad<br/>Grafana + Loki + Prometheus + Tempo]
    U -->|http://localhost:3000| O
```

El backend sigue una **arquitectura en capas** (hexagonal / limpia). Las dependencias apuntan hacia el dominio:

```
backend/app/
├── dominio/            Reglas del negocio, sin frameworks
│   ├── entidades.py      Usuario, Libro, Préstamo, Multa, Movimiento
│   ├── politicas.py      Políticas de préstamo por rol (Strategy + Factory)
│   ├── excepciones.py    Jerarquía de errores con códigos estables
│   └── puertos.py        Interfaces (Protocol): repositorios, UoW, tokens, hash
├── aplicacion/         Casos de uso
│   ├── servicio_prestamos.py       Préstamos, devoluciones y multas (núcleo ACID)
│   ├── servicio_autenticacion.py   Registro, login y logout
│   ├── servicio_catalogo.py        Libros y ejemplares
│   ├── servicio_administracion.py  Resumen, auditoría y usuarios
│   └── telemetria.py               Métricas de negocio (OpenTelemetry)
├── infraestructura/    Detalles técnicos que implementan los puertos
│   ├── modelos.py              Tablas y restricciones CHECK de PostgreSQL
│   ├── repositorios.py         Repositorios SQL (con SELECT … FOR UPDATE)
│   ├── unidad_de_trabajo.py    Unit of Work: COMMIT / ROLLBACK
│   ├── seguridad.py            bcrypt + JWT
│   ├── observabilidad.py       Configuración de OpenTelemetry y logs JSON
│   └── datos_iniciales.py      Tablas y datos de ejemplo
├── api/                Capa HTTP
│   ├── dependencias.py   Raíz de composición (inyección de dependencias) y roles
│   ├── rutas.py          Endpoints
│   ├── esquemas.py       Validación de entrada y salida
│   └── manejo_errores.py Traducción de excepciones a respuestas HTTP
├── config.py
└── main.py
```

Otras carpetas:

- `backend/tests/`: pruebas unitarias.
- `backend/scripts/`: demostración ACID y generador de tráfico.
- `frontend/`: interfaz web y configuración de nginx.
- `grafana/`: dashboard que Grafana carga al arrancar.

## 5. Instalación y ejecución con Docker

### Requisitos

- **Docker Desktop** (o Docker Engine con el plugin Compose v2).
- Puertos libres: `8088` (web), `8000` (API), `3000` (Grafana), `4317` (OTLP) y `5432` (PostgreSQL).

### Levantar el sistema

```powershell
git clone https://github.com/idkends/AppDistribuidas-ProyectoP2.git
cd AppDistribuidas-ProyectoP2
docker compose up --build -d
```

La primera vez tarda unos minutos porque descarga las imágenes. Al arrancar, el backend crea las tablas y carga los datos de ejemplo. Comprueba que los contenedores estén corriendo con:

```powershell
docker compose ps
```

Deben aparecer `biblioteca-db`, `biblioteca-backend` y `biblioteca-observabilidad` como **healthy**, y `biblioteca-frontend` como **Up**.

| Servicio | URL |
|---|---|
| Interfaz web | <http://localhost:8088> |
| API (Swagger UI) | <http://localhost:8000/api/docs> |
| Grafana (dashboard ya cargado) | <http://localhost:3000/d/biblioteca-observabilidad> |

### Usuarios de prueba

Son datos de desarrollo y también aparecen en la pantalla de inicio de sesión: al pulsar uno se rellena el formulario.

| Usuario | Correo | Contraseña | Rol |
|---|---|---|---|
| Ana Torres | `ana@biblioteca.test` | `Estudiante123` | estudiante |
| Bruno Paredes | `bruno@biblioteca.test` | `Estudiante123` | estudiante (tiene un préstamo vencido) |
| Diego Salazar | `diego@biblioteca.test` | `Docente123` | docente |
| Luis Andrade | `luis@biblioteca.test` | `Biblio123` | bibliotecario |
| Carla Mena | `carla@biblioteca.test` | `Admin123` | admin |

### Configuración (opcional)

Los valores por defecto ya funcionan. Para cambiarlos, copia `.env.example` como `.env` y ajusta:

| Variable | Uso | Por defecto |
|---|---|---|
| `DB_PASSWORD` | Contraseña de PostgreSQL | `biblioteca` |
| `JWT_SECRETO` | Clave para firmar los JWT (mínimo 32 caracteres) | un secreto de desarrollo |

Otras variables del backend están en [docker-compose.yml](docker-compose.yml):

- `JWT_MINUTOS_VALIDEZ`: duración del token (60 minutos).
- `DEMOS_HABILITADAS`: activa las cabeceras de demostración ACID. En producción se pondría en `false`.
- `OTEL_EXPORTER_OTLP_ENDPOINT`: a dónde se envía la telemetría.

### Detener y reiniciar

```powershell
docker compose down
```

Detiene los contenedores y **conserva** los datos en el volumen `datos-postgres`.

```powershell
docker compose down -v
```

Además **borra** los datos. En el siguiente arranque se vuelven a cargar los datos iniciales.

## 6. Dónde se aplica cada requisito del proyecto

Cada concepto está marcado en el código con una etiqueta que se puede buscar con `grep` o con el buscador del editor:

| Etiqueta | Significado |
|---|---|
| `[SOLID-S]` `[SOLID-O]` `[SOLID-L]` `[SOLID-I]` `[SOLID-D]` | Principio SOLID aplicado |
| `[ACID-A]` `[ACID-C]` `[ACID-I]` `[ACID-D]` | Propiedad ACID garantizada |
| `[EXC]` | Manejo de excepciones |
| `[OBS]` | Observabilidad: logs, métricas y trazas |
| `[AUTH]` | Autenticación y autorización |
| `[PATRÓN]` | Patrón de diseño (refactoring.guru) |

### SOLID

| Principio | Dónde | Cómo |
|---|---|---|
| **S** — Responsabilidad única | [servicio_prestamos.py](backend/app/aplicacion/servicio_prestamos.py), [servicio_catalogo.py](backend/app/aplicacion/servicio_catalogo.py), [rutas.py](backend/app/api/rutas.py), [unidad_de_trabajo.py](backend/app/infraestructura/unidad_de_trabajo.py) | Un servicio por área (préstamos, catálogo, autenticación, administración). Las rutas solo traducen HTTP y la Unit of Work solo maneja la transacción. |
| **O** — Abierto/cerrado | [politicas.py](backend/app/dominio/politicas.py) (`FabricaPoliticas`), [manejo_errores.py](backend/app/api/manejo_errores.py) (`CODIGOS_HTTP`) | Un nuevo tipo de lector se agrega registrando su política, sin tocar `ServicioPrestamos`. Lo demuestra el test `test_abierto_cerrado_nueva_politica_sin_modificar_el_servicio`. |
| **L** — Sustitución de Liskov | [politicas.py](backend/app/dominio/politicas.py), [repositorios.py](backend/app/infraestructura/repositorios.py), [tests/fakes.py](backend/tests/fakes.py) | `PoliticaDocente` cambia el cálculo de la multa sin romper el contrato de la clase base: con 0 días la multa es 0, nunca es negativa y nunca supera el tope. Lo verifica [test_politicas.py](backend/tests/test_politicas.py). Los repositorios en memoria sustituyen a los de PostgreSQL. |
| **I** — Segregación de interfaces | [puertos.py](backend/app/dominio/puertos.py) | `LectorCatalogo` solo tiene métodos de lectura, y `RepositorioLibros` agrega la escritura. `EmisorTokens` y `VerificadorTokens` están separados: el login solo emite tokens y las rutas protegidas solo los verifican. |
| **D** — Inversión de dependencias | [puertos.py](backend/app/dominio/puertos.py), [dependencias.py](backend/app/api/dependencias.py) | Los servicios dependen de interfaces (`Protocol`). Las clases concretas (PostgreSQL, bcrypt, JWT) se eligen en un solo lugar, `construir_contenedor`. |

**Patrones de diseño** ([refactoring.guru](https://refactoring.guru/es/design-patterns)):

- **Strategy** (`PoliticaPrestamo`): una política de préstamo por tipo de lector.
- **Factory** (`FabricaPoliticas`): entrega la política según el rol.
- **Repository**: esconde las consultas SQL detrás de métodos.
- **Unit of Work**: agrupa las escrituras de una operación en una transacción.

### ACID

| Propiedad | Dónde | Cómo se demuestra |
|---|---|---|
| **Atomicidad** | [servicio_prestamos.py](backend/app/aplicacion/servicio_prestamos.py) (`solicitar_prestamos`, `registrar_devolucion`), [unidad_de_trabajo.py](backend/app/infraestructura/unidad_de_trabajo.py) (`__exit__` hace ROLLBACK) | Un préstamo de varios libros con uno agotado no presta ninguno. La opción "Simular fallo antes del COMMIT" escribe en la BD, falla y PostgreSQL deshace todo. |
| **Consistencia** | [entidades.py](backend/app/dominio/entidades.py) (validaciones) y [modelos.py](backend/app/infraestructura/modelos.py) (restricciones `CHECK`, `UNIQUE`, `FK`) | `disponibles` nunca es negativo ni mayor que el total. Un préstamo devuelto siempre tiene fecha de devolución y cada préstamo tiene como máximo una multa. Hay doble defensa: dominio y base de datos. |
| **Aislamiento** | [repositorios.py](backend/app/infraestructura/repositorios.py) (`with_for_update`), [unidad_de_trabajo.py](backend/app/infraestructura/unidad_de_trabajo.py) (`READ COMMITTED`) | 5 estudiantes piden el último ejemplar a la vez: con `SELECT … FOR UPDATE` solo uno lo obtiene. En modo "sin bloqueo" se prestan 5 libros con 1 ejemplar (actualización perdida). |
| **Durabilidad** | [docker-compose.yml](docker-compose.yml) (volumen `datos-postgres`), `uow.confirmar()` | Tras el COMMIT se reinicia PostgreSQL y el préstamo sigue ahí. PostgreSQL escribe el WAL en disco antes de responder al COMMIT. |

### Manejo de excepciones

- [excepciones.py](backend/app/dominio/excepciones.py): jerarquía `ErrorBiblioteca` con un **código estable** por caso, por ejemplo `SIN_EJEMPLARES`, `LIMITE_PRESTAMOS`, `MULTAS_PENDIENTES`, `TOKEN_INVALIDO` o `PERMISO_DENEGADO`.
- [manejo_errores.py](backend/app/api/manejo_errores.py): traduce cada excepción a su estado HTTP y responde siempre con `{"error": {"codigo", "mensaje", "trace_id"}}`:

| Situación | HTTP |
|---|---|
| Recurso no encontrado | 404 |
| Regla de negocio violada | 409 |
| Datos inválidos | 422 |
| Sin sesión o token inválido | 401 |
| Rol sin permiso | 403 |
| Base de datos caída | 503 |
| Error inesperado | 500 genérico; el detalle solo va al log y a la traza |

- [unidad_de_trabajo.py](backend/app/infraestructura/unidad_de_trabajo.py) (`_traducir`): convierte los errores de PostgreSQL en errores del dominio. `IntegrityError` pasa a ser una regla violada, con el nombre de la restricción; `OperationalError` pasa a ser `SERVICIO_NO_DISPONIBLE`.
- Los avisos de error del frontend muestran el código y un enlace **"Ver traza en Grafana"**.

### Observabilidad

- [observabilidad.py](backend/app/infraestructura/observabilidad.py):
  - Logs estructurados en JSON, con `trace_id` y `span_id`, enviados a Loki.
  - Trazas automáticas de cada petición HTTP y de **cada consulta SQL**, enviadas a Tempo.
  - Métricas HTTP enviadas a Prometheus.
- [telemetria.py](backend/app/aplicacion/telemetria.py): métricas de negocio:
  - `biblioteca_transacciones_total{operacion, resultado=commit|rollback}`
  - `biblioteca_transaccion_duracion`
  - `biblioteca_prestamos_creados_total`
  - `biblioteca_multas_generadas_USD_total`
  - `biblioteca_auth_intentos_total`
  - `biblioteca_errores_total{codigo}`
- [servicio_prestamos.py](backend/app/aplicacion/servicio_prestamos.py) (`_transaccion`): cada transacción tiene su propio span (`transaccion.prestamo`, `transaccion.devolucion`…) y registra si terminó en COMMIT o ROLLBACK.
- [grafana/dashboards/biblioteca-observabilidad.json](grafana/dashboards/biblioteca-observabilidad.json): dashboard que Grafana carga solo al arrancar.

### Autenticación y autorización

- [servicio_autenticacion.py](backend/app/aplicacion/servicio_autenticacion.py):
  - **Registro:** guarda la contraseña con hash bcrypt.
  - **Login:** responde siempre con el mensaje genérico "Correo o contraseña incorrectos" y verifica contra un hash ficticio si el correo no existe, para no revelar qué correos están registrados.
  - **Logout:** revoca el `jti` del token.
- [seguridad.py](backend/app/infraestructura/seguridad.py): emite y verifica JWT HS256. Comprueba firma, expiración, emisor, claims obligatorios y que el token no esté revocado.
- [dependencias.py](backend/app/api/dependencias.py):
  - `usuario_actual` exige `Authorization: Bearer <token>`; sin token responde **401**.
  - `requiere_rol(...)` exige el rol; si no lo tiene responde **403**.

### Docker

| Archivo | Contenido |
|---|---|
| [docker-compose.yml](docker-compose.yml) | 4 servicios con healthchecks, dependencias de arranque y un volumen persistente |
| [backend/Dockerfile](backend/Dockerfile) | Imagen `python:3.12-slim` que corre con un usuario sin privilegios |
| [frontend/Dockerfile](frontend/Dockerfile) | Imagen `nginx:alpine` con [nginx.conf](frontend/nginx.conf) |

## 7. Demostraciones paso a paso

### 7.1 Autenticación (interfaz web)

1. Abre <http://localhost:8088>, pulsa **Ana Torres** e **Iniciar sesión**. Llegas al catálogo con el menú de estudiante.
2. Cierra sesión y entra como **Carla Mena** (admin): el menú cambia a Resumen, Auditoría y Usuarios.
3. Sin sesión, la API rechaza la petición:

```powershell
curl.exe -i http://localhost:8000/api/libros
```

Responde **401** `TOKEN_INVALIDO`.

4. Con el token de un estudiante, el panel de administración responde **403** `PERMISO_DENEGADO`:

```powershell
$TOKEN = (curl.exe -s -X POST http://localhost:8000/api/auth/login -H "Content-Type: application/json" -d '{\"email\":\"ana@biblioteca.test\",\"contrasena\":\"Estudiante123\"}' | ConvertFrom-Json).access_token
```

```powershell
curl.exe -i -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/admin/resumen
```

También puedes probarlo en Swagger (<http://localhost:8000/api/docs>): pulsa **Authorize** y pega el `access_token`.

### 7.2 ACID desde la interfaz

1. Entra como **Ana**, marca dos libros y activa **Simular fallo antes del COMMIT**. Pulsa **Confirmar préstamo**: aparece "Transacción revertida (ROLLBACK)" y los disponibles no cambian.
2. Repite sin la casilla: el préstamo se confirma y aparece en **Mis préstamos**, con la barra de plazo.
3. Entra como **Luis** (bibliotecario) y registra la devolución del préstamo vencido de **Bruno**. Se genera una multa de $3.00 (6 días × $0.50) en la misma transacción.
4. Entra como **Bruno** e intenta pedir un libro: responde **409** `MULTAS_PENDIENTES` hasta que pague la multa en **Mis multas**.

### 7.3 ACID desde la terminal (scripts de demostración)

```powershell
docker compose exec backend python -m scripts.demo_acid atomicidad
```

Prueba un pedido con un libro agotado y un fallo antes del COMMIT.

```powershell
docker compose exec backend python -m scripts.demo_acid aislamiento
```

Simula a 5 estudiantes pidiendo el último ejemplar, **con** bloqueo.

```powershell
docker compose exec backend python -m scripts.demo_acid aislamiento --sin-bloqueo
```

Repite lo mismo **sin** bloqueo, para mostrar la actualización perdida.

> **Nota:** el modo sin bloqueo deja a propósito un libro de demostración con datos inconsistentes (5 préstamos de 1 ejemplar). Al intentar devolverlos, la regla de consistencia rechaza las devoluciones sobrantes. Es justo el problema que evita `SELECT … FOR UPDATE`. Para volver a datos limpios, ejecuta `docker compose down -v` y luego `docker compose up -d`.

```powershell
docker compose exec backend python -m scripts.demo_acid durabilidad
```

Crea un préstamo confirmado e indica su número.

```powershell
docker compose restart db
```

```powershell
docker compose exec backend python -m scripts.demo_acid verificar <número>
```

El préstamo sigue ahí después del reinicio.

### 7.4 Excepciones

| Prueba | Respuesta |
|---|---|
| Pedir un libro inexistente: `GET /api/libros/999` | **404** `NO_ENCONTRADO` |
| Registrar un libro con un ISBN repetido (como Luis) | **409** `DUPLICADO` |
| Registrarse con contraseña `corta` | **422** `DATOS_INVALIDOS`, con el campo que falló |
| Detener la base de datos con `docker compose stop db` y recargar la web | **503** `SERVICIO_NO_DISPONIBLE`, en lugar de un error 500 con detalles internos |

Después de la última prueba, vuelve a levantar la base de datos:

```powershell
docker compose start db
```

### 7.5 Observabilidad

1. Genera tráfico variado durante 3 minutos (éxitos, rollbacks, 401, 403 y 404):

```powershell
docker compose exec backend python -m scripts.trafico
```

2. Abre el dashboard: <http://localhost:3000/d/biblioteca-observabilidad>.
3. **Logs:** en Grafana ve a **Explore → Loki** y consulta `{service_name="biblioteca-backend"} | severity_text=~"WARN|ERROR"`.
4. **Trazas:** en un aviso de error de la web, pulsa **Ver traza en Grafana**. Se abre la traza en Tempo con el span `transaccion.prestamo` en rojo y cada consulta SQL debajo.

## 8. Capturas de pantalla

### Docker: contenedores, pruebas y logs JSON

![docker compose ps](docs/capturas/00-docker-compose.png)

Los cuatro contenedores están en ejecución (tres con healthcheck en *healthy*) y las 17 pruebas unitarias pasan. Los logs del backend son JSON estructurado con nivel, `trace_id` y contexto (usuario, libros, días de atraso…).

### Inicio de sesión

![Login](docs/capturas/01-login.png)

A la derecha están los usuarios de prueba: al pulsar uno se rellena el formulario.

### Catálogo y solicitud de préstamo

![Catálogo](docs/capturas/02-catalogo-solicitud.png)

El estudiante elige dos libros. La solicitud muestra su política (14 días, hasta 3 libros) y la casilla para la demostración de atomicidad.

### Atomicidad: ROLLBACK

![Rollback](docs/capturas/03-rollback-atomicidad.png)

Con el fallo simulado, el servidor escribió y falló antes del COMMIT. PostgreSQL deshizo todo: los ejemplares disponibles siguen igual (3/3 y 1/1). El aviso muestra el código de error y el enlace a la traza.

### Mis préstamos

![Mis préstamos](docs/capturas/04-mis-prestamos.png)

Los dos libros se prestaron en una sola transacción. La barra indica cuántos días quedan del plazo.

### Bibliotecario: préstamos y devoluciones

![Préstamos](docs/capturas/05-prestamos-bibliotecario.png)

El préstamo de Bruno aparece **vencido**.

![Devolución con multa](docs/capturas/06-devolucion-con-multa.png)

Al registrar la devolución se generó la multa en la misma transacción: 6 días × $0.50 = $3.00.

### Administrador: resumen

![Resumen](docs/capturas/07-resumen-admin.png)

### Swagger UI

![Swagger](docs/capturas/08-swagger.png)

Los endpoints están agrupados por tema. El botón **Authorize** permite pegar el JWT.

### Autenticación en la API: 401, 403 y 200

![Autenticación](docs/capturas/09-autenticacion-api.png)

| Petición | Resultado |
|---|---|
| Sin token | **401** |
| Contraseña incorrecta | **401** con mensaje genérico |
| Token válido en `/api/auth/yo` | **200** |
| Token de estudiante en `/api/admin/resumen` | **403** |
| Token falsificado | **401** |

### Demostración ACID: atomicidad y aislamiento

![Demo ACID](docs/capturas/10-demo-acid.png)

- **Con** `SELECT … FOR UPDATE`, solo 1 de 5 estudiantes obtiene el último ejemplar. Los demás esperan su turno (1, 2, 3, 4 y 5 s) y reciben 409.
- **Sin** bloqueo, los 5 obtienen el libro: 5 préstamos con 1 solo ejemplar.

### Durabilidad

![Durabilidad](docs/capturas/11-durabilidad.png)

El préstamo confirmado sigue guardado después de `docker compose restart db`.

### Dashboard de Grafana

![Dashboard](docs/capturas/12-dashboard-grafana.png)

El dashboard reúne los tres pilares:

| Sección | Qué muestra |
|---|---|
| Métricas de negocio | COMMIT y ROLLBACK, préstamos, logins fallidos y errores |
| Transacciones por minuto | Resultado de cada operación |
| Duración p95 | Sube cuando hay espera por bloqueo |
| HTTP | Peticiones por código y errores por código |
| Logs | Logs por nivel, panel de WARN/ERROR y trazas recientes |

### Logs en Loki

![Loki](docs/capturas/13-logs-loki.png)

Filtro de WARN y ERROR. Cada línea trae atributos estructurados (`codigo`, `estado`, `ruta`, `usuario`) y su `trace_id`.

### Traza del ROLLBACK en Tempo

![Traza rollback](docs/capturas/14-traza-rollback.png)

`POST /api/prestamos` con el span `transaccion.prestamo` en error. Debajo aparecen las consultas SQL que hizo la transacción antes del ROLLBACK.

### Traza de una transacción que esperó el bloqueo

![Traza bloqueo](docs/capturas/15-traza-bloqueo.png)

En la demostración de aislamiento, esta transacción tardó unos 3 s: esperó en `SELECT … FOR UPDATE` a que terminaran las anteriores (cada una con 1 s de pausa) y luego encontró 0 disponibles.

## 9. Pruebas automáticas

```powershell
docker compose exec backend python -m pytest
```

Son 17 pruebas unitarias sin base de datos. Usan los repositorios en memoria de [tests/fakes.py](backend/tests/fakes.py), que solo es posible gracias a SOLID-D.

| Archivo | Qué prueba |
|---|---|
| [test_servicio_prestamos.py](backend/tests/test_servicio_prestamos.py) | Atomicidad, límites por política, multas y que solo el dueño paga su multa |
| [test_politicas.py](backend/tests/test_politicas.py) | Contrato de Liskov y el principio abierto/cerrado |
| [test_autenticacion.py](backend/tests/test_autenticacion.py) | Registro, login, token alterado y token revocado |

## 10. Solución de problemas

| Problema | Solución |
|---|---|
| `port is already allocated` | Otro programa usa el puerto (XAMPP, otro PostgreSQL, etc.). Detenlo o cambia el puerto de la izquierda en `docker-compose.yml`, por ejemplo `"5433:5432"`. |
| El frontend no carga datos | Espera a que `biblioteca-backend` esté *healthy* (`docker compose ps`) y revisa sus logs con `docker compose logs backend`. |
| El dashboard de Grafana está vacío | Genera tráfico con `docker compose exec backend python -m scripts.trafico` y espera unos 15 s: las métricas se exportan cada 10 s. |
| "Tu sesión ya no es válida" | El token expiró (60 min) o se cerró la sesión: vuelve a iniciar sesión. |
| Quiero empezar con datos limpios | Ejecuta `docker compose down -v` y luego `docker compose up -d`. |
