"""Situar una licitación en el mapa a partir de su título y sus direcciones."""
import math
import re
import unicodedata
from collections import defaultdict

PROVINCIA_NUTS = {
    "ES111": "15", "ES112": "27", "ES113": "32", "ES114": "36", "ES120": "33",
    "ES130": "39", "ES211": "01", "ES212": "20", "ES213": "48", "ES220": "31",
    "ES230": "26", "ES241": "22", "ES242": "44", "ES243": "50", "ES300": "28",
    "ES411": "05", "ES412": "09", "ES413": "24", "ES414": "34", "ES415": "37",
    "ES416": "40", "ES417": "42", "ES418": "47", "ES419": "49", "ES421": "02",
    "ES422": "13", "ES423": "16", "ES424": "19", "ES425": "45", "ES431": "06",
    "ES432": "10", "ES511": "08", "ES512": "17", "ES513": "25", "ES514": "43",
    "ES521": "03", "ES522": "12", "ES523": "46", "ES531": "07", "ES532": "07",
    "ES533": "07", "ES611": "04", "ES612": "11", "ES613": "14", "ES614": "18",
    "ES615": "21", "ES616": "23", "ES617": "29", "ES618": "41", "ES620": "30",
    "ES630": "51", "ES640": "52", "ES703": "38", "ES704": "35", "ES705": "35",
    "ES706": "38", "ES707": "38", "ES708": "35", "ES709": "38",
}
# Las provincias con varias islas necesitan un centro por isla
ISLAS = {
    "ES531": (38.98, 1.43), "ES532": (39.62, 2.99), "ES533": (39.97, 4.08),
    "ES703": (27.74, -18.02), "ES704": (28.40, -14.00), "ES705": (27.96, -15.59),
    "ES706": (28.12, -17.23), "ES707": (28.68, -17.86), "ES708": (29.04, -13.63),
    "ES709": (28.29, -16.56),
}
NOMBRES_PROVINCIA = {
    "01": "alava|araba", "02": "albacete", "03": "alicante|alacant", "04": "almeria",
    "05": "avila", "06": "badajoz", "07": "baleares|islas baleares|illes balears",
    "08": "barcelona", "09": "burgos", "10": "caceres", "11": "cadiz",
    "12": "castellon|castello", "13": "ciudad real", "14": "cordoba",
    "15": "a coruna|la coruna", "16": "cuenca", "17": "girona|gerona", "18": "granada",
    "19": "guadalajara", "20": "guipuzcoa|gipuzkoa", "21": "huelva", "22": "huesca",
    "23": "jaen", "24": "leon", "25": "lleida|lerida", "26": "la rioja", "27": "lugo",
    "28": "madrid", "29": "malaga", "30": "murcia", "31": "navarra|nafarroa",
    "32": "ourense|orense", "33": "asturias", "34": "palencia", "35": "las palmas",
    "36": "pontevedra", "37": "salamanca", "38": "santa cruz de tenerife",
    "39": "cantabria", "40": "segovia", "41": "sevilla", "42": "soria",
    "43": "tarragona", "44": "teruel", "45": "toledo", "46": "valencia",
    "47": "valladolid", "48": "vizcaya|bizkaia", "49": "zamora", "50": "zaragoza",
    "51": "ceuta", "52": "melilla",
}
PROVINCIAS = {n: codigo for codigo, nombres in NOMBRES_PROVINCIA.items()
              for n in nombres.split("|")}

# Palabras tras las cuales lo que sigue es claramente un lugar
MARCAS_MUNICIPIO = re.compile(
    r"\b(?:municipios?|t[eé]rminos? municipal(?:es)?|localidad(?:es)?|ciudad|villa|concellos?|ayuntamientos?|"
    r"puerto|aeropuerto) de(?:l)? "
    r"|(?:\bT\. ?M\.|\bTM\b|\bt[eé]rminos? municipal(?:es)?:) ?(?:de )?", re.IGNORECASE)
MARCA_PROVINCIA = re.compile(r"\bprovincias? de ", re.IGNORECASE)
MARCA_EN = re.compile(r"\ben ", re.IGNORECASE)
MARCA_DE = re.compile(r"\b(?:de|del) ", re.IGNORECASE)
PARENTESIS = re.compile(r"\(([^()]{3,40})\)")
PALABRA = re.compile(r"[^\W\d_]+(?:['’·][^\W\d_]+)*")
# Si aparecen justo antes, el nombre es una calle o un edificio, no un municipio
NO_ES_LUGAR = {"calle", "avenida", "avda", "av", "plaza", "paseo", "camino", "ronda",
               "colegio", "ceip", "cp", "ies", "virgen", "san", "santa"}
