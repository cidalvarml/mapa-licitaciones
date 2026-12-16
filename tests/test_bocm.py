import json
import sys
import time
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import bocm  # noqa: E402

PAGINA = """
<h3>Sección: <strong>I. COMUNIDAD DE MADRID</strong> | D) Anuncios</h3>
<h4>
  CONSEJERÍA DE MEDIO AMBIENTE, AGRICULTURA E INTERIOR </h4>
<article id="node-1" class="node" about="/bocm-20261209-41">
 <div class="field field-name-field-short-description"><div class="field-items">
 <div class="field-item even"><p>Impacto ambiental<br />– Resolución de 23 de noviembre de 2026, de la
 Dirección General, por la que se acuerda hacer público el Informe de Impacto Ambiental del proyecto
 “Planta solar fotovoltaica Los Llanos de 5 MW y su línea de evacuación”, en el término municipal de
 Pinto (SIA 25/310)</p></div></div></div>
</article>
<article id="node-2" class="node" about="/bocm-20261209-42">
 <div class="field field-name-field-short-description"><div class="field-items">
 <div class="field-item even"><p>Convenio<br />– Convenio de colaboración con el Ayuntamiento de Getafe</p></div></div></div>
</article>
<h3>
  Sección: <strong>III. ADMINISTRACIÓN LOCAL AYUNTAMIENTOS</strong>  </h3>
<article id="node-3" class="node" about="/bocm-20261209-85">
 <div class="field field-name-field-short-description"><div class="field-items">
 <div class="field-item even"><p>– Pozuelo de Alarcón. Urbanismo. Proyecto urbanización</p></div></div></div>
</article>
<article id="node-4" class="node" about="/bocm-20261209-86">
 <div class="field field-name-field-short-description"><div class="field-items">
 <div class="field-item even"><p>– Getafe. Licencias. Licencia actividad</p></div></div></div>
</article>
<h3>Sección: <strong>II. DISPOSICIONES Y ANUNCIOS DEL ESTADO</strong></h3>
<article id="node-5" class="node" about="/bocm-20261209-59">
 <div class="field field-name-field-short-description"><div class="field-items">
 <div class="field-item even"><p>– Ministerio de Transportes y Movilidad Sostenible. ADIF. Expropiación</p></div></div></div>
</article>
"""

TEXTOS = {
    41: "Impacto ambiental. Resolución ... en el término municipal de Pinto (SIA 25/310).",
    85: ("III. ADMINISTRACIÓN LOCAL AYUNTAMIENTO DE POZUELO DE ALARCÓN URBANISMO 85Pozuelo de "
         "Alarcón. Urbanismo. Proyecto urbanización Se pone en general conocimiento que la Junta "
         "de Gobierno Local ha acordado: Aprobar inicialmente el proyecto de urbanización del APR "
         "3.3-05 Camino del Monte I. Someter el expediente a información pública por veinte días."),
    59: ("II. DISPOSICIONES Y ANUNCIOS DEL ESTADO 59Ministerio de Transportes y Movilidad Sostenible. "
         "ADIF. Expropiación Anuncio de ADIF-Alta Velocidad por el que se somete a información pública "
         "a efectos de declaración de la necesidad de ocupación el Proyecto Básico Global de la "
         "Transformación de la Estación de Madrid-Chamartín-Clara Campoamor. En cumplimiento de los "
         "artículos 18 y 19.1 de la Ley de Expropiación Forzosa se abre un período."),
}


class Geo:
    """Sitúa en un punto fijo los títulos que nombran un municipio conocido."""

    def situar(self, titulo, nuts, obra, organo, organismo=""):
        for nombre, punto in (("Pozuelo de Alarcón", (40.43, -3.81)), ("Pinto", (40.24, -3.70))):
            if nombre in titulo:
                return (*punto, bocm.MUNI_TITULO, "28000")
        return (40.4, -3.7, "centro de la provincia", None)


class Descargas:
    def __init__(self, paginas):
        self.paginas, self.pedidas = paginas, []

    def __call__(self, url):
        self.pedidas.append(url)
        if url == bocm.SUMARIOS:
            return ("<rss><channel><item><link>https://www.bocm.es/boletin-completo/"
                    "BOCM-20261209/295</link></item></channel></rss>")
        if "/boletin-completo/" in url:
            return self.paginas.get(url.rsplit("BOCM-", 1)[1])
        orden = int(url.rsplit("-", 1)[1].split(".")[0])
        return json.dumps({"text": TEXTOS.get(orden, "")})


