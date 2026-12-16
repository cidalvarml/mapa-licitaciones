"use strict";

// [nombre, color, marcado al abrir, apartado]
const ESTADOS = {
  PRE: ["Anuncio previo", "#7c3aed", true, "Licitaciones"],
  PUB: ["En plazo", "#16a34a", true],
  EV: ["En evaluación", "#f59e0b", true],
  ADJ: ["Adjudicada", "#2563eb", false],
  RES: ["Resuelta", "#64748b", false],
  ANUL: ["Anulada", "#dc2626", false],
  OTRO: ["Otro", "#111827", false],
  IP: ["Información pública", "#db2777", true, "Anuncios del BOE"],
  EX: ["Expropiaciones", "#92400e", false],
  IA: ["Evaluación ambiental", "#0d9488", true],
  AIP: ["Información pública", "#be185d", true, "Boletines autonómicos (Madrid, Aragón, Galicia, Extremadura)"],
  AEX: ["Expropiaciones", "#7c2d12", false],
  AIA: ["Evaluación ambiental", "#0f766e", true],
  MP: ["Proyectos y obras", "#0891b2", true, "Comunidad de Madrid (exposición pública)"],
  ME: ["Energía: plantas, líneas y subestaciones", "#ca8a04", true],
  MA: ["Evaluación ambiental", "#15803d", true],
  MU: ["Urbanismo y ordenación", "#9333ea", true],
  MX: ["Expropiaciones", "#78350f", false],
  MO: ["Ocupación de vías pecuarias", "#a3a3a3", false],
  MR: ["Otros", "#475569", false],
};
const FUENTE = { boe: "Ver en el BOE", madrid: "Ver en la Comunidad de Madrid",
  autonomico: "Ver en el boletín autonómico" };

// Los proyectos del Ministerio de Transportes salen también en su web de participación pública.
// Esa web no deja leerla a programas, así que se enlaza su buscador con el proyecto ya escrito:
// la clave ("EI4-O-0023"), el expediente de expropiación ("449ADIF2698") o el nombre del
// proyecto entre comillas. Los anuncios propios de Adif no se publican allí.
const BUSCADOR_TRANSPORTES =
  "https://www.transportes.gob.es/ministerio/buen-gobierno/participacion-publica/buscador?search_api_fulltext=";