# Municipios cuyo nombre es una palabra corriente en los títulos
AMBIGUOS = {"obra", "obras", "centro", "real", "materia", "parte", "total", "fase",
            "zona", "base", "salud", "campo", "puerta", "torre", "villa", "mayor"}


def normalizar(nombre):
    nombre = unicodedata.normalize("NFKD", nombre or "")
    nombre = "".join(c for c in nombre if not unicodedata.combining(c)).lower().strip()
    if "," in nombre:  # "Coruña, A" -> "A Coruña"
        base, articulo = nombre.split(",", 1)
        nombre = f"{articulo.strip()} {base.strip()}"
    return " ".join(nombre.replace("-", " ").split())


CONECTORES = {"de", "del", "la", "las", "los", "el", "y"}
# "Diputación de Badajoz" no dice dónde está la obra
NO_ES_LUGAR |= {"diputacion", "provincial", "universidad", "plan", "comunidad"}


def candidatos(resto):
    """Posibles topónimos al principio de `resto`, del más largo al más corto."""
    if not resto[:1].isupper():
        return []
    palabras, fin = [], 0
    for m in PALABRA.finditer(resto):
        if m.start() > fin + 1 or len(palabras) == 6:  # puntuación: se acabó el nombre
            break
        palabras.append(m.group())
        fin = m.end()
    return [normalizar(" ".join(palabras[:n])) for n in range(len(palabras), 0, -1)
            if palabras[n - 1].lower() not in CONECTORES
            and (n == len(palabras) or palabras[n].lower() not in ("de", "del"))]


def finales(antes):
    """Posibles topónimos justo antes de un paréntesis, del más largo al más corto."""
    palabras = list(PALABRA.finditer(antes))[-5:]
    if not palabras or antes[palabras[-1].end():].strip():
        return []
    return [normalizar(antes[m.start():]) for m in palabras if m.group()[:1].isupper()]


# "Valle de Valderredible" es el municipio Valderredible; "Valle de Valdebezana" sí se llama así
PREFIJOS = ("valle de ", "vall de ", "concejo de ", "parroquia de ", "villa de ", "ciudad de ")
# Una lista de municipios acaba en el primer punto, paréntesis o "en <provincia>"
FIN_LISTA = re.compile(r"[.;:(]|\s(?:en|de) (?:la )?(?:provincia|comunidad)\b", re.IGNORECASE)
SEPARA_LISTA = re.compile(r",\s*")
Y_LISTA = re.compile(r"\s+(?:y|e|i)\s+")


def nombre_de_municipio(nombre, municipios):
    """El nombre tal cual si es un municipio; si no, sin prefijos como "Valle de"."""
    if nombre in municipios:
        return nombre
    for prefijo in PREFIJOS:
        if nombre.startswith(prefijo) and nombre[len(prefijo):] in municipios:
            return nombre[len(prefijo):]
    return nombre


def distancia_km(a, b):
    """Distancia aproximada en km entre dos puntos (lat, lon); basta para comparar."""
    dy = (a[0] - b[0]) * 111.2
    dx = (a[1] - b[1]) * 111.2 * math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot(dx, dy)


def centro(puntos):
    return (sum(p[0] for p in puntos) / len(puntos),
            sum(p[1] for p in puntos) / len(puntos))


