"""Descarga licitaciones de la Plataforma de Contratación y genera los datos del mapa.

Solo usa la biblioteca estándar. Uso:
    python scripts/actualizar.py [--dias 45] [--max-paginas 400] [--historico 13]
                                 [--minutos-direcciones 20] [--minutos-historico 270]
"""
import argparse
import io
import json
import re
import tempfile
import time
import urllib.request
import zipfile
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import autonomicos
import bocm
import conocidos
import boe
import direcciones
import madrid
import vinculos
from lugares import (MUNI_AYUNTAMIENTO, MUNI_OBRA, MUNI_TITULO, PROVINCIA_NUTS, SEDE_MUNI,
                     Geocodificador, corregir_coordenadas, distancia_km)

RAIZ = Path(__file__).resolve().parent.parent
DATOS = RAIZ / "web" / "data"
INDICE = DATOS / "indice.json"
# Anuncios del BOCM que ya estaban en el mapa por otra fuente: {id del BOCM: {"a": id, "url"}}
UNIDOS_BOCM = DATOS / "bocm_unidos.json"
CACHE = RAIZ / ".cache"
CACHE_DIRECCIONES = CACHE / "direcciones.json"
# Datos para buscar direcciones; van aparte para que el navegador no los descargue
TAREAS = CACHE / "tareas.json"
# Fragmentos de los anuncios del BOE que nombran municipios (se leen una sola vez)
TEXTOS_BOE = CACHE / "boe_textos.json"
# Plazos de alegaciones de los expedientes de la Comunidad de Madrid
FECHAS_MADRID = CACHE / "madrid_fechas.json"
POSTALES_URL = "https://download.geonames.org/export/zip/ES.zip"
LOCALIDADES_URL = "https://download.geonames.org/export/dump/ES.zip"
BASE = "https://contrataciondelestado.es/sindicacion/"
FUENTES = {
    # Perfiles de contratante alojados en la Plataforma estatal
    "plataforma": BASE + "sindicacion_643/licitacionesPerfilesContratanteCompleto3.atom",
    # Licitaciones agregadas desde las plataformas autonómicas
    "agregadas": BASE + "sindicacion_1044/PlataformasAgregadasSinMenores.atom",
}
# Arquitectura, ingeniería, urbanismo y servicios relacionados con la construcción
CPV_TECNICOS = ("710", "712", "713", "714", "715", "90711", "90712")
# Estudios previos a la obra: entran aunque los clasifiquen con otro CPV
ESTUDIOS_PREVIOS = re.compile(
    r"anteproyecto|avantprojecte|aurreproiektu|(estudios?|an[aá]lisis|estudi)\b.{0,30}\bviabili|"
    r"impacto ambiental|evaluaci[oó]n ambiental|documento ambiental|impacte ambiental|"
    r"ambiental estrat[eé]gic|estudio informativo|estudio de alternativas|estudios? previos?",
    re.IGNORECASE)
# Súbelo al cambiar qué se incluye: la siguiente carga histórica vuelve a leer todo
VERSION_CRITERIOS = 2
ESTADOS_CERRADOS = ("ADJ", "RES", "ANUL")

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


def leer_geonames(url, nombre):
    """Filas de un fichero de GeoNames, que se descarga solo la primera vez."""
    fichero = CACHE / nombre
    if not fichero.exists():
        CACHE.mkdir(exist_ok=True)
        fichero.write_bytes(descargar(url))
    with zipfile.ZipFile(io.BytesIO(fichero.read_bytes())) as z:
        lineas = z.read("ES.txt").decode("utf-8").split("\n")
    return [l.split("\t") for l in lineas if l]


def cargar_geocodificador():
    postales = leer_geonames(POSTALES_URL, "ES.zip")
    localidades = leer_geonames(LOCALIDADES_URL, "localidades.zip")
    geo = Geocodificador(list(corregir_coordenadas(postales, localidades)))
    geo.fijar_municipios(localidades)
    return geo


def direccion(elem):
    return texto(elem, "PostalZone"), texto(elem, "CityName")


