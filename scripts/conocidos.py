"""Lugares conocidos (grandes estaciones, aeropuertos y puertos) con su punto exacto.

Si el título nombra uno ("estación de Madrid-Chamartín", "aeropuerto de Barajas", "puerto de
Algeciras"), el proyecto se pone en él y no en el centro del municipio. La lista, con los
nombres que identifica cada lugar, está en lugares_conocidos.json.
"""

import json
import re
import unicodedata
from pathlib import Path

from lugares import distancia_km

FICHERO = Path(__file__).with_name("lugares_conocidos.json")
ETIQUETA = "lugar conocido"

# Palabra que dice qué es el lugar y relleno que puede ir entre ella y el nombre
CONTEXTO = {
    "estacion": r"estacio(?:n|nes|ns)?",
    "aeropuerto": r"aero(?:puerto|port|porto)s?",
    "puerto": r"(?:puerto|port|porto)s?",
}
RELLENO = {
    "estacion": (r"(?:(?:de|del|la|el|d'|ferrocarril|tren|trenes|alta|velocidad|ave|"
                 r"cercanias|rodalies|viajeros|intermodal|central|ferroviaria|adif|renfe|"
                 r"y)[\s-]+)*"),
    "aeropuerto": r"(?:(?:de|del|internacional|adolfo|suarez)[\s-]+)*",
    "puerto": r"(?:de|del|d')[\s-]+",
}
# Tras el nombre no puede seguir otra palabra unida por guion ni "de ...":
# "estación de Valencia de Alcántara", "aeropuerto de Madrid-Cuatro Vientos"
FINAL = r"(?![\w'-]|\s+(?:de|del|d')\b)"
# Un nombre suelto ("Madrid-Chamartín") dentro de una línea o tramo es un extremo, no la obra
DE_LINEA = re.compile(r"\b(?:lineas?|tramos?|corredor|entre|trayecto|relacion|servicios?|bif|l[.-]?\s?\d{2,3})\b")
# "Línea Madrid-Chamartín - Barcelona-Estació de França": la estación es el final de la línea
EXTREMO = re.compile(r"(?:-|\ba)\s*$")
# La obra es en la estación cuando se habla de ella ("en la estación de", "Nueva estación de",
# al principio del título); "Valencia Estación del Norte" tras otra ciudad es un final de línea
ANTES_DE_ESTACION = re.compile(
    r"(?:^|[.:;,(\"'«“]|\b(?:la|las|el|los|en|de|del|al|y|e|i|nueva|nuevas|nuevo|antigua|futura))\s*$")
# Una estación o un nombre suelto pueden ser solo referencia de una obra en otro sitio: si el
# título ya la sitúa en un municipio, el lugar conocido tiene que estar cerca. "Aeropuerto de"
# y "puerto de" son el sitio de la obra aunque el municipio declarado sea otro.
MAXIMO_KM = 30
# Ubicaciones más exactas que un lugar conocido: no se tocan
EXACTAS = ("dirección exacta", "calle", "punto kilométrico")


def normalizar(texto):
    texto = unicodedata.normalize("NFKD", texto or "")
    texto = "".join(c for c in texto if not unicodedata.combining(c)).lower()
    return " ".join(texto.replace("’", "'").replace("–", "-").replace("—", "-").split())


def patron(nombre):
    return r"[\s-]+".join(re.escape(p) for p in nombre.split())


class Conocidos:
    def __init__(self, lugares=None):
        if lugares is None:
            lugares = json.loads(FICHERO.read_text(encoding="utf-8"))["lugares"]
        self.lugares = lugares
        self.busquedas = []  # (regex, {grupo: lugar}) con contexto y sin él
        for tipo, contexto in CONTEXTO.items():
            nombres = {}
            for lugar in lugares:
                if lugar["tipo"] == tipo:
                    for nombre in lugar["nombres"]:
                        nombres.setdefault(normalizar(nombre), lugar)
            orden = sorted(nombres, key=len, reverse=True)
            regex = re.compile(rf"\b{contexto}[\s-]+{RELLENO[tipo]}(?:{'|'.join(map(patron, orden))}){FINAL}")
            self.busquedas.append((regex, nombres, True))
        solos = {}
        for lugar in lugares:
            for nombre in lugar.get("solos", []):
                solos[normalizar(nombre)] = lugar
        orden = sorted(solos, key=len, reverse=True)
        self.solos = (re.compile(rf"\b(?:{'|'.join(map(patron, orden))}){FINAL}"), solos)

    def _de_coincidencia(self, texto, m, nombres):
        hallado = normalizar(re.sub(r"[\s-]+", " ", m.group()))
        for nombre in sorted(nombres, key=len, reverse=True):
            if hallado.endswith(nombre):
                return nombres[nombre]
        return None

    def buscar(self, titulo, con_cautela=False):
        """El lugar conocido que nombra el título (el primero que aparece) o None.

        Con `con_cautela` devuelve (lugar, cautela): cautela si es una estación o un nombre
        suelto, que pueden ser solo una referencia.
        """
        texto = normalizar(titulo)
        hallados = []
        for regex, nombres, _ in self.busquedas:
            for m in regex.finditer(texto):
                lugar = self._de_coincidencia(texto, m, nombres)
                if not lugar or not all(re.search(rf"\b{normalizar(r)}\b", texto)
                                        for r in lugar.get("requiere", [])):
                    continue
                if lugar["tipo"] == "estacion" and not ANTES_DE_ESTACION.search(texto[:m.start()]):
                    continue
                hallados.append((m.start(), lugar, lugar["tipo"] == "estacion"))
                break
        regex, solos = self.solos
        for m in regex.finditer(texto):
            antes = texto[max(0, m.start() - 60):m.start()]
            if not DE_LINEA.search(antes) and not EXTREMO.search(antes):
                hallados.append((m.start(), self._de_coincidencia(texto, m, solos), True))
                break
        if not hallados:
            return (None, False) if con_cautela else None
        _, lugar, cautela = min(hallados, key=lambda h: h[0])
        return (lugar, cautela) if con_cautela else lugar

    def fijar(self, registros):
        """Pone en su lugar conocido los registros cuyo título lo nombra. Devuelve cuántos."""
        cambiados = 0
        for registro in registros:
            precision = registro.get("precision") or ""
            if precision.startswith(EXACTAS):
                continue
            lugar, cautela = self.buscar(registro.get("titulo", ""), con_cautela=True)
            if not lugar:
                continue
            punto = (lugar["lat"], lugar["lon"])
            if (cautela and precision.startswith("centro del municipio")
                    and registro.get("lat") is not None
                    and distancia_km(punto, (registro["lat"], registro["lon"])) > MAXIMO_KM):
                continue  # el título habla de otro sitio; el lugar será solo una referencia
            etiqueta = f"{ETIQUETA} ({lugar['nombre']})"
            if (registro.get("lat"), registro.get("lon"), precision) != (*punto, etiqueta):
                registro["lat"], registro["lon"], registro["precision"] = *punto, etiqueta
                cambiados += 1
        return cambiados
