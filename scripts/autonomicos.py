"""Boletines oficiales de las comunidades autónomas: información pública de proyectos,
expropiaciones y evaluación ambiental, con los mismos criterios que los anuncios del BOE.

- BOA (Aragón): datos abiertos en JSON por día, con el texto completo; se lee el último año.
- DOG (Galicia) y DOE (Extremadura): solo dan por RSS lo publicado estos días, así que se
  acumula a partir de la primera lectura.
"""
import email.utils
import html
import json
import re
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import timedelta

import boe
from direcciones import extraer_pk
from lugares import MUNI_TITULO

BOA = ("https://www.boa.aragon.es/cgi-bin/EBOA/BRSCGI?CMD=VERLST&BASE=BOLE&DOCS=1-500"
       "&SEC=OPENDATABOAJSON&OUTPUTMODE=JSON&SEPARADOR=&PUBL={:%Y%m%d}")
RSS = {
    "DOG": ("https://www.xunta.gal/diario-oficial-galicia/rss/Sumario_es.rss", "ES11", "Xunta de Galicia"),
    "DOE": ("https://doe.juntaex.es/rss/rss.php?seccion=6", "ES43", "Junta de Extremadura"),
}
NOMBRES = {"BOA": "Boletín Oficial de Aragón", "DOG": "Diario Oficial de Galicia",
           "DOE": "Diario Oficial de Extremadura"}
# Resoluciones de evaluación ambiental: la declaración o el informe ya emitidos
RESUELVE = re.compile(r"(?i)(formula|adopta|decide|declaraci[oó]n de impacto|informe de impacto)")
URL = re.compile(r"https://[^`´\s\"]+")


def clasificar(titulo):
    """"AIA" (evaluación ambiental), "AEX" (con expropiación), "AIP" (información pública) o None."""
    if boe.DESCARTA.search(titulo):
        return None
    if boe.clasificar("3", titulo) == "IA" and RESUELVE.search(titulo):
        return "AIA"
    estado = boe.clasificar("5B", titulo)
    return {"IP": "AIP", "EX": "AEX"}.get(estado)


def registro(boletin, nuts, estado, titulo, organo, dia, url, geo, texto=""):
    titulo = " ".join(html.unescape(titulo).split())
    punto = geo.situar(boe.OFICINA.sub(r"\1", titulo), nuts, ("", ""), ("", ""))
    if (not punto or punto[2] != MUNI_TITULO) and texto:
        elegido = boe.punto_del_texto(boe.analizar_texto(texto), geo)
        if elegido:
            punto = (*elegido[0], elegido[1], None)
    return {
        "titulo": titulo,
        "organo": organo,
        "expediente": "",
        "estado": estado,
        "tipo": "autonomico",
        "boletin": boletin,
        "importe": None,
        "plazo": "",
        "lugar": "",
        "url": url,
        "actualizado": f"{dia.isoformat()}T00:00:00+01:00",
        "f_publicacion": dia.isoformat(),
        "lat": round(punto[0], 5) if punto else None,
        "lon": round(punto[1], 5) if punto else None,
        "precision": punto[2] if punto else None,
        **({"_geo": {"p": [punto[3][:2]]}} if punto and punto[3] and extraer_pk(titulo) else {}),
    }


def pedir(url):
    peticion = urllib.request.Request(url, headers={"User-Agent": "mapa-licitaciones/1.0"})
    with urllib.request.urlopen(peticion, timeout=90) as respuesta:
        return respuesta.read()


def arreglar_json(contenido):
    """El BOA deja barras invertidas sueltas en los textos ("C\\ Mayor"): se escapan."""
    return re.sub(r'\\(?!["\\/bfnrt]|u[0-9a-fA-F]{4})', r"\\\\", contenido)


def leer_boa(desde, hasta, registros, geo, limite, descargar=pedir):
    """Días del BOA entre dos fechas. Devuelve el último leído sin fallos."""
    ultimo, dia = None, desde
    while dia <= hasta and time.time() < limite:
        try:
            contenido = descargar(BOA.format(dia)).decode("latin-1").strip()
        except OSError as error:
            print(f"AVISO: BOA sin leer desde {dia}: {error}", flush=True)
            break
        try:
            anuncios = json.loads(arreglar_json(contenido), strict=False) if contenido.startswith("[") else []
        except ValueError as error:  # un día mal formado no debe parar los siguientes
            print(f"AVISO: BOA del {dia} ilegible, se salta: {error}", flush=True)
            anuncios = []
        for a in anuncios:
            estado = clasificar(a.get("Titulo", ""))
            if not estado:
                continue
            enlace = URL.search(a.get("UrlPdf") or "")
            emisor = a.get("Emisor") or ""
            organo = boe.nombre_propio(emisor) if emisor.isupper() else emisor or "Gobierno de Aragón"
            registros[f"BOA-{a['DOCN']}"] = registro(
                "BOA", "ES24", estado, a["Titulo"], organo, dia,
                enlace.group() if enlace else "https://www.boa.aragon.es/", geo, a.get("Texto", ""))
        ultimo, dia = dia, dia + timedelta(days=1)
    return ultimo


def leer_rss(boletin, registros, geo, descargar=pedir):
    url, nuts, organo = RSS[boletin]
    raiz = ET.fromstring(descargar(url))
    nuevos = 0
    for item in raiz.iter("item"):
        titulo, enlace = item.findtext("title") or "", item.findtext("link") or ""
        estado = clasificar(titulo)
        if not estado or not enlace.startswith("https://"):
            continue
        fecha = email.utils.parsedate_to_datetime(item.findtext("pubDate")).date()
        clave = f"{boletin}-{enlace}"
        nuevos += clave not in registros
        registros[clave] = registro(boletin, nuts, estado, titulo, organo, fecha, enlace, geo,
                                    item.findtext("description") or "")
    return nuevos


def leer(registros, geo, hasta_boa, hoy, limite):
    """Lee los tres boletines. Devuelve (último día del BOA leído, resumen)."""
    resumen = {}
    desde = hasta_boa - timedelta(days=2) if hasta_boa else hoy - timedelta(days=365)
    ultimo = leer_boa(desde, hoy, registros, geo, limite)
    resumen["BOA"] = sum(r.get("boletin") == "BOA" for r in registros.values())
    for boletin in RSS:
        try:
            leer_rss(boletin, registros, geo)
        except (OSError, ET.ParseError, TypeError, ValueError) as error:
            print(f"AVISO: {boletin} sin leer: {error}", flush=True)
        resumen[boletin] = sum(r.get("boletin") == boletin for r in registros.values())
    return ultimo or hasta_boa, resumen
