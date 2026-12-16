"""Agrupa los anuncios que son del mismo proyecto: estudio, información pública, expropiaciones,
licitación de la obra y de sus asistencias técnicas.

Dos pistas, las dos exactas:
- la clave de obra del Ministerio ("33-T-50170", "AT-SE-5130.A", "EI4-GU-0009"): se compara su
  núcleo, provincia y número ("T-50170"), que es el mismo en la obra y en su control y vigilancia;
- el nombre del proyecto entre comillas de un anuncio del BOE, cuando aparece entero en el título
  de una licitación.
"""

import re
import unicodedata

# Prefijo de tipo de obra (33, 39, T2, EI4, AT, AC, OC...), provincia y número
CLAVE = re.compile(
    r"(?<![\w-])(?:\d{2}|[A-Z]\d|EI\d?|AT|AC|OC)-([A-Z]{1,2})-(\d{4,5})(?:\.[A-Z0-9]{1,2})?(?![\w-])")
ENTRE_COMILLAS = re.compile(r"[\"“«]([^\"”»]{30,})[\"”»]")
# "Proyecto de construcción de la..." no distingue: cuenta lo que sigue
GENERICO = re.compile(
    r"^(?:proyectos?|estudios? informativos?|anteproyectos?)"
    r"(?: de construccion| constructivo| basico| de trazado| modificado| complementario)*"
    r"(?: de la| del| de| para la| para el| para)? ")
MINIMO_NOMBRE = 30  # caracteres del nombre, sin la parte genérica
MINIMO_PALABRAS = 6
# Un nombre que sale en más licitaciones que estas es genérico ("instalación solar fotovoltaica...")
MAXIMO_COINCIDENCIAS = 3


def plano(texto):
    """Minúsculas sin tildes ni signos, para comparar nombres."""
    texto = unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", texto).split())


def claves(registro):
    texto = f"{registro.get('titulo', '')} {registro.get('expediente') or ''}"
    return {f"{provincia}-{numero}" for provincia, numero in CLAVE.findall(texto)}


def nombre_del_proyecto(titulo):
    m = ENTRE_COMILLAS.search(titulo)
    if not m:
        return None
    nombre = GENERICO.sub("", plano(m.group(1)))
    return nombre if len(nombre) >= MINIMO_NOMBRE and len(nombre.split()) >= MINIMO_PALABRAS else None


def agrupar(registros):
    """{id: número de grupo} de los anuncios que comparten proyecto con algún otro."""
    padre = {}

    def raiz(x):
        while padre.setdefault(x, x) != x:
            padre[x] = padre[padre[x]]
            x = padre[x]
        return x

    def unir(a, b):
        padre[raiz(a)] = raiz(b)

    por_clave = {}
    for r in registros:
        for clave in claves(r):
            if clave in por_clave:
                unir(r["id"], por_clave[clave])
            else:
                por_clave[clave] = r["id"]

    licitaciones = [(plano(r.get("titulo", "")), r["id"]) for r in registros
                    if r.get("tipo") in ("obras", "tecnicos")]
    for r in registros:
        if r.get("tipo") not in ("boe", "autonomico"):
            continue
        nombre = nombre_del_proyecto(r.get("titulo", ""))
        if nombre:
            iguales = [otro for titulo, otro in licitaciones if nombre in titulo]
            if len(iguales) <= MAXIMO_COINCIDENCIAS:
                for otro in iguales:
                    unir(r["id"], otro)

    miembros = {}
    for x in padre:
        miembros.setdefault(raiz(x), []).append(x)
    grupos = {}
    for numero, ids in enumerate(sorted((sorted(v) for v in miembros.values() if len(v) > 1))):
        for x in ids:
            grupos[x] = numero
    return grupos


def resumen(registro, anio):
    """Lo que la ficha muestra de cada anuncio del grupo."""
    fecha = (registro.get("f_publicacion") or registro.get("f_previo")
             or registro.get("f_adjudicacion") or registro["actualizado"][:10])
    return {
        "id": registro["id"],
        "tipo": registro["tipo"],
        "estado": registro["estado"],
        "fecha": fecha,
        "titulo": registro["titulo"][:220],
        "url": registro.get("url", ""),
        "anio": anio,
    }
