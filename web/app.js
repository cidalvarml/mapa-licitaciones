"use strict";

const ESTADOS = {
  PRE: ["Anuncio previo", "#7c3aed", true],
  PUB: ["En plazo", "#16a34a", true],
  EV: ["En evaluación", "#f59e0b", true],
  ADJ: ["Adjudicada", "#2563eb", false],
  RES: ["Resuelta", "#64748b", false],
  ANUL: ["Anulada", "#dc2626", false],
  OTRO: ["Otro", "#111827", false],
};

const CERRADOS = ["ADJ", "RES", "ANUL"];
const FASES = {
  f_previo: "Anuncio previo",
  f_publicacion: "Publicación",
  plazo: "Fin de plazo",
  f_adjudicacion: "Adjudicación",
  f_formalizacion: "Formalización",
};

const mapa = L.map("mapa").setView([39.8, -3.7], 6);
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
}).addTo(mapa);
const grupo = L.markerClusterGroup({ chunkedLoading: true, maxClusterRadius: 45 }).addTo(mapa);

const $ = (id) => document.getElementById(id);
const euros = new Intl.NumberFormat("es-ES", { style: "currency", currency: "EUR" });
const hoy = new Date().toLocaleDateString("sv-SE"); // AAAA-MM-DD en hora local
const normalizar = (s) => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
let registros = [];
let cerradas = null; // se descargan solo si se piden

// Si el plazo ya venció, la licitación deja de estar abierta aunque la fuente siga en PUB
function estadoReal(r) {
  if (r.estado === "PUB" && r.plazo && r.plazo < hoy) return "EV";
  return r.estado in ESTADOS ? r.estado : "OTRO";
}

for (const [codigo, [nombre, color, activo]] of Object.entries(ESTADOS)) {
  const etiqueta = document.createElement("label");
  etiqueta.innerHTML = `<input type="checkbox" value="${codigo}" ${activo ? "checked" : ""}>
    <span class="punto" style="background:${color}"></span>${nombre}<span class="cuenta" id="n-${codigo}"></span>`;
  $("estados").appendChild(etiqueta);
}

for (const [campo, nombre] of Object.entries(FASES)) {
  const grupoFechas = document.createElement("fieldset");
  grupoFechas.innerHTML = `<legend>${nombre}</legend><div class="rango">
    <input type="date" id="${campo}-desde" aria-label="${nombre} desde">
    <input type="date" id="${campo}-hasta" aria-label="${nombre} hasta"></div>`;
  $("fechas").appendChild(grupoFechas);
}
const casilla = (codigo) => document.querySelector(`#estados input[value=${codigo}]`);
// Las adjudicadas vienen desmarcadas: al filtrar por su fecha se activan solas
for (const campo of ["f_adjudicacion", "f_formalizacion"]) {
  for (const extremo of ["desde", "hasta"]) {
    $(`${campo}-${extremo}`).addEventListener("change", (suceso) => {
      if (!suceso.target.value) return;
      casilla("ADJ").checked = casilla("RES").checked = true;
      pintar();
    });
  }
}

const fechaLegible = (f) => f && f.split("-").reverse().join("/");

// Los textos vienen de fuentes externas: se insertan siempre como texto, nunca como HTML
function ficha(r) {
  const caja = document.createElement("div");
  const linea = (etiqueta, valor, tag = "p") => {
    if (!valor) return;
    const p = document.createElement(tag);
    p.textContent = etiqueta ? `${etiqueta}: ${valor}` : valor;
    caja.appendChild(p);
  };
  linea("", r.titulo, "h2");
  linea("Estado", ESTADOS[r.estadoReal][0]);
  linea("Organismo", r.organo);
  linea("Expediente", r.expediente);
  linea("Presupuesto", r.importe == null ? "" : euros.format(r.importe));
  for (const [campo, nombre] of Object.entries(FASES)) linea(nombre, fechaLegible(r[campo]));
  linea("Lugar declarado", r.lugar);
  linea("Punto situado por", r.precision);
  if (r.url.startsWith("https://")) {
    const a = document.createElement("a");
    a.href = r.url;
    a.target = "_blank";
    a.rel = "noopener";
    a.textContent = "Ver en la plataforma";
    caja.appendChild(a);
  }
  return caja;
}