def interesa(tipo, cpvs, titulo=""):
    """Obras (3) siempre; servicios (2) si son técnicos o estudios previos."""
    return tipo == "3" or (tipo == "2" and (
        any(c.startswith(CPV_TECNICOS) for c in cpvs) or bool(ESTUDIOS_PREVIOS.search(titulo))))


def fechas_de_fases(carpeta):
    """Fecha de cada fase que conste en el expediente (AAAA-MM-DD)."""
    anuncios = defaultdict(list)
    for aviso in hijos(carpeta, "ValidNoticeInfo"):
        for medio in hijos(aviso, "AdditionalPublicationStatus"):
            for documento in hijos(medio, "AdditionalPublicationDocumentReference"):
                dia = texto(documento, "IssueDate")[:10]
                if dia:
                    anuncios[texto(aviso, "NoticeTypeCode")].append(dia)
    resultados = hijos(carpeta, "TenderResult")  # puede haber uno por lote
    adjudicacion = [texto(r, "AwardDate")[:10] for r in resultados]
    formalizacion = [texto(r, "Contract/IssueDate")[:10] for r in resultados]
    fases = {
        "f_previo": min(anuncios["DOC_PIN"] + anuncios["DOC_PIN_RTL"], default=""),
        "f_publicacion": min(anuncios["DOC_CN"], default=""),
        "f_adjudicacion": max(filter(None, adjudicacion), default=""),
        "f_formalizacion": max(filter(None, formalizacion), default=""),
    }
    return {k: v for k, v in fases.items() if v}


def tareas_de_direccion(titulo, punto, prov, geo, linea_obra, linea_sede):
    """Datos para buscar después la dirección exacta (ver direcciones.py), o None."""
    if not punto:
        return None
    ine = punto[3]
    en_sede = punto[2] == SEDE_MUNI
    g = {}
    if ine and not en_sede:  # municipio de la obra conocido: su calle o su dirección
        calle = direcciones.extraer_calle(titulo)
        if calle:
            g["c"] = calle
        if linea_obra:
            g["d"] = linea_obra
    if ine and en_sede and linea_sede:
        g["s"] = linea_sede
    if g:
        g["i"], g["m"] = ine, geo.nombre_ine.get(ine, "")
    provincias = {ine[:2]} if ine and not en_sede else ({prov} if prov else set())
    if provincias and direcciones.extraer_pk(titulo):  # provincia para buscar el punto kilométrico
        g["p"] = sorted(provincias)
    return g or None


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
    if not interesa(tipo, cpvs, texto(entrada, "title")):
        return None

    lugar = ruta(proyecto, "RealizedLocation")
    if lugar is None:
        lugar = next((ruta(l, "RealizedLocation") for l in lotes
                      if l is not None and ruta(l, "RealizedLocation") is not None), None)
    nuts = texto(lugar, "CountrySubentityCode")
    organo = ruta(carpeta, "LocatedContractingParty/Party")
    titulo = texto(entrada, "title")
    sitio_obra, sede = ruta(lugar, "Address"), ruta(organo, "PostalAddress")
    punto = geo.situar(titulo, nuts, direccion(sitio_obra), direccion(sede),
                       texto(organo, "PartyName/Name"))
    tareas = tareas_de_direccion(titulo, punto, PROVINCIA_NUTS.get(nuts), geo,
                                 texto(sitio_obra, "AddressLine/Line"),
                                 texto(sede, "AddressLine/Line"))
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
        **({"_geo": tareas} if tareas else {}),
        **fechas_de_fases(carpeta),
    }


# Ubicaciones que no se recolocan: más exactas que el municipio del título, o el municipio
# declarado en origen (si el título lo hubiera mejorado ya se habría visto al leerlo)
EXACTAS = {etiqueta for (tipo, _), etiqueta in direcciones.ETIQUETAS.items() if tipo != "s"}
EXACTAS |= {MUNI_OBRA, MUNI_AYUNTAMIENTO}


