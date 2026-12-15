"""Dirección exacta con CartoCiudad (Instituto Geográfico Nacional).

Solo se acepta un resultado cuando no deja dudas: mismo municipio, mismo tipo de vía,
exactamente las mismas palabras en el nombre y, si se dio, el mismo número o punto
kilométrico. Ante cualquier duda se devuelve None y el punto se queda en el municipio.
"""
import json
import math
import re
import time
import urllib.parse
import urllib.request

from lugares import normalizar

API = "https://www.cartociudad.es/geocoder/api/geocoder/"

# Formas de cada tipo de vía (ya normalizadas), agrupadas por equivalencia
GRUPOS_VIA = {
    "calle": {"calle", "c", "c/", "cl", "carrer", "rua", "kalea"},
    "avenida": {"avenida", "avda", "av", "avinguda", "etorbidea"},
    "plaza": {"plaza", "pza", "pl", "placa", "praza", "enparantza"},
    "paseo": {"paseo", "po", "pso", "passeig"},
    "camino": {"camino", "cami"},
    "travesia": {"travesia", "travessera", "travessia"},
    "ronda": {"ronda"},
    "glorieta": {"glorieta"},
}
GRUPO_DE = {forma: grupo for grupo, formas in GRUPOS_VIA.items() for forma in formas}
VACIAS = {"de", "del", "la", "las", "los", "el", "l", "d", "dels", "da", "do", "das", "dos", "en"}

MAYUS = "A-ZÁÉÍÓÚÑÇÜÀÈÒÏ"
CONECTOR = r"(?i:de|del|la|las|los|el|dels|da|do|das|dos|l'|d')"
PALABRA = rf"[{MAYUS}][\w'’·.-]*"
CALLE = re.compile(
    r"(?<![\w/])(?i:(calle|c/|avenida|avda\.?|av\.|avinguda|plaza|pza\.?|pla[çc]a|praza|"
    r"paseo|passeig|camino|traves[ií]a|travessera|ronda|carrer|r[uú]a|glorieta))\s*"
    rf"((?:{CONECTOR}\s+)*{PALABRA}(?:\s+(?:{CONECTOR}\s+)*{PALABRA}){{0,5}})"
    r"(?:,?\s+(?i:n\.?\s?[º°o]\.?\s*|n[uú]m(?:ero)?\.?\s*)?(\d{1,4})(?!\d|[.,]\d|/))?")
# Tras el nombre viene otra vía: es una lista y no se sabe cuál es la obra
OTRA_VIA = re.compile(rf"^\s*(?:,|y|e|i)\s+[{MAYUS}]")
VARIAS = re.compile(r"(?i)\b(calles|rúas|r[uú]as|vías|viales|varias|diversas|carrers|tramos urbanos|otros|otras|outros|outras|altres|adyacentes|colindantes|entorno)\b")
# Código de carretera: A-7, N-340, CV-834, M -40, N-I, RM-A15, N-344a, DP 3203...
CARRETERA = re.compile(
    r"(?<![\w-])([A-Z]{1,4}[A-Z0-9]?)(?:\s?-\s?|\s)((?:[A-Z]\d{1,3}|\d{1,4})[a-z]?|[IVX]{1,4})(?![\w-])")
# Punto kilométrico: PK 23+350, P.K. 450,390, Kms. 4,800, punto kilométrico 15+042...
PK = re.compile(
    r"(?i:\bp\.?\s?p?\.?\s?k\.?\s?k?\.?|\bkms?\.?|\bkil[oó]metros?|\bpunto kilom[eé]trico)"
    r"\s*(?:n[º°o]\s*)?(\d{1,3})(?![\d])")
# Siglas que parecen carreteras y no lo son
NO_CARRETERA = {"COVID", "LOTE", "RD", "UNE", "ISO", "EXP", "REF", "CPV", "NUM", "TM", "AT", "BT", "MT",
                "LAT", "LAMT", "LSMT", "ST", "CT", "SE", "UTE", "FV", "PFOT", "RAT",
                # puntos kilométricos y líneas de ferrocarril
                "PK", "PP", "KM", "RFIG", "L", "LINEA"}


def palabras(nombre):
    return frozenset(p for p in re.findall(r"\w+", normalizar(nombre)) if p not in VACIAS)


