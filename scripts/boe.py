"""Anuncios del BOE sobre proyectos antes de licitarse (datos abiertos del BOE).

Recoge la información pública de anteproyectos, estudios informativos, proyectos y estudios de
impacto ambiental (sección V.B) y las resoluciones de evaluación ambiental (sección III).
"""
import json
import re
import urllib.error
import urllib.request
from datetime import timedelta

from lugares import PROVINCIA, PROVINCIAS, normalizar

SUMARIO = "https://www.boe.es/datosabiertos/api/boe/sumario/{:%Y%m%d}"

INTERESA = re.compile(
    r"(?i)anteproyecto|estudio informativo|proyecto de (la )?(trazado|construcci[oó]n)|"
    r"impacto ambiental|evaluaci[oó]n (de impacto )?ambiental|estudio de viabilidad")
INFORMACION = re.compile(r"(?i)informaci[oó]n p[uú]blica")
PROYECTO = re.compile(r"(?i)\bproyectos?\b")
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
    """"IA" (evaluación ambiental resuelta), "IP" (información pública) o None."""
    if DESCARTA.search(titulo):
        return None
    if seccion == "3":
        formula = re.search(r"(?i)impacto ambiental", titulo) and PROYECTO.search(titulo)
        return "IA" if formula else None
    if seccion == "5B" and (INTERESA.search(titulo)
                            or (INFORMACION.search(titulo) and PROYECTO.search(titulo))):
        return "IP"
    return None


def registro(estado, departamento, anuncio, dia, geo):
    titulo = " ".join(anuncio["titulo"].split())
    punto = geo.situar(OFICINA.sub(r"\1", titulo), "", ("", ""), ("", ""))
    oficina = OFICINA.search(titulo)
    if not punto and oficina:  # sin más pistas, la provincia de la oficina que anuncia
        provincia = PROVINCIAS.get(normalizar(oficina.group().rsplit(" en ", 1)[1]))
        if provincia in geo.provincia:
            punto = (*geo.provincia[provincia], PROVINCIA, None)
    return {
        "titulo": titulo,
        "organo": departamento.title() if departamento.isupper() else departamento,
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
