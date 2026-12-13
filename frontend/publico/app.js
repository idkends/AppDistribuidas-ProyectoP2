/* Biblioteca universitaria — interfaz web (JavaScript sin frameworks).
 *
 * Es un cliente "delgado": NO tiene reglas de negocio. Todo lo decide el
 * backend (FastAPI); aquí solo se llama a la API y se muestran los resultados.
 *
 * Marcas usadas en los comentarios (igual que en el backend):
 *   [AUTH] autenticación y roles   [EXC] manejo de errores
 *   [ACID] demostraciones de transacciones   [OBS] enlace a la observabilidad
 */
"use strict";

const GRAFANA = "http://localhost:3000";
const raiz = document.getElementById("raiz");

// =================================================================== [AUTH]
// La sesión (token JWT + datos del usuario) se guarda en sessionStorage:
// se borra al cerrar la pestaña. El token viaja en cada petición en la
// cabecera "Authorization: Bearer <token>".
const sesion = {
  get token() { return sessionStorage.getItem("token"); },
  get usuario() { return JSON.parse(sessionStorage.getItem("usuario") || "null"); },
  get expira() { return sessionStorage.getItem("expira"); },
  guardar(datos) {
    sessionStorage.setItem("token", datos.access_token);
    sessionStorage.setItem("usuario", JSON.stringify(datos.usuario));
    sessionStorage.setItem("expira", datos.expira_en);
  },
  borrar() { sessionStorage.clear(); },
};

// =================================================================== [EXC]
// Error de la API con la forma {"error": {codigo, mensaje, trace_id}}.
class ErrorApi extends Error {
  constructor(estado, cuerpo) {
    const e = (cuerpo && cuerpo.error) || {};
    super(e.mensaje || `Error HTTP ${estado}`);
    this.estado = estado;
    this.codigo = e.codigo || "ERROR";
    this.traceId = e.trace_id || null;
    this.campos = e.campos || null;
  }
}

/** Llama a la API. Agrega el token, interpreta la respuesta y lanza ErrorApi si falla. */
async function api(ruta, { metodo = "GET", cuerpo, cabeceras = {} } = {}) {
  const opciones = { method: metodo, headers: { ...cabeceras } };
  if (sesion.token) opciones.headers.Authorization = `Bearer ${sesion.token}`;   // [AUTH]
  if (cuerpo !== undefined) {
    opciones.headers["Content-Type"] = "application/json";
    opciones.body = JSON.stringify(cuerpo);
  }
  let respuesta;
  try {
    respuesta = await fetch(`/api${ruta}`, opciones);
  } catch {
    throw new ErrorApi(0, { error: { codigo: "SIN_CONEXION", mensaje: "No se pudo contactar con el servidor" } });
  }
  const datos = respuesta.status === 204 ? null : await respuesta.json().catch(() => null);
  if (!respuesta.ok) {
    const error = new ErrorApi(respuesta.status, datos);
    // [AUTH] 401 con sesión abierta = token vencido o revocado: se vuelve al login.
    if (respuesta.status === 401 && sesion.token && ruta !== "/auth/login") {
      sesion.borrar();
      dibujar();
      avisar("error", "Tu sesión ya no es válida", error.message, error.traceId);
    }
    throw error;
  }
  return datos;
}

