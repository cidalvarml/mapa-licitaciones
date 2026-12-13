"""Descarga licitaciones de la Plataforma de Contratación y genera los datos del mapa.

Solo usa la biblioteca estándar. Uso:
    python scripts/actualizar.py [--dias 45] [--max-paginas 400]
"""
import argparse
import io
import json
import sys
import time
import unicodedata
import urllib.request
import zipfile
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SALIDA = RAIZ / "web" / "data" / "licitaciones.json"
CACHE = RAIZ / ".cache"
GEONAMES_URL = "https://download.geonames.org/export/zip/ES.zip"
BASE = "https://contrataciondelestado.es/sindicacion/"
FUENTES = {
    # Perfiles de contratante alojados en la Plataforma estatal
    "plataforma": BASE + "sindicacion_643/licitacionesPerfilesContratanteCompleto3.atom",
    # Licitaciones agregadas desde las plataformas autonómicas
    "agregadas": BASE + "sindicacion_1044/PlataformasAgregadasSinMenores.atom",
}
# Arquitectura, ingeniería, urbanismo y servicios relacionados con la construcción
CPV_TECNICOS = ("710", "712", "713", "714", "715")
# Días sin novedades tras los que un expediente sale del mapa
CONSERVAR_ABIERTAS = 365
CONSERVAR_CERRADAS = 90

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


def local(elem):
    return elem.tag.rsplit("}", 1)[-1]


def hijos(elem, nombre):
    return [] if elem is None else [h for h in elem if local(h) == nombre]


def ruta(elem, camino):
    for nombre in camino.split("/"):
        encontrados = hijos(elem, nombre)
        if not encontrados:
            return None
        elem = encontrados[0]
    return elem


def texto(elem, camino):
    e = ruta(elem, camino)
    return (e.text or "").strip() if e is not None else ""


def normalizar(nombre):
    nombre = unicodedata.normalize("NFKD", nombre or "")
    nombre = "".join(c for c in nombre if not unicodedata.combining(c)).lower().strip()
    if "," in nombre:  # "Coruña, A" -> "A Coruña"
        base, articulo = nombre.split(",", 1)
        nombre = f"{articulo.strip()} {base.strip()}"
    return " ".join(nombre.replace("-", " ").split())


def descargar(url, intentos=4):
    peticion = urllib.request.Request(url, headers={"User-Agent": "mapa-licitaciones/1.0"})
    for i in range(intentos):
        try:
            with urllib.request.urlopen(peticion, timeout=180) as respuesta:
                return respuesta.read()
        except OSError:
            if i == intentos - 1:
                raise
            time.sleep(5 * (i + 1))


class Geocodificador:
    def __init__(self, filas):
        cp, lugar, provincia = defaultdict(list), defaultdict(list), defaultdict(list)
        for f in filas:
            codigo, punto, prov = f[1], (float(f[9]), float(f[10])), f[1][:2]
            cp[codigo].append(punto)
            provincia[prov].append(punto)
            for nombre in {f[2], f[7]}:  # localidad y municipio
                for variante in nombre.split("/"):
                    if variante:
                        lugar[(prov, normalizar(variante))].append(punto)
        self.cp = {k: self._centro(v) for k, v in cp.items()}
        self.lugar = {k: self._centro(v) for k, v in lugar.items()}
        self.provincia = {k: self._centro(v) for k, v in provincia.items()}

    @staticmethod
    def _centro(puntos):
        return (sum(p[0] for p in puntos) / len(puntos),
                sum(p[1] for p in puntos) / len(puntos))

    @classmethod
    def cargar(cls):
        fichero = CACHE / "ES.zip"
        if not fichero.exists():
            CACHE.mkdir(exist_ok=True)
            fichero.write_bytes(descargar(GEONAMES_URL))
        with zipfile.ZipFile(io.BytesIO(fichero.read_bytes())) as z:
            lineas = z.read("ES.txt").decode("utf-8").splitlines()
        return cls([l.split("\t") for l in lineas if l])

    def _municipio(self, direccion, prov):
        """Devuelve el punto de una dirección si cae en la provincia indicada."""
        codigo = texto(direccion, "PostalZone")
        if codigo in self.cp and (prov is None or codigo[:2] == prov):
            return self.cp[codigo]
        ciudad = normalizar(texto(direccion, "CityName"))
        if ciudad and prov:
            return self.lugar.get((prov, ciudad))
        return None

    def situar(self, nuts, direccion_obra, direccion_organo):
        """Devuelve (lat, lon, precisión) o None."""
        prov = PROVINCIA_NUTS.get(nuts)
        # Con solo comunidad autónoma, las provincias posibles son las de ese prefijo
        posibles = {v for k, v in PROVINCIA_NUTS.items() if nuts and k.startswith(nuts)}
        for direccion in (direccion_obra, direccion_organo):
            if direccion is None:
                continue
            candidata = prov
            if candidata is None:
                candidata = texto(direccion, "PostalZone")[:2] or None
                if posibles and candidata not in posibles:
                    continue
            punto = self._municipio(direccion, candidata)
            if punto:
                return (*punto, "municipio")
        if nuts in ISLAS:
            return (*ISLAS[nuts], "provincia")
        if prov in self.provincia:
            return (*self.provincia[prov], "provincia")
        if len(nuts) > 2 and posibles:
            centros = [self.provincia[p] for p in posibles if p in self.provincia]
            if centros:
                return (*self._centro(centros), "comunidad")
        return None