def extraer_calle(titulo):
    """[grupo de vía, nombre, número] si el título nombra una sola vía, o None."""
    if titulo.isupper():
        titulo = titulo.title()
    if VARIAS.search(titulo):
        return None
    halladas = list(CALLE.finditer(titulo))
    if len(halladas) != 1:
        return None
    m = halladas[0]
    if OTRA_VIA.match(titulo[m.end():]):
        return None
    nombre = re.sub(rf"(?:\s+{CONECTOR})+$", "", m.group(2)).rstrip(".")
    grupo = GRUPO_DE.get(normalizar(m.group(1)).rstrip("."))
    if not grupo or not palabras(nombre):
        return None
    return [grupo, nombre, m.group(3) or ""]


def extraer_pk(titulo):
    """[carretera, km] del primer punto kilométrico del título y la carretera a la que se refiere.

    La carretera es la nombrada justo antes del punto kilométrico (o, si no hay, justo después);
    si en ese tramo de texto aparecen dos distintas, no se sabe cuál es y se devuelve None.
    """
    titulo = " ".join(titulo.split())
    pk = PK.search(titulo)
    if not pk:
        return None
    vias = [(m.start(), f"{m.group(1)}-{m.group(2).upper()}") for m in CARRETERA.finditer(titulo)
            if m.group(1) not in NO_CARRETERA]
    antes = [c for inicio, c in vias if pk.start() - 90 <= inicio < pk.start()]
    despues = [c for inicio, c in vias if pk.end() <= inicio <= pk.end() + 40]
    cercanas = antes[-1:] if antes else despues[:1]
    if not cercanas or len(set(antes or despues)) > 1:
        return None
    return [cercanas[0], int(pk.group(1))]


def partir_linea(linea):
    """Separa una línea de dirección en [grupo de vía o "", nombre, número]."""
    linea = re.sub(r"(?i)\bs/?n\b", "", linea)
    m = re.match(r"\s*([^\W\d]+\.?/?|c/)\s+(.*)", linea)
    grupo = ""
    if m and GRUPO_DE.get(normalizar(m.group(1)).rstrip(".")):
        grupo, linea = GRUPO_DE[normalizar(m.group(1)).rstrip(".")], m.group(2)
    numero = re.search(r"(?:,|\s)\s*(?:n\.?\s?[º°o]\.?\s*)?(\d{1,4})\b", linea)
    nombre = linea[:numero.start()] if numero else linea.split(",")[0]
    return [grupo, nombre.strip(" ,."), numero.group(1) if numero else ""]


def nombre_de(candidato):
    """Palabras del nombre de la vía de un resultado de CartoCiudad."""
    texto = candidato.get("address", "").split(",")[0]
    tipo = candidato.get("tip_via") or ""
    if tipo and normalizar(texto).startswith(normalizar(tipo) + " "):
        texto = texto[len(tipo):]
    if candidato.get("type") == "portal":
        texto = re.sub(r"\s+\d+\s*\w?$", "", texto.strip())
    return palabras(texto)


def coincide(candidato, ine, grupo, buscadas):
    tipo = GRUPO_DE.get(normalizar(candidato.get("tip_via") or ""))
    return (candidato.get("muniCode") == ine
            and candidato.get("type") in ("portal", "callejero")
            and (not grupo or tipo == grupo)
            and nombre_de(candidato) == buscadas)


def distancia_km(a, b):
    return math.hypot((a[0] - b[0]) * 111, (a[1] - b[1]) * 111 * math.cos(math.radians(a[0])))