class Leer(unittest.TestCase):
    def leer(self, registros, unidos=None, estado=None, paginas=None):
        unidos = {} if unidos is None else unidos
        descargas = Descargas(paginas or {"20261209/295": PAGINA})
        nuevo, _ = bocm.leer(registros, unidos, estado or {}, Geo(), date(2026, 12, 16),
                             time.time() + 60, descargas)
        return nuevo, unidos, descargas

    def test_elige_como_el_boe_y_el_urbanismo_con_informacion_publica(self):
        registros = {}
        estado, _, descargas = self.leer(registros)
        self.assertEqual(sorted(registros), ["BOCM-20261209-41", "BOCM-20261209-59", "BOCM-20261209-85"])
        self.assertEqual(registros["BOCM-20261209-41"]["estado"], "AIA")
        self.assertEqual(registros["BOCM-20261209-59"]["estado"], "AEX")
        pozuelo = registros["BOCM-20261209-85"]
        self.assertEqual(pozuelo["estado"], "AIP")
        self.assertTrue(pozuelo["titulo"].startswith("Pozuelo de Alarcón. Urbanismo. Proyecto urbanización: "
                                                     "Proyecto de urbanización del APR"))
        self.assertEqual((pozuelo["lat"], pozuelo["precision"]), (40.43, bocm.MUNI_TITULO))
        self.assertEqual(pozuelo["url"], "https://www.bocm.es/bocm-20261209-85")
        # Solo se descarga el texto de lo que puede interesar, no el convenio ni la licencia
        self.assertFalse(any(u.endswith(("-42.json", "-86.json")) for u in descargas.pedidas))
        self.assertEqual(estado["hasta"], ["2026-12-09", 295])

    def test_lo_que_ya_esta_gana_un_enlace_en_vez_de_otro_punto(self):
        registros = {
            "boe-1": {"tipo": "boe", "titulo": "Anuncio de Adif-Alta Velocidad por el que se somete a "
                      "información pública a efectos de declaración de la necesidad de ocupación el "
                      "Proyecto Básico Global de la Transformación de la Estación de Madrid-Chamartín"},
            "cm-1": {"tipo": "madrid", "titulo": "SIA 25/310 Planta solar fotovoltaica Los Llanos"},
        }
        _, unidos, _ = self.leer(registros)
        self.assertEqual(unidos["BOCM-20261209-59"]["a"], "boe-1")
        self.assertEqual(unidos["BOCM-20261209-41"]["a"], "cm-1")
        self.assertNotIn("BOCM-20261209-59", registros)
        self.assertIn("BOCM-20261209-85", registros)

    def test_se_une_despues_si_el_igual_llega_mas_tarde(self):
        registros = {}
        self.leer(registros)
        registros["cm-1"] = {"tipo": "madrid", "titulo": "SIA 25/310 Planta solar fotovoltaica"}
        _, unidos, _ = self.leer(registros, estado={"hasta": ["2026-12-09", 295]})
        self.assertEqual(unidos["BOCM-20261209-41"]["a"], "cm-1")
        self.assertNotIn("BOCM-20261209-41", registros)

    def test_hacia_atras_salta_domingos_y_para_al_empezar_el_anio(self):
        paginas = {"20261209/295": PAGINA, "20261207/294": "", "20260102/1": ""}
        estado, _, descargas = self.leer({}, paginas=paginas)
        self.assertEqual(estado["desde"], ["2026-12-07", 294])
        self.assertIn("https://www.bocm.es/boletin-completo/BOCM-20261208/294", descargas.pedidas)
        # Sin el 293 en los cinco días anteriores se deja de buscar en las siguientes ejecuciones
        self.assertTrue(estado["completo"])
        estado, _, _ = self.leer({}, estado={"hasta": ["2026-01-02", 1], "desde": ["2026-01-02", 1]},
                                 paginas=paginas)
        self.assertTrue(estado["completo"])

    def test_un_corte_guarda_lo_leido_y_hasta_donde_se_llego(self):
        registros = {}
        paginas = {"20261209/295": PAGINA}

        class Cortes(Descargas):
            def __call__(self, url):
                if url.endswith("-85.json"):
                    raise TimeoutError("timed out")
                return super().__call__(url)

        estado, _ = bocm.leer(registros, {}, {}, Geo(), date(2026, 12, 16), time.time() + 60,
                              Cortes(paginas))
        self.assertIn("BOCM-20261209-41", registros)  # lo anterior al corte se queda
        self.assertEqual(estado, {})  # el boletín se vuelve a leer la próxima vez


if __name__ == "__main__":
    unittest.main()
