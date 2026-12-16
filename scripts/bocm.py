"""Boletín Oficial de la Comunidad de Madrid (BOCM).

Mismos criterios que el BOE: información pública de proyectos, expropiaciones y evaluación
ambiental, más el urbanismo de los ayuntamientos sometido a información pública.

Se lee como pide el robots.txt del BOCM (una petición cada 10 segundos, sin el índice XML
del boletín, que está vedado): el RSS de los 20 últimos boletines, la página de cada boletín
completo (títulos por sección) y el JSON de los anuncios que interesan (texto completo).
Hacia atrás se va de boletín en boletín (el número baja de uno en uno) hasta el 1 de enero.

Un anuncio que ya está en el mapa (el mismo del BOE o un expediente del portal de la
Comunidad) no se repite: el registro que ya existe gana un segundo enlace, al BOCM.
"""
import html
import json
import re
import time
import unicodedata
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, timedelta

import autonomicos
import boe
from lugares import MUNI_TITULO

BASE = "https://www.bocm.es"
SUMARIOS = BASE + "/sumarios.rss"
COMPLETO = BASE + "/boletin-completo/BOCM-{:%Y%m%d}/{}"
JSON = BASE + "/boletin/CM_Orden_BOCM/{:%Y/%m/%d}/BOCM-{:%Y%m%d}-{}.json"
ANUNCIO = BASE + "/bocm-{:%Y%m%d}-{}"
PAUSA = 10  # Crawl-delay del robots.txt
NUTS = "ES30"

ENLACE_BOLETIN = re.compile(r"/boletin-completo/BOCM-(\d{8})/(\d+)")
PIEZA = re.compile(
    r'<h3>\s*Sección:\s*<strong>(.*?)</strong>\s*(?:\|\s*(.*?))?\s*</h3>'
    r'|<h4>\s*(.*?)\s*</h4>'
    r'|<article[^>]*about="/bocm-(\d{8})-(\d+)".*?field-name-field-short-description.*?'
    r'<div class="field-item even">(.*?)</div>', re.S)
# Urbanismo de los ayuntamientos que es un proyecto, un plan o una expropiación
URBANISMO = re.compile(r"(?i)^–\s*([^.]+)\.\s*Urbanismo\.\s*(?:[^.]*\.\s*)?"
                       r"(proyecto|plan|modificaci|estudio|normas|expropiaci|reparcelaci|delimitaci)")
INFORMACION = re.compile(r"(?i)informaci[oó]n p[uú]blica|exposici[oó]n p[uú]blica|alegaciones")
# Lo que se somete a información pública, para el título del anuncio de un ayuntamiento
OBJETO = re.compile(
    r"(?i)\b(?:el|la|los|las|del|de la)\s+((?:proyecto|plan|estudio de detalle|modificaci[oó]n|"
    r"normas|relaci[oó]n de bienes|expediente de expropiaci[oó]n|delimitaci[oó]n)\b(?:[^.;:]|\.(?=\d)|(?<=\s[A-Z])\.){10,230})")
EMPIEZA = re.compile(r"\b(Anuncio|Resoluci[oó]n|Edicto|Acuerdo|Orden)\b")

# Claves para reconocer el mismo anuncio en otra fuente
SIA = re.compile(r"(?i)\bSIA[\s-]*(\d{2})/(\d{2,4})\b")
COMISION = re.compile(r"(?i)\bAcuerdo (?:n[uú]mero |n\.?\s?º\s?)?(\d{1,4})/(\d{4})")
AC = re.compile(r"^AC (\d{1,4})/(\d{4})\b")
PECUARIA = re.compile(r"\b(\d{4}/\d{2})\b")
# Expedientes de energía del portal ("2024P802 Autorización ...") y del Canal ("Exp 441 ...")
ENERGIA = re.compile(r"\b(\d{4}P\d{2,5})\b")
EXPEDIENTE = re.compile(r"(?i)\bexpediente n[uú]mero (\d{1,5})\b")
EXP_PORTAL = re.compile(r"^Exp\.? (\d{1,5})\b")
COMILLAS = re.compile(r"[“\"«]([^”\"»]{12,250})[”\"»]")
# El anuncio del BOE es el mismo si su título y la primera frase coinciden en tanto texto
MINIMO_FRASE = 120
# Un nombre entre comillas vale si tiene al menos dos palabras raras y solo un título las lleva
GENERICAS = {"planta", "plantas", "proyecto", "instalacion", "almacenamiento", "baterias", "bess",
             "solar", "fotovoltaica", "linea", "lineas", "subestacion", "electrica", "evacuacion",
             "madrid", "comunidad", "termino", "municipal", "sector", "plan", "especial"}