def interesa(tipo, cpvs):
    """Obras (3) siempre; servicios (2) solo si son técnicos."""
    return tipo == "3" or (tipo == "2" and any(c.startswith(CPV_TECNICOS) for c in cpvs))


def leer_entrada(entrada, geo):
    carpeta = ruta(entrada, "ContractFolderStatus")
    proyecto = ruta(carpeta, "ProcurementProject")
    if proyecto is None:
        return None
    lotes = [ruta(l, "ProcurementProject") for l in hijos(carpeta, "ProcurementProjectLot")]
    cpvs = []
    for p in [proyecto, *[l for l in lotes if l is not None]]:
        for c in hijos(p, "RequiredCommodityClassification"):
            cpvs.append(texto(c, "ItemClassificationCode"))
    tipo = texto(proyecto, "TypeCode")
    if not interesa(tipo, cpvs):
        return None

    lugar = ruta(proyecto, "RealizedLocation")
    if lugar is None:
        lugar = next((ruta(l, "RealizedLocation") for l in lotes
                      if l is not None and ruta(l, "RealizedLocation") is not None), None)
    nuts = texto(lugar, "CountrySubentityCode")
    organo = ruta(carpeta, "LocatedContractingParty/Party")
    punto = geo.situar(nuts, ruta(lugar, "Address"), ruta(organo, "PostalAddress"))
    enlace = ruta(entrada, "link")
    importe = (texto(proyecto, "BudgetAmount/TaxExclusiveAmount")
               or texto(proyecto, "BudgetAmount/EstimatedOverallContractAmount"))
    return {
        "titulo": texto(entrada, "title"),
        "organo": texto(organo, "PartyName/Name"),
        "expediente": texto(carpeta, "ContractFolderID"),
        "estado": texto(carpeta, "ContractFolderStatusCode"),
        "tipo": "obras" if tipo == "3" else "tecnicos",
        "importe": float(importe) if importe else None,
        "plazo": texto(carpeta, "TenderingProcess/TenderSubmissionDeadlinePeriod/EndDate"),
        "lugar": texto(lugar, "Address/CityName") or texto(lugar, "CountrySubentity"),
        "url": enlace.get("href", "") if enlace is not None else "",
        "actualizado": texto(entrada, "updated"),
        "lat": round(punto[0], 5) if punto else None,
        "lon": round(punto[1], 5) if punto else None,
        "precision": punto[2] if punto else None,
    }