def corregir_coordenadas(filas, volcado):
    """Sustituye las coordenadas de la tabla postal, a menudo estimadas, por las del pueblo.

    `filas` son las de la tabla de códigos postales y `volcado` las del listado de
    localidades de GeoNames. La tabla postal atribuye algunos pueblos al municipio
    equivocado, así que manda el nombre dentro de la provincia y, después, el código del INE.
    """
    pueblos, en_provincia, mayor, municipal = {}, defaultdict(dict), {}, {}
    for f in volcado:
        clase, codigo, provincia, ine = f[6], f[7], f[11], f[12]
        if not ine:
            continue
        punto = (f[4], f[5])
        if codigo == "ADM3":
            municipal[ine] = (punto, f[1])
        elif clase == "P":
            habitantes = int(f[14] or 0)
            for nombre in {normalizar(n) for n in [f[1], *f[3].split(",")]}:
                if habitantes >= pueblos.get((ine, nombre), (-1, None))[0]:
                    pueblos[(ine, nombre)] = (habitantes, punto)
                en_provincia[(provincia, nombre)][ine] = punto
            if habitantes > mayor.get(ine, (0, None))[0]:
                mayor[ine] = (habitantes, punto)

    for f in filas:
        localidad, provincia, municipio, ine = f[2], f[6], f[7], f[8]
        nombres = [normalizar(n) for n in localidad.split("/")]
        punto = next((pueblos[(ine, n)][1] for n in nombres if (ine, n) in pueblos), None)
        if not punto:
            # Un solo pueblo con ese nombre en la provincia: la tabla erró de municipio
            opciones = next((en_provincia[(provincia, n)] for n in nombres
                             if len(en_provincia.get((provincia, n), {})) == 1), None)
            if opciones:
                (ine, punto), = opciones.items()
                municipio = municipal.get(ine, (None, municipio))[1]
        if not punto:
            punto = next((pueblos[(ine, normalizar(n))][1] for n in municipio.split("/")
                          if (ine, normalizar(n)) in pueblos), None)
            punto = punto or mayor.get(ine, (0, None))[1] or municipal.get(ine, (None,))[0]
        yield [*f[:7], municipio, ine, *punto, *f[11:]] if punto else f


MUNI_TITULO = "centro del municipio (según el título)"
MUNI_OBRA = "centro del municipio (lugar de ejecución declarado)"
MUNI_AYUNTAMIENTO = "centro del municipio (ayuntamiento que contrata)"
SEDE_MUNI = "sede del organismo (centro de su municipio)"
PROV_TITULO = "centro de la provincia (según el título)"
PROVINCIA = "centro de la provincia"
COMUNIDAD = "centro de la comunidad autónoma"
# Órganos de un ayuntamiento: la obra es de ese municipio
AYUNTAMIENTO = re.compile(r"(?i)\b(ayuntamiento|ajuntament|concello|udala|alcald[ií]a)\b")