RARA = 3


def normalizar(texto):
    texto = unicodedata.normalize("NFKD", texto or "")
    texto = "".join(c for c in texto if not unicodedata.combining(c)).lower()
    return " ".join(re.sub(r"[^\w/]+", " ", texto).split())


def limpio(fragmento):
    sin_etiquetas = re.sub(r"<(?!br)[^>]+>", "", fragmento)
    return " ".join(html.unescape(re.sub(r"<br\s*/?>", " ", sin_etiquetas)).split())


class Pedidor:
    """Descargas con la pausa que pide el BOCM entre una y otra."""

    def __init__(self, pausa=PAUSA):
        self.pausa, self.ultima, self.peticiones = pausa, 0.0, 0

    def __call__(self, url, intentos=3):
        for intento in range(intentos):
            espera = self.ultima + self.pausa * (1 + 2 * intento) - time.time()
            if espera > 0:
                time.sleep(espera)
            try:
                with urllib.request.urlopen(url, timeout=60) as respuesta:
                    return respuesta.read().decode("utf-8")
            except urllib.error.HTTPError as error:
                if error.code == 404:
                    return None
                if intento == intentos - 1 or error.code < 500:
                    raise
            except OSError:  # tiempo agotado o conexión cortada: se espera más y se repite
                if intento == intentos - 1:
                    raise
            finally:
                self.ultima, self.peticiones = time.time(), self.peticiones + 1
        return None


def boletines_recientes(descargar):
    """[(fecha, número)] de los 20 últimos boletines, del más antiguo al más reciente."""
    raiz = ET.fromstring(descargar(SUMARIOS))
    vistos = set()
    for item in raiz.iter("item"):
        m = ENLACE_BOLETIN.search(item.findtext("link") or "")
        if m:
            vistos.add((date(int(m[1][:4]), int(m[1][4:6]), int(m[1][6:])), int(m[2])))
    return sorted(vistos)


def disposiciones(pagina):
    """[(cve, sección, apartado, organismo, título)] de la página de un boletín completo."""
    salida, seccion, apartado, organismo = [], "", "", ""
    for m in PIEZA.finditer(pagina):
        if m[1]:
            seccion, apartado, organismo = limpio(m[1]), limpio(m[2] or ""), ""
        elif m[3] is not None:
            organismo = limpio(m[3])
        else:
            salida.append((int(m[5]), seccion, apartado, organismo, limpio(m[6])))
    return salida


def cuerpo(texto, titulo_corto):
    """El texto del anuncio sin la cabecera (sección, organismo y título repetidos)."""
    nombre = titulo_corto.lstrip("– ").strip()
    i = texto.find(nombre)
    return texto[i + len(nombre):].strip() if i >= 0 else texto


def primera_frase(texto):
    m = EMPIEZA.search(texto)
    if not m:
        return ""
    resto = texto[m.start():m.start() + 600]
    corte = re.search(r"\.\s+(?=[A-ZÁÉÍÓÚ])", resto)
    return resto[:corte.start()] if corte else resto


def elegir(seccion, titulo, pedir_texto):
    """(estado, título, organismo, texto) si el anuncio interesa, o None.

    `pedir_texto()` descarga el texto completo; solo se llama si hace falta.
    """
    if seccion.startswith("I."):
        estado = autonomicos.clasificar(titulo)
        if not estado:
            return None
        texto = pedir_texto() or ""
        return estado, re.sub(r"^.*?–\s*", "", titulo, count=1), None, texto
    if seccion.startswith("II."):
        texto = pedir_texto() or ""
        frase = primera_frase(cuerpo(texto, titulo))
        estado = autonomicos.clasificar(frase) if frase else None
        organo = titulo.lstrip("– ").split(".")[0]
        return (estado, frase, organo, texto) if estado else None
    if seccion.startswith("III."):
        m = URBANISMO.search(titulo)
        if not m:
            return None
        texto = pedir_texto() or ""
        texto_util = cuerpo(texto, titulo)
        if boe.EXPROPIA.search(titulo) or boe.EXPROPIA.search(texto_util[:2500]):
            estado = "AEX"
        elif INFORMACION.search(texto_util):
            estado = "AIP"
        else:
            return None  # aprobación definitiva u otro trámite sin participación
        municipio = m[1].strip()
        tema = titulo.lstrip("– ").split(".", 1)[1].strip(" .")
        objeto = OBJETO.search(texto_util)
        detalle = objeto[1].strip(" ,") if objeto else ""
        nuevo = f"{municipio}. {tema}" + (f": {detalle[0].upper()}{detalle[1:]}" if detalle else "")
        return estado, nuevo, f"Ayuntamiento de {municipio}", texto
    return None