function pintar() {
  const palabras = normalizar($("buscar").value).split(/\s+/).filter(Boolean);
  const tipo = $("tipo").value;
  const minimo = $("importe-min").value === "" ? null : Number($("importe-min").value);
  const maximo = $("importe-max").value === "" ? null : Number($("importe-max").value);
  const rangos = Object.keys(FASES)
    .map((campo) => [campo, $(`${campo}-desde`).value, $(`${campo}-hasta`).value])
    .filter(([, desde, hasta]) => desde || hasta);
  const activos = new Set([...document.querySelectorAll("#estados input:checked")].map((i) => i.value));
  const cuentas = {};
  const visibles = [];
  for (const r of registros) {
    if (tipo && r.tipo !== tipo) continue;
    if (minimo != null && !(r.importe >= minimo)) continue;
    if (maximo != null && !(r.importe != null && r.importe <= maximo)) continue;
    if (!rangos.every(([campo, desde, hasta]) =>
      r[campo] && (!desde || r[campo] >= desde) && (!hasta || r[campo] <= hasta))) continue;
    if (!palabras.every((p) => r.busqueda.includes(p))) continue;
    cuentas[r.estadoReal] = (cuentas[r.estadoReal] || 0) + 1;
    if (activos.has(r.estadoReal)) visibles.push(r);
  }
  grupo.clearLayers();
  grupo.addLayers(visibles.filter((r) => r.lat != null).map((r) => r.marcador));
  for (const codigo of Object.keys(ESTADOS)) {
    const sinCargar = !cerradas && CERRADOS.includes(codigo);
    $(`n-${codigo}`).textContent = sinCargar ? "–" : cuentas[codigo] || 0;
  }
  if (!cerradas && CERRADOS.some((c) => activos.has(c))) cargarCerradas();
  const sinSitio = visibles.filter((r) => r.lat == null).length;
  $("resumen").textContent = `${visibles.length - sinSitio} en el mapa` +
    (sinSitio ? ` · ${sinSitio} sin ubicación` : "");
}

function preparar(lista) {
    for (const r of lista) {
      r.estadoReal = estadoReal(r);
      r.busqueda = normalizar(`${r.titulo} ${r.organo} ${r.lugar} ${r.expediente}`);
      if (r.lat != null) {
        r.marcador = L.circleMarker([r.lat, r.lon], {
          radius: 7, color: "#fff", weight: 1.5, fillOpacity: 0.95,
          fillColor: ESTADOS[r.estadoReal][1],
        }).bindPopup(() => ficha(r), { maxWidth: 320 });
      }
    }
    return lista;
}

function descargar(fichero) {
  return fetch(`data/${fichero}`, { cache: "no-cache" }).then((respuesta) => {
    if (!respuesta.ok) throw new Error(respuesta.status);
    return respuesta.json();
  });
}

function cargarCerradas() {
  cerradas ??= descargar("cerradas.json")
    .then((datos) => {
      registros = registros.concat(preparar(datos.licitaciones));
      pintar();
    })
    .catch((error) => {
      console.error(error);
      cerradas = null;
    });
}

descargar("licitaciones.json")
  .then((datos) => {
    registros = preparar(datos.licitaciones);
    for (const id of ["buscar", "tipo", "importe-min", "importe-max", "fechas", "estados"]) {
      $(id).addEventListener("input", pintar);
    }
    $("limpiar").addEventListener("click", () => {
      for (const campo of document.querySelectorAll("aside input:not([type=checkbox]), aside select")) {
        campo.value = "";
      }
      for (const [codigo, [, , activo]] of Object.entries(ESTADOS)) casilla(codigo).checked = activo;
      pintar();
    });
    pintar();
    const aviso = document.createElement("p");
    aviso.className = "nota";
    aviso.textContent = `Datos actualizados el ${new Date(datos.generado).toLocaleString("es-ES")}`;
    $("resumen").after(aviso);
  })
  .catch((error) => {
    console.error(error);
    $("resumen").textContent = "No se pudieron cargar los datos.";
  });