def recolocar(registros, geo):
    """Vuelve a situar por el título lo ya guardado, con las reglas de ahora, sin descargar nada.

    Solo cambia un registro si el título nombra un municipio distinto del que tiene. En la
    Plataforma la provincia declarada no se guarda: se toma la del municipio más cercano al
    punto anterior, que al menos estaba en la sede del organismo o en la provincia.
    """
    nuts_de = {prov: nuts for nuts, prov in PROVINCIA_NUTS.items() if len(nuts) == 5}
    pueblos = [(punto, prov) for opciones in geo.municipios.values()
               for prov, punto in opciones.items()]

    def provincia_de(lat, lon):
        return min(pueblos, key=lambda p: distancia_km(p[0], (lat, lon)))[1]

    cambiados = 0
    for registro in registros.values():
        if (registro["tipo"] in ("madrid", "autonomico") or registro.get("precision") in EXACTAS
                or (registro.get("precision") or "").startswith(conocidos.ETIQUETA)):
            continue  # Madrid se rehace entero en cada lectura; los boletines, con su comunidad
        titulo = registro["titulo"]
        if registro["tipo"] == "boe":
            titulo = boe.OFICINA.sub(r"\1", titulo)
        punto = geo.situar(titulo, "", ("", ""), ("", ""))
        if not punto or punto[2] != MUNI_TITULO:
            continue
        if (registro.get("lat"), registro.get("lon")) == (round(punto[0], 5), round(punto[1], 5)):
            continue
        if registro["tipo"] != "boe":
            if registro.get("lat") is None or registro.get("precision", "").startswith(
                    "centro de la comunidad"):
                continue
            nuts = nuts_de.get(provincia_de(registro["lat"], registro["lon"]), "")
            punto = geo.situar(titulo, nuts, ("", ""), ("", ""))
            if not punto or punto[2] != MUNI_TITULO:
                continue
        lat, lon = round(punto[0], 5), round(punto[1], 5)
        if (registro.get("lat"), registro.get("lon")) == (lat, lon):
            continue
        registro["lat"], registro["lon"], registro["precision"] = lat, lon, MUNI_TITULO
        # Las búsquedas de dirección del municipio anterior ya no valen
        g = tareas_de_direccion(registro["titulo"], punto, None, geo, "", "")
        if g:
            registro["_geo"] = g
        else:
            registro.pop("_geo", None)
        cambiados += 1
    return cambiados