def claves(titulo, texto):
    """Lo que identifica el anuncio en otras fuentes."""
    todo = f"{titulo} {texto[:4000]}"
    salida = {f"sia:{int(a)}/{int(b)}" for a, b in SIA.findall(todo)}
    salida |= {f"ac:{int(a)}/{b}" for a, b in COMISION.findall(todo)}
    salida |= {f"vp:{c}" for c in PECUARIA.findall(titulo)}
    salida |= {f"ep:{c}" for c in ENERGIA.findall(todo)}
    salida |= {f"exp:{int(c)}" for c in EXPEDIENTE.findall(todo)}
    frase = normalizar(primera_frase(cuerpo(texto, titulo)) or titulo)
    if len(frase) >= MINIMO_FRASE:
        salida.add(f"frase:{frase}")
    for nombre in COMILLAS.findall(todo):
        salida.add(f"nombre:{normalizar(nombre)}")
    return sorted(salida)


class Indice:
    """Registros del BOE y del portal de la Comunidad, para encontrar el mismo anuncio."""

    def __init__(self, registros):
        self.por_clave, self.boe, self.titulos = {}, [], []
        self.frecuencia = {}
        for id_, r in registros.items():
            titulo = r.get("titulo", "")
            if r.get("tipo") == "boe":
                self.boe.append((normalizar(titulo), id_))
            elif r.get("tipo") == "madrid":
                for a, b in SIA.findall(titulo):
                    self._poner(f"sia:{int(a)}/{int(b)}", id_)
                for a, b in AC.findall(titulo):
                    self._poner(f"ac:{int(a)}/{b}", id_)
                if r.get("expediente") and PECUARIA.fullmatch(r["expediente"]):
                    self._poner(f"vp:{r['expediente']}", id_)
                for c in ENERGIA.findall(titulo[:12]):
                    self._poner(f"ep:{c}", id_)
                for c in EXP_PORTAL.findall(titulo):
                    self._poner(f"exp:{int(c)}", id_)
            else:
                continue
            palabras = set(normalizar(titulo).split())
            self.titulos.append((palabras, id_))
            for palabra in palabras:
                self.frecuencia[palabra] = self.frecuencia.get(palabra, 0) + 1

    def _poner(self, clave, id_):
        self.por_clave.setdefault(clave, set()).add(id_)

    def _por_frase(self, frase):
        largo = min(len(frase), 250)
        ids = {i for t, i in self.boe
               if min(len(t), largo) >= MINIMO_FRASE and t[:largo] == frase[:largo][:len(t)]}
        return ids

    def _por_nombre(self, nombre):
        raras = {p for p in nombre.split() if len(p) > 3 and p not in GENERICAS
                 and 0 < self.frecuencia.get(p, 0) <= RARA}
        if len(raras) < 2:
            return set()
        return {i for palabras, i in self.titulos if raras <= palabras}

    def buscar(self, lista):
        """El id del registro que es el mismo anuncio, si solo hay uno."""
        for clave in lista:
            tipo, valor = clave.split(":", 1)
            if tipo == "frase":
                ids = self._por_frase(valor)
            elif tipo == "nombre":
                ids = self._por_nombre(valor)
            else:
                ids = self.por_clave.get(clave, set())
            if len(ids) == 1:
                return next(iter(ids))
        return None


def situar_en_municipio(registro, municipio, geo):
    """Los anuncios de un ayuntamiento van al centro de su municipio."""
    punto = geo.situar(f"Obras en {municipio}", NUTS, ("", ""), ("", ""))
    if punto and punto[2] == MUNI_TITULO:
        registro["lat"], registro["lon"] = round(punto[0], 5), round(punto[1], 5)
        registro["precision"] = MUNI_TITULO


def leer_boletin(dia, numero, registros, unidos, indice, geo, descargar):
    """Lee un boletín. Devuelve False si no existe (404)."""
    try:
        return _leer_boletin(dia, numero, registros, unidos, indice, geo, descargar)
    except (OSError, ValueError) as error:
        # Lo leído se queda; el boletín se vuelve a pedir en la próxima ejecución
        raise Cortado(f"BOCM del {dia} sin terminar: {error}") from error


class Cortado(Exception):
    pass