// =================================================================== utilidades
const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fecha = (iso) => iso ? new Date(iso.length === 10 ? iso + "T12:00:00" : iso).toLocaleDateString("es-EC", { day: "numeric", month: "short", year: "numeric" }) : "—";
const fechaHora = (iso) => new Date(iso).toLocaleString("es-EC", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const hora = (iso) => new Date(iso).toLocaleTimeString("es-EC", { hour: "2-digit", minute: "2-digit" });
const dinero = (n) => `$${Number(n).toFixed(2)}`;
const diasEntre = (a, b) => Math.round((new Date(b + "T12:00:00") - new Date(a + "T12:00:00")) / 86400000);
const hoyISO = () => new Date().toLocaleDateString("en-CA");
const NOMBRES_ROL = { estudiante: "Estudiante", docente: "Docente", bibliotecario: "Bibliotecario", admin: "Administrador" };
const COLORES = ["#d8ecf0", "#f3e3d3", "#e2e8d4", "#e6def0", "#f0dede"];
const tinte = (texto) => COLORES[[...String(texto)].reduce((s, c) => s + c.charCodeAt(0), 0) % COLORES.length];
const iniciales = (nombre) => nombre.split(" ").slice(0, 2).map((p) => p[0]).join("").toUpperCase();

/** [OBS] Enlace a la traza en Grafana Tempo a partir del trace_id del error. */
function enlaceTraza(traceId) {
  const panel = { a: { datasource: "tempo", queries: [{ refId: "A", datasource: { type: "tempo", uid: "tempo" }, queryType: "traceql", query: traceId }], range: { from: "now-1h", to: "now" } } };
  return `${GRAFANA}/explore?schemaVersion=1&orgId=1&panes=${encodeURIComponent(JSON.stringify(panel))}`;
}

/** Aviso flotante. Los errores muestran su código y el trace_id para buscarlos en Grafana. */
function avisar(tipo, titulo, texto = "", traceId = null) {
  const caja = document.createElement("div");
  caja.className = `aviso ${tipo}`;
  caja.setAttribute("role", tipo === "error" ? "alert" : "status");
  caja.innerHTML = `<b>${esc(titulo)}</b>${texto ? `<p>${esc(texto)}</p>` : ""}${traceId ? `
    <div class="traza"><span class="mono">trace_id ${esc(traceId.slice(0, 12))}…</span>
    <a href="${enlaceTraza(traceId)}" target="_blank" rel="noopener">Ver traza en Grafana</a></div>` : ""}`;
  document.getElementById("avisos").append(caja);
  setTimeout(() => caja.remove(), tipo === "error" ? 12000 : 6000);
}

/** Muestra un ErrorApi como aviso con su código. */
function avisarError(error, titulo = "No se pudo completar la operación") {
  avisar("error", titulo, `${error.message} (${error.codigo}${error.estado ? `, HTTP ${error.estado}` : ""})`, error.traceId);
}

const ICONOS = {
  catalogo: '<path d="M4 4h4v16H4zM10 4h3v16h-3zM15.5 5l3-.8 3.3 15-3 .8z"/>',
  prestamos: '<path d="M7 3h10v18l-5-3-5 3z"/>',
  multas: '<circle cx="12" cy="12" r="8"/><path d="M12 7v10M9.5 9.5c0-1 1-1.6 2.5-1.6s2.5.7 2.5 1.7c0 2.6-5 1.4-5 4 0 1 1 1.8 2.5 1.8s2.5-.6 2.5-1.6"/>',
  resumen: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
  auditoria: '<path d="M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01"/>',
  usuarios: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.7-3.6 3.3-5.5 6.5-5.5s5.8 1.9 6.5 5.5M16 4.5a3.5 3.5 0 0 1 0 7M18 14.8c1.9.7 3.1 2.5 3.5 5.2"/>',
  externo: '<path d="M14 4h6v6M20 4l-9 9M18 14v6H4V6h6"/>',
  salir: '<path d="M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10"/>',
  menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
};
const icono = (n) => `<svg viewBox="0 0 24 24" aria-hidden="true">${ICONOS[n]}</svg>`;
const MARCA = `<svg viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="7" fill="#1b6c80"/><path d="M9 8h4v16H9zM15 8h3v16h-3zM20 9l3-.8 3.6 15-3 .8z" fill="#fff"/></svg>`;

// =================================================================== [AUTH] menú por rol
// Cada rol ve solo las pantallas que puede usar. Esto es comodidad visual:
// la seguridad real está en el backend, que valida el rol en cada petición
// (si alguien fuerza la URL, la API responde 403).
const PANTALLAS = {
  catalogo:   { titulo: "Catálogo", icono: "catalogo", roles: ["estudiante", "docente", "bibliotecario", "admin"], dibujar: pantallaCatalogo },
  misPrestamos: { titulo: "Mis préstamos", icono: "prestamos", roles: ["estudiante", "docente"], dibujar: pantallaMisPrestamos },
  multas:     { titulo: "Mis multas", icono: "multas", roles: ["estudiante", "docente"], dibujar: pantallaMultas },
  prestamos:  { titulo: "Préstamos y devoluciones", icono: "prestamos", roles: ["bibliotecario", "admin"], dibujar: pantallaPrestamos },
  resumen:    { titulo: "Resumen", icono: "resumen", roles: ["admin"], dibujar: pantallaResumen },
  auditoria:  { titulo: "Auditoría", icono: "auditoria", roles: ["admin"], dibujar: pantallaAuditoria },
  usuarios:   { titulo: "Usuarios", icono: "usuarios", roles: ["admin"], dibujar: pantallaUsuarios },
};
const INICIO = { estudiante: "catalogo", docente: "catalogo", bibliotecario: "prestamos", admin: "resumen" };

function pantallaActual() {
  const u = sesion.usuario;
  const id = location.hash.slice(2);
  return PANTALLAS[id] && PANTALLAS[id].roles.includes(u.rol) ? id : INICIO[u.rol];
}

function dibujar() {
  if (!sesion.token) return dibujarLogin();
  dibujarApp();
}
window.addEventListener("hashchange", () => sesion.token && dibujarApp());

// =================================================================== inicio de sesión [AUTH]
const USUARIOS_PRUEBA = [
  ["Ana Torres", "ana@biblioteca.test", "Estudiante123", "estudiante"],
  ["Bruno Paredes", "bruno@biblioteca.test", "Estudiante123", "estudiante", "tiene un préstamo vencido"],
  ["Diego Salazar", "diego@biblioteca.test", "Docente123", "docente"],
  ["Luis Andrade", "luis@biblioteca.test", "Biblio123", "bibliotecario"],
  ["Carla Mena", "carla@biblioteca.test", "Admin123", "admin"],
];

function dibujarLogin(modo = "entrar") {
  const registro = modo === "registro";
  raiz.innerHTML = `
  <main class="login">
    <section class="izq">
      <div class="marca">${MARCA}<div><b>Biblioteca</b><span>Universitaria</span></div></div>
      <h1>${registro ? "Crea tu cuenta de estudiante" : "Inicia sesión en la biblioteca"}</h1>
      <p class="intro">${registro
        ? "Con tu cuenta puedes buscar libros, pedir préstamos y ver tus multas."
        : "Busca libros, pide préstamos y gestiona devoluciones según tu rol."}</p>
      <form class="form" id="form-login" novalidate>
        ${registro ? `<div class="campo"><label for="nombre">Nombre completo</label>
          <input class="input" id="nombre" name="nombre" autocomplete="name" required minlength="3"></div>` : ""}
        <div class="campo"><label for="email">Correo</label>
          <input class="input" id="email" name="email" type="email" autocomplete="username" required></div>
        <div class="campo"><label for="contrasena">Contraseña</label>
          <input class="input" id="contrasena" name="contrasena" type="password" required
            autocomplete="${registro ? "new-password" : "current-password"}" ${registro ? 'aria-describedby="regla-clave"' : ""}>
          ${registro ? '<span class="ayuda" id="regla-clave">Mínimo 8 caracteres, con letras y números.</span>' : ""}</div>
        <p class="error-form" id="error-login" role="alert"></p>
        <button class="btn primario" type="submit">${registro ? "Crear cuenta" : "Iniciar sesión"}</button>
        <button class="btn fantasma" type="button" id="cambiar-modo">${registro ? "Ya tengo cuenta" : "Crear una cuenta de estudiante"}</button>
      </form>
    </section>
    <section class="lado" aria-labelledby="t-prueba">
      <h2 id="t-prueba">Usuarios de prueba</h2>
      <p>Pulsa uno para rellenar el formulario. Cada rol ve un menú distinto.</p>
      <div class="usuarios-prueba">
        ${USUARIOS_PRUEBA.map(([n, e, c, r, nota]) => `
          <button type="button" data-email="${e}" data-clave="${c}">
            <span class="inicial" style="background:${tinte(n)}">${iniciales(n)}</span>
            <span><b>${n}</b><span>${e}${nota ? ` · ${nota}` : ""}</span></span>
            <span class="pill rol">${NOMBRES_ROL[r]}</span>
          </button>`).join("")}
      </div>
      <div class="enlaces">
        <a href="/api/docs" target="_blank" rel="noopener">API (Swagger)</a>
        <a href="${GRAFANA}" target="_blank" rel="noopener">Grafana (observabilidad)</a>
      </div>
    </section>
  </main>`;

  const form = document.getElementById("form-login");
  document.getElementById("cambiar-modo").onclick = () => dibujarLogin(registro ? "entrar" : "registro");
  raiz.querySelectorAll(".usuarios-prueba button").forEach((b) => b.onclick = () => {
    if (registro) dibujarLogin("entrar");
    document.getElementById("email").value = b.dataset.email;
    document.getElementById("contrasena").value = b.dataset.clave;
    document.querySelector("#form-login button[type=submit]").focus();
  });

  form.onsubmit = async (ev) => {
    ev.preventDefault();
    const datos = Object.fromEntries(new FormData(form));
    const salida = document.getElementById("error-login");
    salida.textContent = "";
    try {
      if (registro) {
        await api("/auth/registro", { metodo: "POST", cuerpo: datos });
        avisar("ok", "Cuenta creada", "Ya puedes iniciar sesión.");
      }
      // [AUTH] Login: el backend verifica la contraseña (bcrypt) y devuelve un JWT.
      const r = await api("/auth/login", { metodo: "POST", cuerpo: { email: datos.email, contrasena: datos.contrasena } });
      sesion.guardar(r);
      location.hash = "";
      dibujar();
      avisar("ok", `Hola, ${r.usuario.nombre.split(" ")[0]}`, `Sesión iniciada como ${NOMBRES_ROL[r.usuario.rol].toLowerCase()}.`);
    } catch (e) {
      // [EXC] El mensaje viene del backend: genérico para credenciales, por campo para validación.
      salida.textContent = e.campos ? e.campos.map((c) => `${c.campo}: ${c.problema}`).join(" · ") : e.message;
    }
  };
}

// =================================================================== marco de la app
function dibujarApp() {
  const u = sesion.usuario;
  const actual = pantallaActual();
  const visibles = Object.entries(PANTALLAS).filter(([, p]) => p.roles.includes(u.rol));
  raiz.innerHTML = `
  <div class="app" id="app">
    <nav class="sidebar" aria-label="Menú principal">
      <div class="marca">${MARCA}<div><b>Biblioteca</b><span>Universitaria</span></div></div>
      ${visibles.map(([id, p]) => `<a class="nav-item" href="#/${id}" ${id === actual ? 'aria-current="page"' : ""}>${icono(p.icono)}${p.titulo}</a>`).join("")}
      <div class="grupo">Herramientas</div>
      <a class="nav-item" href="${GRAFANA}/d/biblioteca-observabilidad" target="_blank" rel="noopener">${icono("resumen")}Observabilidad</a>
      <a class="nav-item" href="/api/docs" target="_blank" rel="noopener">${icono("externo")}API (Swagger)</a>
      <div class="abajo">
        <div class="cuenta">
          <span class="inicial" style="background:${tinte(u.nombre)}">${iniciales(u.nombre)}</span>
          <div><b>${esc(u.nombre)}</b><span>${NOMBRES_ROL[u.rol]}</span></div>
        </div>
        <button class="nav-item btn fantasma" id="salir" style="width:100%;justify-content:flex-start">${icono("salir")}Cerrar sesión</button>
      </div>
    </nav>
    <header class="topbar">
      <div style="display:flex;align-items:center;gap:8px">
        <button class="btn fantasma menu-btn" id="menu" aria-label="Abrir menú">${icono("menu").replace("<svg", '<svg width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.6"')}</button>
        <span class="ruta">Biblioteca / <b>${PANTALLAS[actual].titulo}</b></span>
      </div>
      <div class="sesion">
        <span class="expira">Sesión válida hasta las ${hora(sesion.expira)}</span>
        <span class="pill rol">${NOMBRES_ROL[u.rol]}</span>
      </div>
    </header>
    <main class="hoja"><div class="contenido" id="contenido"><p class="muted">Cargando…</p></div></main>
  </div>`;

  document.getElementById("salir").onclick = cerrarSesion;
  document.getElementById("menu").onclick = () => document.getElementById("app").classList.toggle("menu-abierto");
  PANTALLAS[actual].dibujar(document.getElementById("contenido")).catch((e) => {
    if (e instanceof ErrorApi && e.estado === 401) return;
    document.getElementById("contenido").innerHTML = `<p class="vacio">No se pudo cargar: ${esc(e.message)}</p>`;
    avisarError(e);
  });
}

/** [AUTH] Cierre de sesión: el backend revoca el token (su jti queda en una lista
 *  negra), así que aunque alguien lo haya copiado ya no sirve. */
async function cerrarSesion() {
  try { await api("/auth/logout", { metodo: "POST" }); } catch { /* si ya expiró, igual se sale */ }
  sesion.borrar();
  location.hash = "";
  dibujar();
  avisar("ok", "Sesión cerrada", "El token fue revocado en el servidor.");
}

function tituloPantalla(titulo, descripcion, acciones = "") {
  return `<div class="fila-titulo"><div><h1>${titulo}</h1>${descripcion ? `<p>${descripcion}</p>` : ""}</div><div>${acciones}</div></div>`;
}

// =================================================================== catálogo
async function pantallaCatalogo(cont) {
  const u = sesion.usuario;
  const esLector = ["estudiante", "docente"].includes(u.rol);
  const esPersonal = !esLector;
  const [libros, politicas, misPrestamos] = await Promise.all([
    api("/libros"), api("/politicas"), esLector ? api("/prestamos/mios") : Promise.resolve([]),
  ]);
  const politica = politicas.find((p) => p.rol === u.rol);
  const activos = misPrestamos.filter((p) => p.estado === "activo").length;
  const elegidos = new Set();
  let filtro = "";

  cont.innerHTML = `
    ${tituloPantalla("Catálogo",
      esLector ? `Elige uno o varios libros y confírmalos en un solo préstamo. Tienes ${activos} de ${politica.max_prestamos_activos} préstamos activos.`
               : `${libros.length} títulos · ${libros.reduce((s, l) => s + l.ejemplares_total, 0)} ejemplares en total.`,
      esPersonal ? '<button class="btn primario" id="nuevo-libro">Registrar libro</button>' : "")}
    <div class="${esLector ? "con-riel" : ""}">
      <div>
        <div class="barra">
          <input class="input buscar" id="buscar" type="search" placeholder="Buscar por título, autor o ISBN" aria-label="Buscar libros">
          <span class="espacio"></span><span class="muted" id="conteo"></span>
        </div>
        <div id="form-libro"></div>
        <div class="tabla-env"><table>
          <thead><tr>${esLector ? '<th style="width:32px"><span class="oculto">Elegir</span></th>' : ""}
            <th>Libro</th><th>ISBN</th><th class="der">Año</th><th class="der">Disponibles</th>${esPersonal ? '<th class="der">Acción</th>' : ""}</tr></thead>
          <tbody id="filas"></tbody>
        </table></div>
      </div>
      ${esLector ? `<aside class="riel"><section class="panel solicitud" aria-labelledby="t-sol">
        <header><h2 id="t-sol">Solicitud de préstamo</h2><span class="meta" id="sol-conteo">0 libros</span></header>
        <ul id="sol-lista"></ul>
        <p class="politica">${esc(politica.descripcion)}</p>
        <div class="demo" style="margin:14px 0">
          <!-- [ACID-A] Demostración de atomicidad desde la interfaz -->
          <label class="check"><input type="checkbox" id="simular-fallo">
            <span><b>Simular fallo antes del COMMIT</b>Demo de atomicidad: el servidor escribe y luego falla; PostgreSQL deshace todo.</span></label>
        </div>
        <button class="btn primario" id="confirmar" style="width:100%" disabled>Confirmar préstamo</button>
      </section></aside>` : ""}
    </div>`;

  const pintar = () => {
    const f = filtro.toLowerCase();
    const lista = libros.filter((l) => !f || `${l.titulo} ${l.autor} ${l.isbn}`.toLowerCase().includes(f));
    document.getElementById("conteo").textContent = `${lista.length} de ${libros.length} títulos`;
    document.getElementById("filas").innerHTML = lista.length ? lista.map((l) => `
      <tr class="${elegidos.has(l.id) ? "elegido" : ""}">
        ${esLector ? `<td><input type="checkbox" data-id="${l.id}" ${elegidos.has(l.id) ? "checked" : ""} aria-label="Elegir ${esc(l.titulo)}"></td>` : ""}
        <td><div class="titulo">${esc(l.titulo)}</div><div class="sub">${esc(l.autor)}</div></td>
        <td class="mono muted">${esc(l.isbn)}</td>
        <td class="der">${l.anio}</td>
        <td class="der"><span class="stock ${l.disponibles === 0 ? "cero" : ""}">${l.disponibles} <span class="muted">/ ${l.ejemplares_total}</span>
          <i><b style="width:${(l.disponibles / l.ejemplares_total) * 100}%"></b></i></span></td>
        ${esPersonal ? `<td class="der"><button class="btn peq" data-ejemplar="${l.id}">Agregar ejemplar</button></td>` : ""}
      </tr>`).join("") : `<tr><td colspan="6" class="vacio">Ningún libro coincide con «${esc(filtro)}».</td></tr>`;
  };

  const pintarSolicitud = () => {
    if (!esLector) return;
    const sel = libros.filter((l) => elegidos.has(l.id));
    document.getElementById("sol-conteo").textContent = `${sel.length} ${sel.length === 1 ? "libro" : "libros"}`;
    document.getElementById("sol-lista").innerHTML = sel.length
      ? sel.map((l) => `<li><span>${esc(l.titulo)}</span><span class="${l.disponibles ? "muted" : "pill neg"}">${l.disponibles ? `${l.disponibles} disp.` : "Agotado"}</span></li>`).join("")
      : '<li class="muted">Marca libros en la tabla.</li>';
    document.getElementById("confirmar").disabled = sel.length === 0;
  };

  document.getElementById("buscar").oninput = (e) => { filtro = e.target.value; pintar(); };
  document.getElementById("filas").onchange = (e) => {
    const id = Number(e.target.dataset.id);
    if (!id) return;
    e.target.checked ? elegidos.add(id) : elegidos.delete(id);
    pintar(); pintarSolicitud();
  };

  if (esLector) {
    // [ACID] Todos los libros elegidos se prestan en UNA transacción: o todos o ninguno.
    document.getElementById("confirmar").onclick = async (ev) => {
      const boton = ev.currentTarget;
      boton.disabled = true;
      const simular = document.getElementById("simular-fallo").checked;
      try {
        const r = await api("/prestamos", {
          metodo: "POST", cuerpo: { libro_ids: [...elegidos] },
          cabeceras: simular ? { "X-Demo-Simular-Fallo": "true" } : {},
        });
        avisar("ok", "Préstamo confirmado", `${r.prestamos.length} ${r.prestamos.length === 1 ? "libro" : "libros"}: vence el ${fecha(r.prestamos[0].fecha_vencimiento)}.`);
        location.hash = "#/misPrestamos";
      } catch (e) {
        avisarError(e, simular ? "Transacción revertida (ROLLBACK)" : "No se pudo prestar");
        await pantallaCatalogo(cont);   // se recarga: los disponibles no cambiaron
      }
    };
    pintarSolicitud();
  } else {
    document.getElementById("nuevo-libro").onclick = () => formularioLibro(cont);
    document.getElementById("filas").onclick = async (e) => {
      const id = e.target.dataset.ejemplar;
      if (!id) return;
      try {
        const l = await api(`/libros/${id}/ejemplares`, { metodo: "POST", cuerpo: { cantidad: 1 } });
        avisar("ok", "Ejemplar agregado", `«${l.titulo}» ahora tiene ${l.ejemplares_total} ejemplares.`);
        await pantallaCatalogo(cont);
      } catch (err) { avisarError(err); }
    };
  }
  pintar();
}

function formularioLibro(cont) {
  const caja = document.getElementById("form-libro");
  caja.innerHTML = `<form class="panel form" id="f-libro" style="margin-bottom:20px" novalidate>
    <header><h2>Registrar libro</h2><button type="button" class="btn fantasma peq" id="cancelar">Cancelar</button></header>
    <div class="dos">
      <div class="campo"><label for="l-titulo">Título</label><input class="input" id="l-titulo" name="titulo" required></div>
      <div class="campo"><label for="l-autor">Autor</label><input class="input" id="l-autor" name="autor" required></div>
    </div>
    <div class="dos">
      <div class="campo"><label for="l-isbn">ISBN</label><input class="input mono" id="l-isbn" name="isbn" required aria-describedby="a-isbn"><span class="ayuda" id="a-isbn">Entre 10 y 20 caracteres. No puede repetirse.</span></div>
      <div class="dos">
        <div class="campo"><label for="l-anio">Año</label><input class="input" id="l-anio" name="anio" type="number" required></div>
        <div class="campo"><label for="l-ej">Ejemplares</label><input class="input" id="l-ej" name="ejemplares" type="number" min="1" value="1" required></div>
      </div>
    </div>
    <p class="error-form" id="error-libro" role="alert"></p>
    <div><button class="btn primario" type="submit">Guardar libro</button></div>
  </form>`;
  document.getElementById("cancelar").onclick = () => { caja.innerHTML = ""; };
  document.getElementById("l-titulo").focus();
  document.getElementById("f-libro").onsubmit = async (ev) => {
    ev.preventDefault();
    const d = Object.fromEntries(new FormData(ev.target));
    try {
      const l = await api("/libros", { metodo: "POST", cuerpo: { ...d, anio: Number(d.anio), ejemplares: Number(d.ejemplares) } });
      avisar("ok", "Libro registrado", `«${l.titulo}» con ${l.ejemplares_total} ejemplares.`);
      await pantallaCatalogo(cont);
    } catch (e) {
      // [EXC] 422 muestra el campo inválido; 409 DUPLICADO si el ISBN ya existe.
      document.getElementById("error-libro").textContent = e.campos ? e.campos.map((c) => `${c.campo}: ${c.problema}`).join(" · ") : `${e.message} (${e.codigo})`;
    }
  };
}

// =================================================================== préstamos del lector
function fichaPlazo(p, plazoDias) {
  if (p.estado === "devuelto") return `<span class="muted">Devuelto el ${fecha(p.fecha_devolucion)}</span>`;
  const restantes = diasEntre(hoyISO(), p.fecha_vencimiento);
  const usado = Math.min(100, Math.max(4, ((plazoDias - restantes) / plazoDias) * 100));
  const vencido = restantes < 0;
  return `<div class="plazo ${vencido ? "vencido" : ""}"><i><b style="width:${vencido ? 100 : usado}%"></b></i>
    <span>${vencido ? `Vencido hace ${-restantes} ${-restantes === 1 ? "día" : "días"}` : restantes === 0 ? "Vence hoy" : `Quedan ${restantes} de ${plazoDias} días`}</span></div>`;
}

async function pantallaMisPrestamos(cont) {
  const u = sesion.usuario;
  const [prestamos, politicas] = await Promise.all([api("/prestamos/mios"), api("/politicas")]);
  const politica = politicas.find((p) => p.rol === u.rol);
  const activos = prestamos.filter((p) => p.estado === "activo");
  cont.innerHTML = `
    ${tituloPantalla("Mis préstamos", `${activos.length} de ${politica.max_prestamos_activos} préstamos activos · plazo de ${politica.plazo_dias} días por libro.`,
      '<a class="btn" href="#/catalogo">Pedir más libros</a>')}
    <div class="tabla-env"><table>
      <thead><tr><th>Libro</th><th>Prestado</th><th>Vence</th><th>Plazo</th><th>Estado</th></tr></thead>
      <tbody>${prestamos.length ? prestamos.map((p) => `<tr>
        <td><div class="titulo">${esc(p.titulo)}</div><div class="sub mono">Préstamo #${p.id}</div></td>
        <td>${fecha(p.fecha_prestamo)}</td><td>${fecha(p.fecha_vencimiento)}</td>
        <td>${fichaPlazo(p, politica.plazo_dias)}</td>
        <td>${p.estado === "devuelto" ? '<span class="pill">Devuelto</span>' : p.vencido ? '<span class="pill neg">Vencido</span>' : '<span class="pill pos">Activo</span>'}</td>
      </tr>`).join("") : '<tr><td colspan="5" class="vacio">Aún no tienes préstamos. Elige libros en el catálogo.</td></tr>'}</tbody>
    </table></div>`;
}

async function pantallaMultas(cont) {
  const multas = await api("/multas/mias");
  const pendientes = multas.filter((m) => !m.pagada);
  const total = pendientes.reduce((s, m) => s + Number(m.monto), 0);
  cont.innerHTML = `
    ${tituloPantalla("Mis multas", pendientes.length
      ? `Debes ${dinero(total)}. Mientras tengas multas pendientes no puedes pedir libros.`
      : "No tienes multas pendientes.")}
    <div class="tabla-env"><table>
      <thead><tr><th>Multa</th><th>Préstamo</th><th class="der">Días de atraso</th><th class="der">Monto</th><th>Estado</th><th class="der">Acción</th></tr></thead>
      <tbody>${multas.length ? multas.map((m) => `<tr>
        <td class="mono">#${m.id}</td><td class="mono muted">#${m.prestamo_id}</td>
        <td class="der">${m.dias_atraso}</td><td class="der">${dinero(m.monto)}</td>
        <td>${m.pagada ? '<span class="pill pos">Pagada</span>' : '<span class="pill neg">Pendiente</span>'}</td>
        <td class="der">${m.pagada ? '<span class="muted">—</span>' : `<button class="btn peq" data-pagar="${m.id}">Pagar ${dinero(m.monto)}</button>`}</td>
      </tr>`).join("") : '<tr><td colspan="6" class="vacio">Sin multas. Devuelve tus libros a tiempo y seguirá así.</td></tr>'}</tbody>
    </table></div>`;
  cont.onclick = async (e) => {
    const id = e.target.dataset.pagar;
    if (!id) return;
    try {
      await api(`/multas/${id}/pago`, { metodo: "POST" });
      avisar("ok", "Multa pagada", "Ya puedes volver a pedir libros.");
      await pantallaMultas(cont);
    } catch (err) { avisarError(err); }
  };
}

// =================================================================== préstamos (personal)
async function pantallaPrestamos(cont, pestana = "activos") {
  const prestamos = await api(`/prestamos?activos=${pestana === "activos"}`);
  const vencidos = prestamos.filter((p) => p.vencido).length;
  cont.innerHTML = `
    ${tituloPantalla("Préstamos y devoluciones",
      `${prestamos.filter((p) => p.estado === "activo").length} préstamos activos${vencidos ? `, ${vencidos} vencidos: al devolverlos se genera la multa automáticamente` : ""}.`,
      '<a class="btn" href="#/catalogo">Ir al catálogo</a>')}
    <div class="tabs" role="tablist">
      <button role="tab" data-tab="activos" aria-selected="${pestana === "activos"}">Activos</button>
      <button role="tab" data-tab="todos" aria-selected="${pestana === "todos"}">Todos</button>
    </div>
    <div class="tabla-env"><table>
      <thead><tr><th>Lector</th><th>Libro</th><th>Vence</th><th>Estado</th><th class="der">Acción</th></tr></thead>
      <tbody>${prestamos.length ? prestamos.map((p) => `<tr>
        <td><span style="display:flex;gap:10px;align-items:center"><span class="inicial" style="background:${tinte(p.lector)}">${iniciales(p.lector)}</span>${esc(p.lector)}</span></td>
        <td><div class="titulo">${esc(p.titulo)}</div><div class="sub mono">Préstamo #${p.id}</div></td>
        <td>${fecha(p.fecha_vencimiento)}</td>
        <td>${p.estado === "devuelto" ? `<span class="pill">Devuelto ${fecha(p.fecha_devolucion)}</span>` : p.vencido ? `<span class="pill neg">Vencido hace ${diasEntre(p.fecha_vencimiento, hoyISO())} d</span>` : '<span class="pill pos">Al día</span>'}</td>
        <td class="der">${p.estado === "activo" ? `<button class="btn peq" data-devolver="${p.id}">Registrar devolución</button>` : '<span class="muted">—</span>'}</td>
      </tr>`).join("") : '<tr><td colspan="5" class="vacio">No hay préstamos activos.</td></tr>'}</tbody>
    </table></div>`;

  cont.onclick = async (e) => {
    if (e.target.dataset.tab) return pantallaPrestamos(cont, e.target.dataset.tab);
    const id = e.target.dataset.devolver;
    if (!id) return;
    e.target.disabled = true;
    try {
      // [ACID] Devolución, ejemplar devuelto al stock y multa: una sola transacción.
      const r = await api(`/prestamos/${id}/devolucion`, { metodo: "POST" });
      if (r.multa) avisar("alerta", "Devolución con multa", `${r.prestamo.lector}: ${r.multa.dias_atraso} días de atraso, multa de ${dinero(r.multa.monto)}.`);
      else avisar("ok", "Devolución registrada", `«${r.prestamo.titulo}» volvió al catálogo a tiempo.`);
      await pantallaPrestamos(cont, pestana);
    } catch (err) { avisarError(err); e.target.disabled = false; }
  };
}

// =================================================================== administración
async function pantallaResumen(cont) {
  const [r, libros, movimientos] = await Promise.all([api("/admin/resumen"), api("/libros"), api("/admin/auditoria?limite=6")]);
  const prestados = r.ejemplares - r.disponibles;
  const ocupacion = [...libros].map((l) => ({ ...l, prestados: l.ejemplares_total - l.disponibles }))
    .sort((a, b) => b.prestados / b.ejemplares_total - a.prestados / a.ejemplares_total).slice(0, 8);
  cont.innerHTML = `
    ${tituloPantalla("Resumen", `Estado de la biblioteca al ${fecha(hoyISO())}.`, '<a class="btn" href="#/auditoria">Ver auditoría</a>')}
    <div class="kpis">
      <div class="kpi"><div class="kpi-label">Ejemplares prestados</div><div class="kpi-value">${prestados}<small>/ ${r.ejemplares}</small></div><div class="kpi-nota">${r.titulos} títulos en el catálogo</div></div>
      <div class="kpi"><div class="kpi-label">Préstamos activos</div><div class="kpi-value">${r.prestamos_activos}</div><div class="kpi-nota">${r.usuarios} usuarios registrados</div></div>
      <div class="kpi ${r.prestamos_vencidos ? "alerta" : ""}"><div class="kpi-label">Préstamos vencidos</div><div class="kpi-value">${r.prestamos_vencidos}</div><div class="kpi-nota">a la fecha de hoy</div></div>
      <div class="kpi ${r.multas_pendientes ? "alerta" : ""}"><div class="kpi-label">Multas pendientes</div><div class="kpi-value">${dinero(r.monto_multas_pendientes)}</div><div class="kpi-nota">${r.multas_pendientes} ${r.multas_pendientes === 1 ? "multa" : "multas"} sin pagar</div></div>
    </div>
    <div class="con-riel">
      <section class="panel" aria-labelledby="t-ocup">
        <header><h2 id="t-ocup">Ocupación por título</h2><span class="meta">ejemplares prestados sobre el total</span></header>
        <div class="barras">${ocupacion.map((l) => `<div class="fila">
          <span title="${esc(l.titulo)}">${esc(l.titulo)}</span>
          <i><b style="width:${(l.prestados / l.ejemplares_total) * 100}%"></b></i>
          <span class="der num">${l.prestados}/${l.ejemplares_total}</span></div>`).join("")}</div>
      </section>
      <aside class="riel">
        <h2>Movimientos recientes</h2>
        <div class="panel lista" style="padding:4px 16px">${movimientos.map((m) => `<div>
          <span>${esc(m.detalle)}</span><span class="small muted">${m.tipo} · ${fechaHora(m.creado_en)}</span></div>`).join("") || '<div class="muted">Sin movimientos.</div>'}</div>
      </aside>
    </div>`;
}

async function pantallaAuditoria(cont) {
  const movimientos = await api("/admin/auditoria?limite=100");
  const usuarios = Object.fromEntries((await api("/admin/usuarios")).map((u) => [u.id, u.nombre]));
  cont.innerHTML = `
    ${tituloPantalla("Auditoría", "Cada operación confirmada deja un movimiento dentro de su misma transacción: si la operación se revierte, el movimiento tampoco existe.")}
    <div class="tabla-env"><table>
      <thead><tr><th>Fecha</th><th>Tipo</th><th>Detalle</th><th>Usuario</th></tr></thead>
      <tbody>${movimientos.map((m) => `<tr>
        <td class="num" style="white-space:nowrap">${fechaHora(m.creado_en)}</td>
        <td><span class="pill">${esc(m.tipo)}</span></td>
        <td>${esc(m.detalle)}</td>
        <td class="muted">${m.usuario_id ? esc(usuarios[m.usuario_id] || `#${m.usuario_id}`) : "Sistema"}</td>
      </tr>`).join("")}</tbody>
    </table></div>`;
}

async function pantallaUsuarios(cont) {
  const usuarios = await api("/admin/usuarios");
  cont.innerHTML = `
    ${tituloPantalla("Usuarios", `${usuarios.length} cuentas. Los estudiantes se registran solos; los demás roles los asigna la biblioteca.`)}
    <div class="tabla-env"><table>
      <thead><tr><th>Nombre</th><th>Correo</th><th>Rol</th></tr></thead>
      <tbody>${usuarios.map((u) => `<tr>
        <td><span style="display:flex;gap:10px;align-items:center"><span class="inicial" style="background:${tinte(u.nombre)}">${iniciales(u.nombre)}</span>${esc(u.nombre)}</span></td>
        <td class="muted">${esc(u.email)}</td><td><span class="pill rol">${NOMBRES_ROL[u.rol]}</span></td>
      </tr>`).join("")}</tbody>
    </table></div>`;
}

dibujar();
