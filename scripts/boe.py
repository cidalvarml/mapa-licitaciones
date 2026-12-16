"""Anuncios del BOE sobre proyectos antes de licitarse (datos abiertos del BOE).

Recoge la información pública de anteproyectos, estudios informativos, proyectos y estudios de
impacto ambiental (sección V.B) y las resoluciones de evaluación ambiental (sección III).
"""
import json
import re
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import timedelta

from direcciones import extraer_pk
from lugares import (AMBIGUOS, MARCAS_MUNICIPIO, MUNI_TITULO, PARENTESIS, PROVINCIAS,
                     candidatos, nombre_de_municipio, normalizar)

SUMARIO = "https://www.boe.es/datosabiertos/api/boe/sumario/{:%Y%m%d}"
# Súbelo al cambiar la clasificación: la siguiente ejecución vuelve a leer los 400 días
VERSION = 2
PROVINCIA_OFICINA = "centro de la provincia (oficina que lo anuncia)"
TEXTO = "https://www.boe.es/diario_boe/xml.php?id={}"
TEXTO_UNO = "centro del municipio (según el texto del anuncio)"
TEXTO_VARIOS = "municipio más citado en el texto (el anuncio nombra {})"
TEXTO_TERMINO = "primer término municipal que cita el texto"
TEXTO_TERMINO_VARIOS = "primer término municipal que cita el texto (nombra {})"
# "término municipal de X", "T.M. X": dice dónde está la obra, no solo que se nombra
TERMINO = re.compile(r"(?i)^(?:t[eé]rminos? municipal|T\. ?M\.|TM\b)")
# Lo que sigue a "término municipal de": hasta el primer punto, paréntesis o "Nº de finca"
CORTE = re.compile(r"[.;:(\n]|\bN[º°o]\b|\s[-–]\s")
SEPARA = re.compile(r",\s*|\s+(?:y|e|i)\s+")
PROVINCIA_DE = re.compile(r"(?i)\bprovincias? de ([^\W\d][\w ]{2,30}?)(?=[,.;)]| y |$)")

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
        **({"_geo": {"p": [punto[3][:2]]}} if punto and punto[3] and extraer_pk(titulo) else {}),
    }


def leer_texto(identificador):
    """Fragmentos del anuncio que nombran municipios y provincias citadas en él."""
    peticion = urllib.request.Request(TEXTO.format(identificador),
                                      headers={"User-Agent": "mapa-licitaciones/1.0"})
    with urllib.request.urlopen(peticion, timeout=60) as respuesta:
        raiz = ET.fromstring(respuesta.read())
    cuerpo = raiz.find("texto")
    return analizar_texto(" ".join(cuerpo.itertext()) if cuerpo is not None else "")


def analizar_texto(texto):
    """Lo que interesa de un texto para situarlo: fragmentos que nombran municipios y provincias."""
    texto = " ".join(texto.split())
    fragmentos = [texto[m.start():m.end() + 250] for m in MARCAS_MUNICIPIO.finditer(texto)]
    provincias = {PROVINCIAS[normalizar(p)] for p in PARENTESIS.findall(texto)
                  if normalizar(p) in PROVINCIAS}
    provincias |= {PROVINCIAS[normalizar(p)] for p in PROVINCIA_DE.findall(texto)
                   if normalizar(p) in PROVINCIAS}
    return {"t": fragmentos, "p": sorted(provincias)}


def municipios_del_texto(leido, geo):
    """Municipios que nombra el texto: ({ine: [veces, punto]}, ine del primer término municipal).

    El primer término municipal es el primero que sigue a "término municipal de" o "T.M.";
    None si el texto no usa esa fórmula.
    """
    provincias = set(leido["p"])
    citas, primero = {}, None
    for fragmento in leido["t"]:
        marca = MARCAS_MUNICIPIO.match(fragmento)
        if not marca:
            continue
        resto = fragmento[marca.end():]
        corte = CORTE.search(resto)
        for trozo in SEPARA.split(resto[:corte.start()] if corte else resto):
            for nombre in candidatos(trozo.strip()):
                nombre = nombre_de_municipio(nombre, geo.municipios)
                opciones = geo.municipios.get(nombre, {})
                if not opciones or nombre in AMBIGUOS:
                    continue
                en_provincia = [p for p in opciones if p in provincias]
                if len(en_provincia) == 1:
                    prov = en_provincia[0]
                elif not en_provincia and len(opciones) == 1:  # nombre único en España
                    prov = next(iter(opciones))
                else:
                    continue
                ine = geo.lugar_ine.get((prov, nombre), f"{prov}|{nombre}")
                citas.setdefault(ine, [0, opciones[prov]])[0] += 1
                if primero is None and TERMINO.match(fragmento):
                    primero = ine
                break
    return citas, primero


def punto_del_texto(leido, geo):
    """(punto, precisión) del municipio del texto, o None.

    Con "término municipal de", el primero que cita; si solo nombra municipios, el más citado.
    """
    citas, primero = municipios_del_texto(leido, geo)
    if not citas:
        return None
    varios = f"{len(citas)} municipios"
    if primero:
        return citas[primero][1], (TEXTO_TERMINO if len(citas) == 1
                                   else TEXTO_TERMINO_VARIOS.format(varios))
    punto = max(citas.values(), key=lambda c: c[0])[1]  # empate: el primero citado
    return punto, TEXTO_UNO if len(citas) == 1 else TEXTO_VARIOS.format(varios)


def precisar_textos(registros, geo, cache, segundos):
    """Sitúa en un municipio los anuncios cuyo título no lo dice, leyendo su texto."""
    fin, fallos, leidos, mejorados, pendientes = time.time() + segundos, 0, 0, 0, 0
    anuncios = sorted(((k, r) for k, r in registros.items()
                       if r["tipo"] == "boe" and r["precision"] != MUNI_TITULO),
                      key=lambda x: x[1]["f_publicacion"], reverse=True)
    for clave, registro in anuncios:
        if clave not in cache:
            if time.time() > fin or fallos >= 10:
                pendientes += 1
                continue
            try:
                cache[clave] = leer_texto(clave)
                leidos, fallos = leidos + 1, 0
            except (OSError, ET.ParseError):
                fallos += 1
                continue
        elegido = punto_del_texto(cache[clave], geo)
        if not elegido:
            continue
        punto, precision = elegido
        registro["lat"], registro["lon"] = round(punto[0], 5), round(punto[1], 5)
        registro["precision"] = precision
        mejorados += 1
    return {"leidos": leidos, "situados": mejorados, "pendientes": pendientes}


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