class Callejero:
    def __init__(self, cache):
        self.cache = cache
        self.consultas = 0

    def _pedir(self, servicio, **parametros):
        url = API + servicio + "?" + urllib.parse.urlencode(parametros)
        peticion = urllib.request.Request(url, headers={"User-Agent": "mapa-licitaciones/1.0"})
        for intento in range(3):
            try:
                with urllib.request.urlopen(peticion, timeout=30) as respuesta:
                    self.consultas += 1
                    return json.loads(respuesta.read().decode("utf-8") or "null")
            except (OSError, ValueError):
                if intento == 2:
                    raise
                time.sleep(2 * (intento + 1))

    def via(self, ine, municipio, grupo, nombre, numero):
        """(lat, lon, "portal" | "calle") de una vía del municipio, o None."""
        buscadas = palabras(nombre)
        tipo = next(iter(GRUPOS_VIA[grupo])) if grupo else ""
        consulta = f"{tipo} {nombre} {numero}".strip() + f", {municipio}"
        validos = [c for c in self._pedir("candidates", q=consulta, limit=15) or []
                   if coincide(c, ine, grupo, buscadas)]
        if numero:
            portales = [c for c in validos if c["type"] == "portal"
                        and str(c.get("portalNumber")) == numero and c.get("lat")]
            puntos = [(c["lat"], c["lng"]) for c in portales]
            if puntos and all(distancia_km(puntos[0], p) < 0.3 for p in puntos):
                return (*puntos[0], "portal")
        calles = {c["id"]: c for c in validos if c["type"] == "callejero"}
        if len(calles) != 1:  # ninguna o varias vías con ese nombre en el municipio
            return None
        calle = next(iter(calles.values()))
        hallada = self._pedir("find", q=calle["address"], type="callejero", id=calle["id"]) or {}
        if hallada.get("lat"):
            return hallada["lat"], hallada["lng"], "calle"
        return None

    def punto_kilometrico(self, codigo, km, provincias):
        validos = []
        for c in self._pedir("candidates", q=f"{codigo} {km}", limit=10) or []:
            via, _, resto = c.get("address", "").partition(" km ")
            if (c.get("type") == "portal" and via.strip().upper() == codigo
                    and c.get("portalNumber") == km
                    and (not provincias or c.get("provinceCode") in provincias)
                    and c.get("lat")):
                validos.append((c["lat"], c["lng"]))
        if validos and all(distancia_km(validos[0], p) < 2 for p in validos):
            return (*validos[0], "pk")
        return None

    def buscar(self, clave, funcion, *argumentos):
        """Consulta con caché. Devuelve el resultado o None; lanza OSError si falla la red."""
        if clave not in self.cache:
            resultado = funcion(*argumentos)
            self.cache[clave] = list(resultado) if resultado else None
        return self.cache[clave]


ETIQUETAS = {
    ("c", "portal"): "dirección exacta (según el título)",
    ("c", "calle"): "calle (según el título)",
    ("d", "portal"): "dirección exacta del lugar de ejecución",
    ("d", "calle"): "calle del lugar de ejecución",
    ("k", "pk"): "punto kilométrico (según el título)",
    ("s", "portal"): "sede del organismo (dirección exacta)",
    ("s", "calle"): "sede del organismo (su calle)",
}


def tareas(registro):
    """Búsquedas posibles de un registro, en orden de preferencia: (tipo, clave, función, args)."""
    g = registro.get("_geo") or {}
    ine, municipio = g.get("i"), g.get("m")
    # Calle del título y dirección declarada de la obra; luego carretera; al final, la sede
    for tipo in ("c", "d", "k", "s"):
        if tipo == "k":
            # Se saca del título en cada ejecución; la provincia acota la búsqueda si se conoce.
            # Sin provincia vale solo si todos los resultados caen en el mismo sitio
            carretera = extraer_pk(registro.get("titulo", ""))
            if carretera:
                codigo, km = carretera
                provincias = g.get("p") or ([ine[:2]] if ine else [])
                yield ("k", f"k|{','.join(provincias)}|{codigo}|{km}", "punto_kilometrico",
                       (codigo, km, provincias))
            continue
        if tipo not in g or not ine:
            continue
        grupo, nombre, numero = g[tipo] if tipo == "c" else partir_linea(g[tipo])
        if not palabras(nombre):
            continue
        clave = f"v|{ine}|{grupo}|{' '.join(sorted(palabras(nombre)))}|{numero}"
        yield tipo, clave, "via", (ine, municipio, grupo, nombre, numero)


def precisar(registros, cache, segundos, prioridad):
    """Mejora la ubicación de los registros que lo permitan. Devuelve un resumen."""
    callejero = Callejero(cache)
    fin = time.time() + segundos
    mejorados = pendientes = fallos_seguidos = 0
    for registro in sorted(registros, key=prioridad):
        for tipo, clave, metodo, argumentos in tareas(registro):
            if clave not in cache:
                if time.time() > fin or fallos_seguidos >= 20:
                    pendientes += 1
                    break
                try:
                    callejero.buscar(clave, getattr(callejero, metodo), *argumentos)
                    fallos_seguidos = 0
                except (OSError, ValueError):
                    fallos_seguidos += 1
                    continue
            resultado = cache[clave]
            if resultado:
                registro["lat"], registro["lon"] = round(resultado[0], 5), round(resultado[1], 5)
                registro["precision"] = ETIQUETAS[(tipo, resultado[2])]
                mejorados += 1
                break
    return {"mejorados": mejorados, "pendientes": pendientes, "consultas": callejero.consultas,
            "sin_servicio": fallos_seguidos >= 20}