class Geocodificador:
    def __init__(self, filas):
        cp, lugar, municipio = defaultdict(list), defaultdict(list), defaultdict(list)
        provincia = defaultdict(list)
        cabecera = defaultdict(list)  # filas cuya localidad da nombre al municipio
        self.lugar_ine, self.nombre_ine, ines_cp = {}, {}, defaultdict(set)
        for f in filas:
            codigo, punto, prov = f[1], (float(f[9]), float(f[10])), f[1][:2]
            cp[codigo].append(punto)
            ines_cp[codigo].add(f[8])
            self.nombre_ine.setdefault(f[8], f[7].split("/")[0])
            for nombre in {f[2], f[7]}:
                for variante in nombre.split("/"):
                    if variante:
                        self.lugar_ine[(prov, normalizar(variante))] = f[8]
            provincia[prov].append(punto)
            for nombre in {f[2], f[7]}:  # localidad y municipio
                for variante in nombre.split("/"):
                    if variante:
                        lugar[(prov, normalizar(variante))].append(punto)
            localidades = {normalizar(v) for v in f[2].split("/")}
            for variante in f[7].split("/"):
                if variante:
                    municipio[(normalizar(variante), prov)].append(punto)
                    if normalizar(variante) in localidades:
                        cabecera[(normalizar(variante), prov)].append(punto)
        self.cp = {k: centro(v) for k, v in cp.items()}
        self.cp_ine = {k: next(iter(v)) for k, v in ines_cp.items() if len(v) == 1}
        self.lugar = {k: centro(v) for k, v in lugar.items()}
        self.lugar.update({(p, n): centro(v) for (n, p), v in cabecera.items()})
        self.provincia = {k: centro(v) for k, v in provincia.items()}
        self.municipios = defaultdict(dict)
        for (nombre, prov), puntos in municipio.items():
            self.municipios[nombre][prov] = centro(cabecera.get((nombre, prov)) or puntos)

    def fijar_municipios(self, volcado):
        """Toma la posición de cada municipio del listado oficial, por encima de la tabla postal."""
        pueblos = defaultdict(list)
        for f in volcado:
            if f[6] == "P" and f[12]:
                nombres = {normalizar(n) for n in [f[1], *f[3].split(",")]}
                pueblos[f[12]].append((int(f[14] or 0), nombres, (float(f[4]), float(f[5]))))
        for f in volcado:
            if f[7] != "ADM3" or not f[12]:
                continue
            ine, nombres = f[12], [normalizar(n) for n in f[1].split("/")]
            oficial = (float(f[4]), float(f[5]))

            def lejania(pueblo):
                return ((pueblo[2][0] - oficial[0]) ** 2 + (pueblo[2][1] - oficial[1]) ** 2) ** 0.5

            # El pueblo que da nombre al municipio (el más céntrico si hay varios); si no,
            # el más poblado, salvo que caiga lejos (unos 15 km) y el dato sea dudoso
            homonimos = [p for p in pueblos[ine] if p[1] & set(nombres)]
            poblado = max((p for p in pueblos[ine] if p[0]), key=lambda p: p[0], default=None)
            if homonimos:
                punto = min(homonimos, key=lejania)[2]
            elif poblado and lejania(poblado) < 0.15:
                punto = poblado[2]
            else:
                punto = oficial
            self.nombre_ine[ine] = f[1].split("/")[0]
            for nombre in nombres:
                # El código del INE empieza por el de la provincia
                self.municipios[nombre][ine[:2]] = punto
                self.lugar[(ine[:2], nombre)] = punto
                self.lugar_ine[(ine[:2], nombre)] = ine

    def _buscar(self, marca, titulo, lista=False, primero=False):
        """Recorre los topónimos que siguen a cada aparición de la marca.

        Con `lista`, tras "términos municipales de A, B y C" recorre A, B y C por orden; con
        `primero`, solo A (sin "Valle de" si hace falta): si A no se reconoce, mejor otras pistas
        que el segundo de la lista.
        """
        for m in marca.finditer(titulo):
            anterior = {normalizar(p) for p in PALABRA.findall(titulo[:m.start()])[-2:]}
            resto = titulo[m.end():]
            trozos = [resto]
            if lista:
                fin = FIN_LISTA.search(resto)
                trozos = SEPARA_LISTA.split(resto[:fin.start()] if fin else resto)
            for trozo in trozos:
                # "Quintana y Congosto" es un municipio; "Arija y Santa Gadea", dos
                partes = Y_LISTA.split(trozo.strip()) if lista and not primero else [trozo]
                nombres = candidatos(trozo.strip()) + [n for p in partes[1:] for n in candidatos(p)]
                if lista and not nombres:  # la lista acaba donde deja de haber nombres propios
                    break
                for nombre in nombres:
                    yield nombre, anterior
                if primero:
                    break

    def _del_titulo(self, titulo, prov_declarada):
        """Devuelve (punto, "municipio" | "provincia", código INE) si el título nombra un lugar."""
        if titulo.isupper():  # los títulos en mayúsculas se tratan como nombres propios
            titulo = titulo.title()
        parentesis = [normalizar(t) for t in PARENTESIS.findall(titulo)]
        prov = next((PROVINCIAS[p] for p in parentesis if p in PROVINCIAS), None)
        if prov is None:
            prov = next((PROVINCIAS[n] for n, _ in self._buscar(MARCA_PROVINCIA, titulo)
                         if n in PROVINCIAS), None)

        def municipio(nombre, unico_vale):
            nombre = nombre_de_municipio(nombre, self.municipios)
            opciones = self.municipios.get(nombre)
            if not opciones or nombre in AMBIGUOS:
                return None
            for preferida in (prov, prov_declarada):
                if preferida in opciones:
                    return opciones[preferida], "municipio", self.lugar_ine.get((preferida, nombre))
            # Cambiar de provincia sin más pistas solo si la declarada es Madrid o ninguna
            if (unico_vale and prov is None and prov_declarada in (None, "28")
                    and len(opciones) == 1):
                (unica, punto), = opciones.items()
                return punto, "municipio", self.lugar_ine.get((unica, nombre))
            return None

        for m in PARENTESIS.finditer(titulo):
            if normalizar(m.group(1)) in PROVINCIAS:
                for nombre in finales(titulo[:m.start()]):
                    hallado = municipio(nombre, False)
                    if hallado:
                        return hallado
        if prov is None:
            # "términos municipales de Torrent, Aldaia y Picassent": hay dos Torrent, pero los
            # demás de la lista solo están en Valencia, así que es el de Valencia
            unicas = set()
            for nombre, _ in self._buscar(MARCAS_MUNICIPIO, titulo, lista=True):
                opciones = self.municipios.get(nombre_de_municipio(nombre, self.municipios), {})
                if len(opciones) == 1:
                    unicas |= set(opciones)
            # sin contradecir la provincia declarada (Madrid o ninguna, como en `municipio`)
            if len(unicas) == 1 and (prov_declarada in (None, "28") or unicas == {prov_declarada}):
                prov = unicas.pop()
        for marca in (MARCAS_MUNICIPIO, MARCA_EN):
            for nombre, _ in self._buscar(marca, titulo, lista=marca is MARCAS_MUNICIPIO,
                                          primero=marca is MARCAS_MUNICIPIO):
                hallado = municipio(nombre, True)
                if hallado:
                    return hallado
        for nombre in parentesis:
            hallado = None if nombre in PROVINCIAS else municipio(nombre, prov is None)
            if hallado:
                return hallado
        # Un simple "de X" solo vale dentro de la provincia ya conocida
        for nombre, anterior in self._buscar(MARCA_DE, titulo):
            opciones = self.municipios.get(nombre, {})
            en_provincia = prov or prov_declarada
            if (en_provincia in opciones and not anterior & NO_ES_LUGAR
                    and nombre not in AMBIGUOS and nombre not in PROVINCIAS):
                return (opciones[en_provincia], "municipio",
                        self.lugar_ine.get((en_provincia, nombre)))

        if prov is None:
            prov = next((PROVINCIAS[n] for n, _ in self._buscar(MARCA_EN, titulo)
                         if n in PROVINCIAS), None)
        # Si la provincia del título coincide con la declarada, las direcciones afinan más
        if prov and prov != prov_declarada and prov in self.provincia:
            return self.provincia[prov], "provincia", None
        return None

    def _direccion(self, direccion, prov):
        """(punto, código INE) de una dirección (código postal, ciudad) dentro de la provincia."""
        codigo, ciudad = direccion
        en_provincia = codigo in self.cp and (prov is None or codigo[:2] == prov)
        provincia = prov or (codigo[:2] if en_provincia else None)
        clave = (provincia, normalizar(ciudad))
        if clave in self.lugar:
            return self.lugar[clave], self.lugar_ine.get(clave)
        if en_provincia:
            return self.cp[codigo], self.cp_ine.get(codigo)
        return None

    def situar(self, titulo, nuts, obra, organo, organismo=""):
        """Devuelve (lat, lon, precisión, código INE del municipio) o None.

        Orden: municipio que nombra el título; municipio del lugar de ejecución declarado;
        municipio del ayuntamiento que contrata; sede del organismo; provincia; comunidad.
        `obra` y `organo` son (código postal, ciudad).
        """
        prov = PROVINCIA_NUTS.get(nuts)
        hallado = self._del_titulo(titulo, prov)
        if hallado and hallado[1] == "municipio":
            return (*hallado[0], MUNI_TITULO, hallado[2])
        # Con solo comunidad autónoma, las provincias posibles son las de ese prefijo
        posibles = {v for k, v in PROVINCIA_NUTS.items() if nuts and k.startswith(nuts)}

        def en_zona(direccion):
            candidata = prov
            if candidata is None:
                candidata = direccion[0][:2] or None
                if posibles and candidata not in posibles:
                    return None
            return self._direccion(direccion, candidata)

        encontrado = en_zona(obra)
        if encontrado:
            return (*encontrado[0], MUNI_OBRA, encontrado[1])
        if hallado:
            return (*hallado[0], PROV_TITULO, None)
        encontrado = en_zona(organo)
        if encontrado:
            if AYUNTAMIENTO.search(organismo):
                return (*encontrado[0], MUNI_AYUNTAMIENTO, encontrado[1])
            return (*encontrado[0], SEDE_MUNI, encontrado[1])
        if nuts in ISLAS:
            return (*ISLAS[nuts], PROVINCIA, None)
        if prov in self.provincia:
            return (*self.provincia[prov], PROVINCIA, None)
        if len(nuts) > 2 and posibles:
            centros = [self.provincia[p] for p in posibles if p in self.provincia]
            if centros:
                return (*centro(centros), COMUNIDAD, None)
        return None
