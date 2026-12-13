"""Anuncios del BOE sobre proyectos antes de licitarse (datos abiertos del BOE).

Recoge la información pública de anteproyectos, estudios informativos, proyectos y estudios de
impacto ambiental (sección V.B) y las resoluciones de evaluación ambiental (sección III).
"""
import json
import re
import urllib.error
import urllib.request
from datetime import timedelta

from lugares import PROVINCIAS, normalizar

SUMARIO = "https://www.boe.es/datosabiertos/api/boe/sumario/{:%Y%m%d}"
# Súbelo al cambiar la clasificación: la siguiente ejecución vuelve a leer los 400 días
VERSION = 2
PROVINCIA_OFICINA = "centro de la provincia (oficina que lo anuncia)"

INTERESA = re.compile(
    r"(?i)anteproyecto|estudio informativo|proyecto de (la )?(trazado|construcci[oó]n)|"
    r"impacto ambiental|evaluaci[oó]n (de impacto )?ambiental|estudio de viabilidad")
INFORMACION = re.compile(r"(?i)informaci[oó]n p[uú]blica")
PROYECTO = re.compile(r"(?i)\bproyectos?\b")
# Anuncios que afectan a terrenos: expropiación u ocupación de bienes
EXPROPIA = re.compile(
    r"(?i)expropia|necesidad de (la )?ocupaci[oó]n|bienes y derechos|actas previas|"
    r"utilidad p[uú]blica|ocupaci[oó]n (temporal|definitiva)")
# Trámites que no son proyectos: aguas, costas, normas técnicas...
DESCARTA = re.compile(
    r"(?i)aprovechamiento de (aguas|pastos)|aprovechamiento de [\d,.]+ ?l/s|concesi[oó]n de aguas|"
    r"de un aprovechamiento|vertidos?\b|extinci[oó]n|normas europeas|desistimiento|"
    r"determinar posibles derechos|concurso p[uú]blico|"
    r"(ante)?proyecto de (ley|real decreto|decreto|orden|circular)\b")
# "Demarcación de Carreteras del Estado en Madrid" dice quién anuncia, no dónde está la obra
OFICINA = re.compile(
    r"\b(Demarcaci[oó]n|Subdelegaci[oó]n|Delegaci[oó]n|Dependencia|Servicio (?:Provincial|Perif[eé]rico))\b"
    r"[^,:\"«]{0,90}? en (?:la )?[A-ZÁÉÍÓÚÑ][\wáéíóúüñ/-]+")


def lista(x):
    return x if isinstance(x, list) else ([] if x is None else [x])


def anuncios(nodo, seccion="", departamento=""):
    """Recorre el sumario y devuelve (sección, departamento, anuncio)."""
    if isinstance(nodo, list):
        for x in nodo:
            yield from anuncios(x, seccion, departamento)
    elif isinstance(nodo, dict):
        if "identificador" in nodo and "titulo" in nodo:
            yield seccion, departamento, nodo
            return
        codigo, nombre = nodo.get("codigo"), nodo.get("nombre")
        if codigo in ("1", "2A", "2B", "3", "4", "5A", "5B", "5C"):
            seccion = codigo
        elif codigo and nombre:
            departamento = nombre
        for valor in nodo.values():
            if isinstance(valor, (list, dict)):
                yield from anuncios(valor, seccion, departamento)


def clasificar(seccion, titulo):
    """"IA" (evaluación ambiental resuelta), "EX" (información pública con expropiación),
    "IP" (información pública sin ella) o None."""
    if DESCARTA.search(titulo):
        return None
    if seccion == "3":
        formula = re.search(r"(?i)impacto ambiental", titulo) and PROYECTO.search(titulo)
        return "IA" if formula else None
    aviso = INFORMACION.search(titulo) or EXPROPIA.search(titulo)
    if seccion == "5B" and (INTERESA.search(titulo) or (aviso and PROYECTO.search(titulo))):
        return "EX" if EXPROPIA.search(titulo) else "IP"
    return None


MENORES = {"de", "del", "la", "las", "los", "el", "y", "e", "para", "en", "a"}


def nombre_propio(texto):
    """"MINISTERIO PARA LA TRANSICIÓN" -> "Ministerio para la Transición"."""
    palabras = texto.title().split()
    return " ".join(p.lower() if i and p.lower() in MENORES else p for i, p in enumerate(palabras))


def registro(estado, departamento, anuncio, dia, geo):
    titulo = " ".join(anuncio["titulo"].split())
    punto = geo.situar(OFICINA.sub(r"\1", titulo), "", ("", ""), ("", ""))
    oficina = OFICINA.search(titulo)
    if not punto and oficina:  # sin más pistas, la provincia de la oficina que anuncia
        provincia = PROVINCIAS.get(normalizar(oficina.group().rsplit(" en ", 1)[1]))
        if provincia in geo.provincia:
            punto = (*geo.provincia[provincia], PROVINCIA_OFICINA, None)
    return {
        "titulo": titulo,
        "organo": nombre_propio(departamento) if departamento.isupper() else departamento,
        "expediente": anuncio["identificador"],
        "estado": estado,
        "tipo": "boe",
        "importe": None,
        "plazo": "",
        "lugar": "",
        "url": anuncio.get("url_html", ""),
        "actualizado": f"{dia.isoformat()}T00:00:00+01:00",
        "f_publicacion": dia.isoformat(),
        "lat": round(punto[0], 5) if punto else None,
        "lon": round(punto[1], 5) if punto else None,
        "precision": punto[2] if punto else None,
    }


def descargar_sumario(dia):
    """Sumario de un día, o None si ese día no hubo BOE."""
    peticion = urllib.request.Request(SUMARIO.format(dia), headers={
        "Accept": "application/json", "User-Agent": "mapa-licitaciones/1.0"})
    try:
        with urllib.request.urlopen(peticion, timeout=60) as respuesta:
            return json.loads(respuesta.read())["data"]["sumario"]
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise


def leer(desde, hasta, registros, geo, pedir=descargar_sumario):
    """Añade a `registros` los anuncios entre dos días. Devuelve el último día leído sin fallos."""
    ultimo, dia = None, desde
    while dia <= hasta:
        try:
            sumario = pedir(dia)
        except (OSError, ValueError, KeyError) as error:
            print(f"AVISO: BOE sin leer desde {dia}: {error}", flush=True)
            break
        for seccion, departamento, anuncio in anuncios(lista(sumario)):
            estado = clasificar(seccion, anuncio["titulo"])
            if estado:
                registros[anuncio["identificador"]] = registro(estado, departamento, anuncio, dia, geo)
        ultimo, dia = dia, dia + timedelta(days=1)
    return ultimo
