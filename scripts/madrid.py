"""Expedientes en consulta y exposición pública de la Comunidad de Madrid (Portal de Transparencia).

La exportación da en una sola tabla todos los expedientes (título, consejería, estado y enlace);
las fechas del plazo de alegaciones solo salen en el listado, que se lee una vez por expediente.
"""
import html
import re
import time
import urllib.request

from direcciones import extraer_pk
from lugares import MUNI_TITULO

WEB = "https://www.comunidad.madrid"
EXPORTAR = WEB + "/transparencia/exportar-expediente-consulta-exposicion-publica/expediente-consulta-exposicion-publica"
LISTADO = WEB + "/transparencia/normativa-planificacion/expediente-consulta-exposicion-publica?page={}"
PROVINCIA_MADRID = "centro de la Comunidad de Madrid (el título no da el municipio)"

# Apartados, en orden de prioridad: el primero que encaje
APARTADOS = [
    ("MR", r"\bBIC\b|bien(es)? de inter[eé]s cultural|organismos modificados"),
    ("MX", r"expropia|bienes y derechos|bienes afectados|actas previas|utilidad p[uú]blica|"
           r"necesidad de (la )?ocupaci[oó]n"),
    ("MO", r"v[ií]as? pecuarias?|cañada|cordel|vereda|colada|descansadero|abrevadero"),
    ("MA", r"^SIA\b|impacto ambiental|evaluaci[oó]n ambiental|ambiental (integrada|estrat[eé]gic)"),
    ("MU", r"plan (general|parcial|especial)|modificaci[oó]n puntual|urban[ií]stic|"
           r"proyecto de alcance regional|ordenaci[oó]n"),
    ("ME", r"planta|fotovoltaic|e[oó]lic|bater[ií]as|almacenamiento|l[ií]neas? (a[eé]rea|subterr[aá]nea|el[eé]ctrica)|"
           r"subestaci|\bST\b|\bSTR\b|\bLAT\b|\bLSMT\b|gas|alta tensi[oó]n|media tensi[oó]n|kv\b"),
    ("MP", r"proyecto|obras?\b|carretera|variante|conducci[oó]n|colector|emisario|depuradora|EDAR|"
           r"abastecimiento|saneamiento|infraestructura"),
]
APARTADOS = [(codigo, re.compile(patron, re.IGNORECASE)) for codigo, patron in APARTADOS]

FILA = re.compile(r"<tr[^>]*>\s*<td>(.*?)</td>\s*<td>(.*?)</td>\s*<td>(.*?)</td>\s*<td>(.*?)</td>",
                  re.DOTALL)
ENLACE = re.compile(r'views-field-title">.*?<a href="([^"]+)"', re.DOTALL)
INICIO = re.compile(r'date-display-(?:start|single)"[^>]*content="(\d{4}-\d\d-\d\d)')
FIN = re.compile(r'date-display-end"[^>]*content="(\d{4}-\d\d-\d\d)')
CODIGO = re.compile(r"^(SIA \S+|Exp\.? \S+|Notificación \S+|\S*\d\S*)\s")


def pedir(url):
    # Esta web contesta 404 a nombres de cliente que no conoce: va el de Python por defecto
    peticion = urllib.request.Request(url)
    for intento in range(3):
        try:
            with urllib.request.urlopen(peticion, timeout=90) as respuesta:
                return respuesta.read().decode("utf-8")
        except OSError:
            if intento == 2:
                raise
            time.sleep(5)


def limpiar(texto):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", texto)).split())


def apartado(titulo):
    return next((codigo for codigo, patron in APARTADOS if patron.search(titulo)), "MR")


def expedientes(contenido):
    """[(título, consejería, en_plazo, ruta)] de la tabla exportada."""
    filas = []
    for titulo, consejeria, estado, enlace in FILA.findall(contenido):
        ruta = limpiar(enlace).replace(WEB, "")
        if ruta.startswith("/"):
            filas.append((limpiar(titulo), limpiar(consejeria), "en plazo" in estado.lower(), ruta))
    return filas


def fechas_del_listado(contenido):
    """{ruta: [inicio, fin]} de una página del listado."""
    fechas = {}
    for bloque in contenido.split('class="views-row ')[1:]:
        enlace = ENLACE.search(bloque)
        if enlace:
            inicio, fin = INICIO.search(bloque), FIN.search(bloque)
            fechas[html.unescape(enlace.group(1))] = [inicio.group(1) if inicio else "",
                                                     fin.group(1) if fin else ""]
    return fechas


def leer_fechas(rutas, cache, pedir_pagina):
    """Lee páginas del listado hasta tener las fechas de todos (las nuevas salen primero)."""
    pagina = 0
    while any(r not in cache for r in rutas) and pagina < 400:
        nuevas = fechas_del_listado(pedir_pagina(pagina))
        if not nuevas:
            break
        cache.update(nuevas)
        pagina += 1
        if pagina % 25 == 0:
            print(f"[madrid] {pagina} páginas del listado", flush=True)
    return pagina


def registro(titulo, consejeria, en_plazo, ruta, fechas, geo, hoy):
    punto = geo.situar(titulo, "ES300", ("", ""), ("", ""))
    if punto and punto[2] != MUNI_TITULO:  # sin municipio, la provincia sin más
        punto = (*punto[:2], PROVINCIA_MADRID, None)
    inicio, fin = fechas.get(ruta, ["", ""])
    codigo = CODIGO.match(titulo)
    return {
        "titulo": titulo,
        "organo": consejeria or "Comunidad de Madrid",
        "expediente": codigo.group(1) if codigo else "",
        "estado": apartado(titulo),
        "tipo": "madrid",
        "importe": None,
        "plazo": fin,
        "abierto": en_plazo,
        "lugar": "",
        "url": WEB + ruta,
        "actualizado": f"{inicio or hoy}T00:00:00+01:00",
        **({"f_publicacion": inicio} if inicio else {}),
        "lat": round(punto[0], 5) if punto else None,
        "lon": round(punto[1], 5) if punto else None,
        "precision": punto[2] if punto else None,
        **({"_geo": {"p": ["28"]}} if extraer_pk(titulo) else {}),
    }


def leer(registros, geo, cache, hoy, pedir_url=pedir):
    """Añade los expedientes a `registros`. Devuelve un resumen o lanza OSError."""
    filas = expedientes(pedir_url(EXPORTAR))
    paginas = leer_fechas([f[3] for f in filas], cache, lambda n: pedir_url(LISTADO.format(n)))
    for titulo, consejeria, en_plazo, ruta in filas:
        registros["CM" + ruta] = registro(titulo, consejeria, en_plazo, ruta, cache, geo, hoy)
    return {"expedientes": len(filas), "paginas_leidas": paginas,
            "sin_fechas": sum(f[3] not in cache for f in filas)}