const CLAVE = /\bclaves?\s*:?\s*["“]?([A-Z0-9]{1,5}(?:[-/][A-Z0-9.]{1,7}){1,4})/i;
const EXPEDIENTE = /\bExpropiaci[oó]n Forzosa\s+(?:n[ºo.]*\s*)?([0-9A-Z]{6,})/i;
const ENTRE_COMILLAS = /["“«]([^"”»]{12,})["”»]/;
const EN_TRANSPORTES = /Carreteras del Estado|General de Carreteras|Sector Ferroviario|Planificaci[oó]n Ferroviaria|Transporte por Carretera/i;
// "Proyecto de Construcción para la mejora de..." no distingue: se salta esa parte genérica
const GENERICO = new RegExp("^(?:proyectos?|estudios? informativos?|anteproyectos?)" +
  "(?:\\s+(?:de\\s+construcci[oó]n|constructivo|b[aá]sico|de\\s+trazado|modificado|complementario|y\\s+obra))*" +
  "(?:\\s+(?:de\\s+la|del|de|para\\s+la|para\\s+el|para))?\\s+", "i");
const CONECTOR_FINAL = /^(de|del|la|el|los|las|y|e|a|al|en|con|por|para|entre)$/i;

// Hasta 8 palabras seguidas, sin cruzar puntuación ni cifras, y sin acabar en "de", "la"...
function frase(texto) {
  const palabras = [];
  for (const p of texto.replace(GENERICO, "").split(/\s+/)) {
    const limpia = p.replace(/[.,;:]+$/, "");
    if (!limpia || /[\d.,;:()]/.test(limpia) || palabras.length === 8) break;
    palabras.push(limpia);
    if (limpia !== p) break;
  }
  while (palabras.length && CONECTOR_FINAL.test(palabras[palabras.length - 1])) palabras.pop();
  return palabras.length >= 3 ? `"${palabras.join(" ")}"` : null;
}

function buscarEnTransportes(r) {
  if (r.tipo !== "boe" || !/Transportes y Movilidad/.test(r.organo || "")) return null;
  const t = r.titulo;
  let termino = (t.match(EXPEDIENTE) || [])[1];
  if (!termino && EN_TRANSPORTES.test(t)) {
    termino = (t.match(CLAVE) || [])[1];
    if (!termino) {
      const nombre = t.match(ENTRE_COMILLAS);
      if (nombre) termino = frase(nombre[1]);
    }
  }
  return termino ? BUSCADOR_TRANSPORTES + encodeURIComponent(termino.replace(/[.]+$/, "")) : null;
}

const CERRADOS = ["ADJ", "RES", "ANUL"];
const FASES = {
  f_previo: "Anuncio previo",
  f_publicacion: "Publicación",
  plazo: "Fin de plazo",
  f_adjudicacion: "Adjudicación",
  f_formalizacion: "Formalización",
};

// Estudios previos a la obra, reconocidos por el título
const PREVIOS = {
  anteproyecto: /anteproyecto|avantprojecte|aurreproiektu/,
  viabilidad: /(estudios?|analisis|estudi)\b.{0,30}\bviabili/,
  ambiental: /impacto ambiental|evaluacion ambiental|documento ambiental|impacte ambiental|ambiental estrategic/,
  informativo: /estudio informativo|estudio de alternativas|estudios? previos?/,
};

function esDelTipo(r, tipo) {
  if (tipo in PREVIOS) return r.previos.includes(tipo);
  if (tipo === "previos") return r.previos.length > 0;
  return r.tipo === tipo;
}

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
let indice = null;
const ficheros = new Map(); // nombre -> registros, o null mientras se descarga

// Si el plazo ya venció, la licitación deja de estar abierta aunque la fuente siga en PUB
function estadoReal(r) {
  if (r.estado === "PUB" && r.plazo && r.plazo < hoy) return "EV";
  return r.estado in ESTADOS ? r.estado : "OTRO";
}

for (const [codigo, [nombre, color, activo, apartado]] of Object.entries(ESTADOS)) {
  if (apartado) {
    const titulo = document.createElement("p");
    titulo.className = "apartado";
    titulo.textContent = apartado;
    $("estados").appendChild(titulo);
  }
  const etiqueta = document.createElement("label");
  etiqueta.innerHTML = `<input type="checkbox" value="${codigo}" ${activo ? "checked" : ""}>
    <span class="punto" style="background:${color}"></span>${nombre}<span class="cuenta" id="n-${codigo}"></span>`;
  $("estados").appendChild(etiqueta);
}

// La fecha de publicación, común a todas las fuentes, va aparte y más arriba (index.html)
for (const [campo, nombre] of Object.entries(FASES)) {
  if (campo === "f_publicacion") continue;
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

// Anuncios del mismo proyecto (vinculos.json): estudio, información pública, expropiaciones,
// licitación de la obra y de sus asistencias. Se piden la primera vez que se abre una ficha
let proyectos = null;
const porId = new Map();
const QUE = { obras: "Obra", tecnicos: "Servicio técnico", boe: "BOE", madrid: "Comunidad de Madrid",
  autonomico: "Boletín autonómico" };

function recorrido(r, caja) {
  if (r.grupo == null) return;
  const bloque = document.createElement("div");
  bloque.className = "recorrido";
  caja.appendChild(bloque);
  if (!proyectos) proyectos = descargar("vinculos.json").catch(() => ({}));
  proyectos.then((todos) => {
    const anuncios = todos[r.grupo] || [];
    if (anuncios.length < 2) return;
    const cabecera = document.createElement("h3");
    cabecera.textContent = `Recorrido del proyecto (${anuncios.length} anuncios)`;
    bloque.appendChild(cabecera);
    const lista = document.createElement("ol");
    for (const a of anuncios) {
      const li = document.createElement("li");
      const datos = document.createElement("span");
      datos.className = "datos";
      datos.textContent = `${fechaLegible(a.fecha)} · ${QUE[a.tipo] || a.tipo} · ` +
        (ESTADOS[a.estado] ? ESTADOS[a.estado][0] : a.estado);
      li.appendChild(datos);
      const corto = a.titulo.length > 140 ? `${a.titulo.slice(0, 140)}…` : a.titulo;
      const otro = porId.get(a.id);
      let texto;
      if (a.id === r.id) {
        li.className = "actual";
        texto = document.createElement("span");
        texto.textContent = `${corto} (esta ficha)`;
      } else if (otro && otro.marcador && grupo.hasLayer(otro.marcador)) {
        texto = document.createElement("a"); // en el mapa: se va a su punto
        texto.href = "#";
        texto.addEventListener("click", (suceso) => {
          suceso.preventDefault();
          grupo.zoomToShowLayer(otro.marcador, () => otro.marcador.openPopup());
        });
      } else if (a.url.startsWith("https://")) {
        texto = document.createElement("a"); // fuera del mapa por los filtros: su web
        texto.href = a.url;
        texto.target = "_blank";
        texto.rel = "noopener";
      } else {
        texto = document.createElement("span");
      }
      if (!texto.textContent) texto.textContent = corto;
      li.appendChild(texto);
      lista.appendChild(li);
    }
    bloque.appendChild(lista);
    if (r.marcador && r.marcador.getPopup()) r.marcador.getPopup().update();
  });
}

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
  const [nombreEstado, , , ] = ESTADOS[r.estadoReal];
  const fuente = { boe: "BOE", madrid: "Comunidad de Madrid", autonomico: r.boletin }[r.tipo];
  linea(fuente ? "Apartado" : "Estado", fuente ? `${nombreEstado} (${fuente})` : nombreEstado);
  if (r.tipo === "madrid") linea("Alegaciones", r.abierto ? "en plazo" : "plazo finalizado");
  linea("Organismo", r.organo);
  linea(r.tipo === "boe" ? "Anuncio" : "Expediente", r.expediente);
  linea("Presupuesto", r.importe == null ? "" : euros.format(r.importe));
  for (const [campo, nombre] of Object.entries(FASES)) linea(nombre, fechaLegible(r[campo]));
  linea("Lugar declarado", r.lugar);
  linea("Punto situado por", r.precision);
  const enlace = (url, texto) => {
    const a = document.createElement("a");
    a.href = url;
    a.target = "_blank";
    a.rel = "noopener";
    a.textContent = texto;
    caja.appendChild(a);
  };
  if (r.url.startsWith("https://")) {
    enlace(r.url, r.tipo === "autonomico" ? `Ver en el ${r.boletin}` : FUENTE[r.tipo] || "Ver en la plataforma");
  }
  // El mismo anuncio publicado también en el BOCM
  if (r.bocm) enlace(r.bocm, "Ver también en el BOCM");
  const transportes = buscarEnTransportes(r);
  if (transportes) enlace(transportes, "Buscar en Transportes (participación pública)");
  recorrido(r, caja);
  return caja;
}

// Años que hay que mostrar: los que piden los filtros de fecha o, si no hay, el selector
function aniosElegidos(rangos) {
  const todos = Object.keys(indice.anios).sort();
  if (!rangos.length) {
    const elegido = $("anio").value;
    if (elegido === "todos") return todos;
    return [elegido === "actual" ? anioActual() : elegido];
  }
  return todos.filter((anio) => rangos.every(([campo, desde, hasta]) => {
    // Los ficheros van por año de publicación; las demás fases caen antes o después
    const antes = campo === "f_publicacion" || campo === "f_previo" ? 0 : 3;
    const despues = campo === "f_previo" ? 2 : 0;
    return (!desde || anio >= desde.slice(0, 4) - antes) &&
      (!hasta || anio <= Number(hasta.slice(0, 4)) + despues);
  }));
}

function anioActual() {
  const actual = hoy.slice(0, 4);
  return actual in indice.anios ? actual : Object.keys(indice.anios).sort().pop();
}

// Devuelve los registros ya descargados de esos años y pide los que falten
function reunir(anios, clase) {
  let lista = [];
  let completo = true;
  for (const anio of anios) {
    if (!indice.anios[anio]?.[clase]) continue;
    const nombre = `${anio}-${clase}.json`;
    if (ficheros.get(nombre)) {
      lista = lista.concat(ficheros.get(nombre));
      continue;
    }
    completo = false;
    if (ficheros.has(nombre)) continue;
    ficheros.set(nombre, null);
    descargar(nombre)
      .then((datos) => {
        ficheros.set(nombre, preparar(datos.licitaciones));
        pintar();
      })
      .catch((error) => {
        console.error(error);
        ficheros.delete(nombre);
        $("resumen").textContent = "No se pudieron cargar los datos.";
      });
  }
  return [lista, completo];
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
  const anios = aniosElegidos(rangos);
  $("anio").disabled = rangos.length > 0;
  const [abiertas, listas] = reunir(anios, "abiertas");
  const pedirCerradas = CERRADOS.some((c) => activos.has(c));
  const [cerradas, completas] = pedirCerradas ? reunir(anios, "cerradas") : [[], false];
  const cuentas = {};
  const visibles = [];
  for (const r of abiertas.concat(cerradas)) {
    if (tipo && !esDelTipo(r, tipo)) continue;
    if (minimo != null && !(r.importe >= minimo)) continue;
    if (maximo != null && !(r.importe != null && r.importe <= maximo)) continue;
    if (!rangos.every(([campo, desde, hasta]) => {
      // Sin publicación, la del anuncio previo (los proyectos que aún no se han licitado)
      const valor = campo === "f_publicacion" ? r.f_publicacion || r.f_previo : r[campo];
      return valor && (!desde || valor >= desde) && (!hasta || valor <= hasta);
    })) continue;
    if (!palabras.every((p) => r.busqueda.includes(p))) continue;
    cuentas[r.estadoReal] = (cuentas[r.estadoReal] || 0) + 1;
    if (activos.has(r.estadoReal)) visibles.push(r);
  }
  grupo.clearLayers();
  grupo.addLayers(visibles.filter((r) => r.lat != null).map((r) => r.marcador));
  for (const codigo of Object.keys(ESTADOS)) {
    const sinCargar = !completas && CERRADOS.includes(codigo);
    $(`n-${codigo}`).textContent = sinCargar ? "–" : cuentas[codigo] || 0;
  }
  const sinSitio = visibles.filter((r) => r.lat == null).length;
  const cargando = !listas || (pedirCerradas && !completas);
  const periodo = anios.length === 1 ? `publicadas en ${anios[0]}` : `${anios.length} años`;
  $("resumen").textContent = cargando ? "Cargando…" :
    `${visibles.length - sinSitio} en el mapa (${periodo})` +
    (sinSitio ? ` · ${sinSitio} sin ubicación` : "");
}

function preparar(lista) {
  for (const r of lista) {
    porId.set(r.id, r);
    r.estadoReal = estadoReal(r);
    r.busqueda = normalizar(`${r.titulo} ${r.organo} ${r.lugar} ${r.expediente}`);
    const titulo = normalizar(r.titulo);
    r.previos = Object.keys(PREVIOS).filter((clave) => PREVIOS[clave].test(titulo));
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

descargar("indice.json")
  .then((datos) => {
    indice = datos;
    $("anio").add(new Option(`Año en curso (${anioActual()})`, "actual"));
    for (const anio of Object.keys(indice.anios).sort().reverse()) {
      if (anio !== anioActual()) $("anio").add(new Option(anio, anio));
    }
    $("anio").add(new Option("Todos los años", "todos"));
    for (const id of ["buscar", "anio", "tipo", "importe-min", "importe-max", "publicacion", "fechas", "estados"]) {
      $(id).addEventListener("input", pintar);
    }
    $("limpiar").addEventListener("click", () => {
      for (const campo of document.querySelectorAll("aside input:not([type=checkbox]), aside select")) {
        campo.value = campo.id === "anio" ? "actual" : "";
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