def fecha(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def anio(registro):
    """Año del fichero en que se guarda: el de publicación y, si no consta, el más cercano."""
    for campo in ("f_publicacion", "f_previo", "f_adjudicacion", "actualizado"):
        valor = (registro.get(campo) or "")[:4]
        if "2000" <= valor <= "2099":  # hay fechas mal tecleadas en origen, como 0025
            return valor
    return registro["actualizado"][:4]


def aplicar_pagina(contenido, registros, borrados, geo, reescribir=False):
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
            if previo:
                anterior = fecha(previo["actualizado"])
                # Al reconstruir se vuelve a situar también la misma versión
                if anterior > fecha(actualizado) or (
                        anterior == fecha(actualizado) and not reescribir):
                    continue
            registro = leer_entrada(elem, geo)
            if registro:
                registros[clave] = registro
            else:
                registros.pop(clave, None)
    return siguiente, max(fechas, default=None), min(fechas, default=None)


def recorrer(nombre, url, desde, registros, borrados, geo, max_paginas, limite=float("inf")):
    """Lee páginas de la más nueva a la más antigua hasta llegar a `desde` o a la hora `limite`."""
    mas_reciente = None
    for pagina in range(1, max_paginas + 1):
        if time.time() > limite:
            print(f"AVISO: {nombre} sin tiempo en la página {pagina}", flush=True)
            break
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


def meses_hasta(ahora, cuantos):
    """Los últimos `cuantos` meses como AAAAMM, del más antiguo al actual."""
    total = ahora.year * 12 + ahora.month - 1
    return [f"{m // 12}{m % 12 + 1:02d}" for m in range(total - cuantos + 1, total + 1)]


def cargar_historico(meses, ahora, registros, borrados, marcas, cargados, geo, minutos):
    """Procesa los ficheros mensuales que falten. Devuelve True si no queda ninguno."""
    fin = time.time() + minutos * 60
    completo, fallos = True, 0
    lista = meses_hasta(ahora, meses)
    for mes in lista:
        for nombre, url in FUENTES.items():
            clave = f"{nombre} {mes}"
            if clave in cargados and mes != lista[-1]:
                continue
            # Lo que falte queda para la siguiente ejecución. Si el servidor no responde dos
            # veces seguidas, no se insiste: cada intento puede costar diez minutos
            if time.time() > fin or fallos >= 2:
                print("AVISO: se deja para otra ejecución", clave, flush=True)
                completo = False
                continue
            comprimido = url.replace(".atom", f"_{mes}.zip")
            try:
                with tempfile.TemporaryFile() as temporal:
                    temporal.write(descargar(comprimido))
                    with zipfile.ZipFile(temporal) as z:
                        for fichero in sorted(z.namelist()):
                            if not fichero.endswith(".atom"):
                                continue
                            _, maxima, _ = aplicar_pagina(
                                z.read(fichero), registros, borrados, geo, reescribir=True)
                            previa = marcas.get(nombre)
                            if maxima and (not previa or maxima > fecha(previa)):
                                marcas[nombre] = maxima.isoformat()
                cargados.add(clave)
                fallos = 0
                print(f"[{nombre}] {mes}: {len(registros)} registros", flush=True)
            except (OSError, zipfile.BadZipFile, ET.ParseError) as error:
                completo, fallos = False, fallos + 1
                print(f"AVISO: falta por cargar {clave}: {error}", flush=True)
    return completo


def leer_json(fichero, defecto):
    return json.loads(fichero.read_text(encoding="utf-8")) if fichero.exists() else defecto


def leer_datos():
    """Une los ficheros guardados en un único diccionario por identificador."""
    registros, meta = {}, {}
    for fichero in sorted(DATOS.glob("*.json")):
        datos = leer_json(fichero, {})
        if "licitaciones" not in datos:
            continue
        meta.update({k: v for k, v in datos.items() if k != "licitaciones"})
        registros.update({r.pop("id"): r for r in datos["licitaciones"]})
    meta.update(leer_json(INDICE, {}))
    for clave, tareas in leer_json(TAREAS, {}).items():
        if clave in registros:
            registros[clave].setdefault("_geo", tareas)
    return registros, meta


def guardar(fichero, datos):
    fichero.parent.mkdir(parents=True, exist_ok=True)
    fichero.write_text(json.dumps(datos, ensure_ascii=False, separators=(",", ":")),
                       encoding="utf-8")


def guardar_datos(lista, cabecera, unidos_bocm=None):
    """Un fichero por año y estado, más un índice y los anuncios de cada proyecto (vinculos.json).

    Las tareas de direcciones van aparte.
    """
    tareas, grupos = {}, defaultdict(list)
    del_proyecto = vinculos.agrupar(lista)
    proyectos = defaultdict(list)
    for registro in lista:
        registro = dict(registro)
        if "_geo" in registro:
            tareas[registro["id"]] = registro.pop("_geo")
        registro.pop("grupo", None)
        if registro["id"] in del_proyecto:
            registro["grupo"] = del_proyecto[registro["id"]]
            proyectos[registro["grupo"]].append(vinculos.resumen(registro, anio(registro)))
        cerrada = registro["estado"] in ESTADOS_CERRADOS
        grupos[anio(registro), "cerradas" if cerrada else "abiertas"].append(registro)
    DATOS.mkdir(parents=True, exist_ok=True)
    for viejo in DATOS.glob("*.json"):
        viejo.unlink()
    anios = {}
    for (cual, clase), registros in sorted(grupos.items()):
        guardar(DATOS / f"{cual}-{clase}.json", {"licitaciones": registros})
        anios.setdefault(cual, {})[clase] = len(registros)
    for anuncios in proyectos.values():
        anuncios.sort(key=lambda a: a["fecha"])
    guardar(DATOS / "vinculos.json", proyectos)
    guardar(UNIDOS_BOCM, unidos_bocm or {})
    guardar(INDICE, {**cabecera, "anios": anios, "proyectos": len(proyectos)})
    guardar(TAREAS, tareas)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dias", type=int, default=45, help="días a cargar la primera vez")
    parser.add_argument("--max-paginas", type=int, default=400, help="tope por fuente")
    parser.add_argument("--minutos-direcciones", type=float, default=20,
                        help="tiempo máximo para buscar direcciones exactas en CartoCiudad")
    parser.add_argument("--dias-boe", type=int, default=400, help="días del BOE la primera vez")
    parser.add_argument("--minutos-boe", type=float, default=30,
                        help="tiempo máximo para leer el texto de los anuncios del BOE")
    parser.add_argument("--historico", type=int, default=0,
                        help="meses a reconstruir desde los ficheros mensuales, una sola vez")
    parser.add_argument("--minutos-historico", type=float, default=255,
                        help="tiempo máximo para la carga de ficheros mensuales")
    parser.add_argument("--minutos-total", type=float, default=float("inf"),
                        help="tiempo máximo de toda la ejecución; cada fase se recorta para"
                             " que siempre quede tiempo de guardar")
    args = parser.parse_args()
    fin_total = time.time() + args.minutos_total * 60

    def minutos(deseados, reserva):
        """Los minutos pedidos, sin pasar del total menos lo que necesitan las fases siguientes."""
        return max(0.0, min(deseados, (fin_total - time.time()) / 60 - reserva))

    registros, meta = leer_datos()
    marcas = meta.get("marcas", {})
    historico = meta.get("historico", 0)
    cargados = set(meta.get("cargados", []))
    if meta.get("criterios") != VERSION_CRITERIOS and args.historico:
        historico, cargados = 0, set()
    borrados, errores = {}, []
    ahora = datetime.now(timezone.utc)
    geo = cargar_geocodificador()

    if args.historico > historico:
        if cargar_historico(args.historico, ahora, registros, borrados, marcas, cargados, geo,
                            minutos(args.minutos_historico, 120)):
            historico = args.historico

    for nombre, url in FUENTES.items():
        if nombre in marcas:  # un día de solape por si hubo publicaciones tardías
            desde = fecha(marcas[nombre]) - timedelta(days=1)
        else:
            desde = ahora - timedelta(days=args.dias)
        try:
            mas_reciente, completo = recorrer(
                nombre, url, desde, registros, borrados, geo, args.max_paginas,
                time.time() + minutos(60, 90) * 60)
        except (OSError, ET.ParseError) as error:
            errores.append(f"{nombre}: {error}")
            continue
        if not completo:
            # Sin llegar a la marca anterior queda un hueco: se mantiene la marca para cubrirlo
            print(f"AVISO: {nombre} no llegó a la marca anterior; se completará en otra ejecución")
        elif mas_reciente:
            marcas[nombre] = mas_reciente.isoformat()

    print("Recolocados según el título:", recolocar(registros, geo), flush=True)

    # Anuncios del BOE: la primera vez, los últimos 400 días; después, desde el último leído
    hoy = ahora.date()
    hasta_boe = meta.get("boe_hasta") if meta.get("boe_version") == boe.VERSION else None
    if not hasta_boe:  # clasificación nueva: se descartan los anuncios y se vuelven a leer
        registros = {k: v for k, v in registros.items() if v["tipo"] != "boe"}
    desde_boe = (datetime.fromisoformat(hasta_boe).date() - timedelta(days=2) if hasta_boe
                 else hoy - timedelta(days=args.dias_boe))
    ultimo = boe.leer(desde_boe, hoy, registros, geo)
    if ultimo:
        hasta_boe = ultimo.isoformat()
    textos = leer_json(TEXTOS_BOE, {})
    print("BOE, municipio según el texto:",
          boe.precisar_textos(registros, geo, textos, minutos(args.minutos_boe, 70) * 60),
          flush=True)
    guardar(TEXTOS_BOE, textos)
    print("BOE leído hasta", hasta_boe, "-",
          sum(r["tipo"] == "boe" for r in registros.values()), "anuncios", flush=True)

    # Aunque la Plataforma no responda, se guarda lo que hay y lo leído del BOE
    fechas_madrid = leer_json(FECHAS_MADRID, {})
    try:
        print("Comunidad de Madrid:", madrid.leer(registros, geo, fechas_madrid, hoy.isoformat()),
              flush=True)
    except (OSError, ValueError) as error:
        print("AVISO: Comunidad de Madrid sin leer:", error, flush=True)
    guardar(FECHAS_MADRID, fechas_madrid)

    # Boletines autonómicos: el BOA desde el último día leído (la primera vez, un año)
    hasta_boa = meta.get("boa_hasta")
    try:
        ultimo_boa, resumen_boletines = autonomicos.leer(
            registros, geo, datetime.fromisoformat(hasta_boa).date() if hasta_boa else None, hoy,
            time.time() + minutos(20, 60) * 60)
        hasta_boa = ultimo_boa.isoformat() if ultimo_boa else hasta_boa
        print("Boletines autonómicos:", resumen_boletines, "- BOA hasta", hasta_boa, flush=True)
    except (OSError, ValueError) as error:
        print("AVISO: boletines autonómicos sin leer:", error, flush=True)

    unidos_bocm = leer_json(UNIDOS_BOCM, {})
    estado_bocm = meta.get("bocm", {})
    try:
        estado_bocm, resumen_bocm = bocm.leer(registros, unidos_bocm, estado_bocm, geo, hoy,
                                              time.time() + minutos(40, 60) * 60)
        print("BOCM:", resumen_bocm, flush=True)
    except (OSError, ValueError, ET.ParseError) as error:
        print("AVISO: BOCM sin leer:", error, flush=True)

    if len(errores) == len(FUENTES):
        print("AVISO: no se pudo leer ninguna fuente de licitaciones:", "; ".join(errores))

    for clave, cuando in borrados.items():
        if clave in registros and cuando >= fecha(registros[clave]["actualizado"]):
            del registros[clave]
    lista = [{"id": k, **v} for k, v in registros.items()]
    # El segundo enlace de lo que también salió en el BOCM
    por_id = {r["id"]: r for r in lista}
    for unido in unidos_bocm.values():
        if unido["a"] in por_id:
            por_id[unido["a"]]["bocm"] = unido["url"]

    cache = (json.loads(CACHE_DIRECCIONES.read_text(encoding="utf-8"))
             if CACHE_DIRECCIONES.exists() else {})
    # Primero las abiertas y, dentro de cada grupo, las más recientes
    lista.sort(key=lambda r: r["actualizado"], reverse=True)
    orden = {id(r): i for i, r in enumerate(lista)}
    resumen = direcciones.precisar(
        lista, cache, minutos(args.minutos_direcciones, 5) * 60,
        lambda r: (r["estado"] in ESTADOS_CERRADOS, orden[id(r)]))
    CACHE.mkdir(exist_ok=True)
    CACHE_DIRECCIONES.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    print("Direcciones exactas:", resumen)
    # Al final, para que ni el municipio ni la sede del organismo los saquen de su sitio
    print("En un lugar conocido (estación, aeropuerto, puerto):",
          conocidos.Conocidos().fijar(lista), flush=True)
    lista.sort(key=lambda r: fecha(r["actualizado"]), reverse=True)

    criterios = VERSION_CRITERIOS if args.historico else meta.get("criterios")
    guardar_datos(lista, {"generado": ahora.isoformat(), "marcas": marcas,
                          "historico": historico, "cargados": sorted(cargados),
                          "criterios": criterios, "boe_hasta": hasta_boe,
                          "boe_version": boe.VERSION, "boa_hasta": hasta_boa,
                          "bocm": estado_bocm}, unidos_bocm)
    sin_punto = sum(r["lat"] is None for r in lista)
    print(f"{len(lista)} licitaciones guardadas ({sin_punto} sin ubicación)")
    for error in errores:
        print("AVISO: fuente con error:", error)


if __name__ == "__main__":
    main()