def fecha(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def vigente(registro, ahora):
    cerrada = registro["estado"] in ("ADJ", "RES", "ANUL")
    dias = CONSERVAR_CERRADAS if cerrada else CONSERVAR_ABIERTAS
    return fecha(registro["actualizado"]) >= ahora - timedelta(days=dias)


def aplicar_pagina(contenido, registros, borrados, geo):
    """Incorpora una página Atom. Devuelve (siguiente_url, fecha_más_reciente, fecha_más_antigua)."""
    raiz = ET.fromstring(contenido)
    siguiente, fechas = None, []
    for elem in raiz:
        nombre = local(elem)
        if nombre == "link" and elem.get("rel") == "next":
            siguiente = elem.get("href")
        elif nombre == "deleted-entry":
            clave, cuando = elem.get("ref"), elem.get("when")
            if clave and cuando:
                borrados[clave] = max(fecha(cuando), borrados.get(clave, fecha(cuando)))
        elif nombre == "entry":
            clave, actualizado = texto(elem, "id"), texto(elem, "updated")
            fechas.append(fecha(actualizado))
            previo = registros.get(clave)
            if previo and fecha(previo["actualizado"]) >= fecha(actualizado):
                continue
            registro = leer_entrada(elem, geo)
            if registro:
                registros[clave] = registro
            else:
                registros.pop(clave, None)
    return siguiente, max(fechas, default=None), min(fechas, default=None)


def recorrer(nombre, url, desde, registros, borrados, geo, max_paginas):
    """Lee páginas de la más nueva a la más antigua hasta llegar a `desde`."""
    mas_reciente = None
    for pagina in range(1, max_paginas + 1):
        siguiente, maxima, minima = aplicar_pagina(descargar(url), registros, borrados, geo)
        if maxima and (mas_reciente is None or maxima > mas_reciente):
            mas_reciente = maxima
        print(f"[{nombre}] página {pagina}: hasta {minima:%Y-%m-%d %H:%M}, "
              f"{len(registros)} registros" if minima else f"[{nombre}] página {pagina}: vacía",
              flush=True)
        if not siguiente or (maxima and maxima < desde):
            return mas_reciente, True
        url = siguiente
    return mas_reciente, False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dias", type=int, default=45, help="días a cargar la primera vez")
    parser.add_argument("--max-paginas", type=int, default=400, help="tope por fuente")
    args = parser.parse_args()

    previo = json.loads(SALIDA.read_text(encoding="utf-8")) if SALIDA.exists() else {}
    registros = {r.pop("id"): r for r in previo.get("licitaciones", [])}
    marcas = previo.get("marcas", {})
    borrados, errores = {}, []
    ahora = datetime.now(timezone.utc)
    geo = Geocodificador.cargar()

    for nombre, url in FUENTES.items():
        if nombre in marcas:  # un día de solape por si hubo publicaciones tardías
            desde = fecha(marcas[nombre]) - timedelta(days=1)
        else:
            desde = ahora - timedelta(days=args.dias)
        try:
            mas_reciente, completo = recorrer(
                nombre, url, desde, registros, borrados, geo, args.max_paginas)
        except (OSError, ET.ParseError) as error:
            errores.append(f"{nombre}: {error}")
            continue
        if not completo:
            print(f"AVISO: {nombre} alcanzó el tope de páginas; historial incompleto")
        if mas_reciente:
            marcas[nombre] = mas_reciente.isoformat()

    if len(errores) == len(FUENTES):
        sys.exit("No se pudo leer ninguna fuente: " + "; ".join(errores))

    for clave, cuando in borrados.items():
        if clave in registros and cuando >= fecha(registros[clave]["actualizado"]):
            del registros[clave]
    lista = [{"id": k, **v} for k, v in registros.items() if vigente(v, ahora)]
    lista.sort(key=lambda r: fecha(r["actualizado"]), reverse=True)

    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    SALIDA.write_text(json.dumps(
        {"generado": ahora.isoformat(), "marcas": marcas, "licitaciones": lista},
        ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    sin_punto = sum(r["lat"] is None for r in lista)
    print(f"{len(lista)} licitaciones guardadas ({sin_punto} sin ubicación)")
    for error in errores:
        print("AVISO: fuente con error:", error)


if __name__ == "__main__":
    main()