def _leer_boletin(dia, numero, registros, unidos, indice, geo, descargar):
    pagina = descargar(COMPLETO.format(dia, numero))
    if pagina is None:
        return False
    for orden, seccion, _, organismo, titulo in disposiciones(pagina):
        id_ = f"BOCM-{dia:%Y%m%d}-{orden}"
        if id_ in registros or id_ in unidos:
            continue
        elegido = elegir(seccion, titulo,
                         lambda: _texto(descargar(JSON.format(dia, dia, orden))))
        if not elegido:
            continue
        estado, nuevo, organo, texto = elegido
        url = ANUNCIO.format(dia, orden)
        lista = claves(nuevo, texto)
        igual = indice.buscar(lista)
        if igual:
            unidos[id_] = {"a": igual, "url": url, "fecha": dia.isoformat()}
            continue
        organo = organo or (boe.nombre_propio(organismo) if organismo.isupper() else organismo)
        registro = autonomicos.registro("BOCM", NUTS, estado, nuevo,
                                        organo or "Comunidad de Madrid", dia, url, geo, texto)
        if seccion.startswith("III."):
            situar_en_municipio(registro, organo.removeprefix("Ayuntamiento de "), geo)
        registro["_claves"] = lista
        registros[id_] = registro
    return True


def _texto(contenido):
    """El texto completo del JSON-LD de un anuncio."""
    if not contenido:
        return ""
    try:
        return " ".join(str(json.loads(contenido, strict=False).get("text") or "").split())
    except (ValueError, AttributeError):
        return ""


def volver_a_unir(registros, unidos):
    """Los anuncios del BOCM guardados solos que ya tienen su igual (p. ej. el BOE de después)."""
    indice = Indice(registros)
    for id_, registro in list(registros.items()):
        if registro.get("boletin") == "BOCM" and registro.get("_claves"):
            igual = indice.buscar(registro["_claves"])
            if igual:
                unidos[id_] = {"a": igual, "url": registro["url"], "fecha": registro["f_publicacion"]}
                del registros[id_]


def leer(registros, unidos, estado, geo, hoy, limite, descargar=None):
    """Boletines nuevos y, con el tiempo que quede, los anteriores hasta el 1 de enero.

    `estado` es {"hasta": [fecha, número], "desde": [fecha, número]} de la ejecución anterior.
    Devuelve (estado nuevo, resumen).
    """
    descargar = descargar or Pedidor()
    volver_a_unir(registros, unidos)
    indice = Indice(registros)
    hasta = tuple(estado.get("hasta") or ("", 0))
    desde = tuple(estado.get("desde") or ("9999", 0))
    completo = estado.get("completo", False)
    leidos = 0
    try:
        recientes = boletines_recientes(descargar)
    except (OSError, ValueError, ET.ParseError) as error:
        print("AVISO: BOCM sin la lista de boletines:", error, flush=True)
        recientes = []
    cortado = False
    for dia, numero in recientes:
        if time.time() > limite or cortado:
            break
        if dia.isoformat() <= hasta[0]:
            continue
        try:
            leido = leer_boletin(dia, numero, registros, unidos, indice, geo, descargar)
        except Cortado as error:
            print("AVISO:", error, flush=True)
            cortado = True
            break
        if leido:
            leidos += 1
            hasta = (dia.isoformat(), numero)
            if dia.isoformat() < desde[0]:
                desde = (dia.isoformat(), numero)
    # Hacia atrás: el número anterior, en alguno de los días anteriores (domingos y festivos
    # no hay boletín). La numeración empieza cada año, así que se para en el 1 de enero.
    while not completo and not cortado and 1 < desde[1] and time.time() < limite:
        anterior = date.fromisoformat(desde[0])
        encontrado = False
        for atras in range(1, 6):
            dia = anterior - timedelta(days=atras)
            if dia.year != anterior.year:
                break
            try:
                leido = leer_boletin(dia, desde[1] - 1, registros, unidos, indice, geo, descargar)
            except Cortado as error:
                print("AVISO:", error, flush=True)
                cortado = True
                break
            if leido:
                desde, leidos, encontrado = (dia.isoformat(), desde[1] - 1), leidos + 1, True
                break
        if not encontrado and not cortado:
            print(f"AVISO: BOCM nº {desde[1] - 1} no encontrado antes del {desde[0]}", flush=True)
            completo = True
    resumen = {"boletines": leidos,
               "anuncios": sum(r.get("boletin") == "BOCM" for r in registros.values()),
               "unidos": len(unidos), "desde": desde[0]}
    if not hasta[1]:
        return estado, resumen
    return {"hasta": list(hasta), "desde": list(desde), "completo": completo or desde[1] <= 1}, resumen
