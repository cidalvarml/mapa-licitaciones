import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import actualizar
from actualizar import fechas_de_fases
from lugares import MUNI_TITULO, Geocodificador, corregir_coordenadas


def fila(cp, nombre, lat, lon):
    return ["ES", cp, nombre, "", "", "", "", nombre, "", str(lat), str(lon), ""]


GEO = Geocodificador([
    fila("28001", "Madrid", 40.4, -3.7),
    fila("29001", "Málaga", 36.7, -4.4),
    fila("29400", "Ronda", 36.74, -5.17),
    fila("11001", "Cádiz", 36.5, -6.3),
    fila("46199", "Cortes de Pallás", 39.24, -0.94),
    fila("31530", "Cortes", 41.92, -1.42),
])
MADRID = ("28001", "Madrid")
NADA = ("", "")


class Situar(unittest.TestCase):
    def situar(self, titulo, nuts="ES300", organo=MADRID):
        return GEO.situar(titulo, nuts, NADA, organo)

    def test_el_titulo_manda_sobre_la_sede_en_madrid(self):
        lat, lon, precision, _ = self.situar("Redacción del proyecto de un centro cívico en Ronda")
        self.assertEqual((lat, lon), (36.74, -5.17))
        self.assertIn("título", precision)

    def test_municipio_antes_del_parentesis_de_provincia(self):
        self.assertEqual(self.situar("Polideportivo de Ronda (Málaga)", "ES617")[:2], (36.74, -5.17))

    def test_provincia_sin_municipio(self):
        precision = self.situar("Estudio de viabilidad en la provincia de Cádiz")[2]
        self.assertEqual(precision, "centro de la provincia (según el título)")

    def test_no_recorta_nombres_compuestos(self):
        punto = self.situar("Mejora del camino en Cortes de Pallás", "ES523")
        self.assertEqual(punto[:2], (39.24, -0.94))

    def test_una_calle_no_es_un_municipio(self):
        punto = self.situar("Reforma del local de la calle de Ronda")
        self.assertEqual(punto[2], "sede del organismo (centro de su municipio)")

    def test_sin_lugar_en_el_titulo_queda_la_sede(self):
        self.assertEqual(self.situar("Redacción de estudios de viabilidad")[2],
                         "sede del organismo (centro de su municipio)")

    def test_ayuntamiento_que_contrata_da_el_municipio(self):
        punto = GEO.situar("Reforma del parque", "ES300", NADA, MADRID, "Pleno del Ayuntamiento de Madrid")
        self.assertEqual(punto[2], "centro del municipio (ayuntamiento que contrata)")


class ListaDeTerminos(unittest.TestCase):
    geo = Geocodificador([fila("39220", "Valderredible", 42.83, -3.87),
                          fila("09001", "Burgos", 42.34, -3.7),
                          fila("39200", "Valdeolea", 42.95, -4.15)])

    def test_primer_municipio_de_la_lista_aunque_lleve_valle_de(self):
        titulo = ("Anteproyecto del parque eólico, situado en los términos municipales de Valle de"
                  " Valderredible, Valdeolea en Cantabria, Arija en Burgos")
        self.assertEqual(self.geo.situar(titulo, "", NADA, NADA)[:2], (42.83, -3.87))

    def test_la_lista_aclara_la_provincia_del_primero(self):
        geo = Geocodificador([fila("46900", "Torrent", 39.43, -0.47),
                              fila("17123", "Torrent", 41.95, 3.13),
                              fila("46960", "Aldaia", 39.46, -0.46)])
        titulo = "Invernaderos en los términos municipales de Torrent, Aldaia y Picassent"
        self.assertEqual(geo.situar(titulo, "", NADA, NADA)[:2], (39.43, -0.47))

    def test_la_lista_acaba_donde_acaban_los_nombres(self):
        geo = Geocodificador([fila("24001", "León", 42.6, -5.57)])
        titulo = ("Yacimiento del Ayuntamiento de saelices el chico, en el plan de sostenibilidad"
                  " de la Junta de Castilla y León")
        punto = geo.situar(titulo, "", NADA, NADA)
        self.assertFalse(punto and punto[2] == MUNI_TITULO)

    def test_municipio_con_y_en_el_nombre(self):
        geo = Geocodificador([fila("24001", "Quintana y Congosto", 42.4, -6.0),
                              fila("09001", "Congosto", 42.6, -6.5)])
        titulo = "Pavimentación en el municipio de Quintana y Congosto."
        self.assertEqual(geo.situar(titulo, "", NADA, NADA)[:2], (42.4, -6.0))

    def test_si_el_primero_no_se_reconoce_no_vale_el_segundo(self):
        titulo = "Obra en los términos municipales de Inventado y Valdeolea"
        punto = self.geo.situar(titulo, "", NADA, NADA)
        self.assertFalse(punto and punto[2] == MUNI_TITULO)


class CodigoCompartido(unittest.TestCase):
    geo = Geocodificador([fila("19001", "Pueblo Uno", 40.0, -3.0),
                          fila("19001", "Pueblo Dos", 41.0, -3.0)])

    def test_el_nombre_del_pueblo_manda_sobre_el_codigo_postal(self):
        punto = self.geo.situar("Obras", "ES424", ("19001", "Pueblo Dos"), ("", ""))
        self.assertEqual(punto[:2], (41.0, -3.0))

    def test_sin_nombre_reconocible_vale_el_codigo_postal(self):
        punto = self.geo.situar("Obras", "ES424", ("19001", ""), ("", ""))
        self.assertEqual(punto[:2], (40.5, -3.0))


class Coordenadas(unittest.TestCase):
    def test_usa_la_posicion_del_pueblo(self):
        postal = fila("28140", "Fuente El Saz De Jarama", 40.88, -3.51)
        postal[8] = "28059"
        pueblo = ["1", "Fuente el Saz", "", "", "40.63", "-3.51", "P", "PPL",
                  "ES", "", "29", "M", "28059", "", "6000"]
        corregida = next(corregir_coordenadas([postal], [pueblo]))
        self.assertEqual(corregida[9:11], ["40.63", "-3.51"])

    def test_corrige_un_municipio_mal_atribuido(self):
        postal = fila("28189", "El Atazar", 40.93, -3.47)
        postal[6], postal[8] = "M", "28107"
        base = ["", "", "", "", "", "", "", "", "ES", "", "29", "M", "", "", "0"]

        def lugar(nombre, lat, clase, codigo, ine):
            f = list(base)
            f[1], f[4], f[5], f[6], f[7], f[12], f[14] = nombre, lat, "-3.47", clase, codigo, ine, "100"
            return f

        volcado = [lugar("El Atazar", "40.932", "P", "PPL", "28016"),
                   lugar("Atazar, El", "40.929", "A", "ADM3", "28016"),
                   lugar("Patones", "40.86", "P", "PPL", "28107")]
        corregida = next(corregir_coordenadas([postal], volcado))
        self.assertEqual(corregida[7:10], ["Atazar, El", "28016", "40.932"])


class Fases(unittest.TestCase):
    def test_saca_la_fecha_de_cada_fase(self):
        def aviso(tipo, *dias):
            medios = "".join(
                "<AdditionalPublicationStatus><AdditionalPublicationDocumentReference>"
                f"<IssueDate>{d}</IssueDate></AdditionalPublicationDocumentReference>"
                "</AdditionalPublicationStatus>" for d in dias)
            return f"<ValidNoticeInfo><NoticeTypeCode>{tipo}</NoticeTypeCode>{medios}</ValidNoticeInfo>"

        carpeta = ET.fromstring(
            "<c>" + aviso("DOC_CN", "2026-03-05", "2026-03-01")
            + "<TenderResult><AwardDate>2026-05-02</AwardDate></TenderResult>"
            + "<TenderResult><AwardDate>2026-06-01</AwardDate>"
            + "<Contract><IssueDate>2026-06-20</IssueDate></Contract></TenderResult></c>")
        self.assertEqual(fechas_de_fases(carpeta), {
            "f_publicacion": "2026-03-01", "f_adjudicacion": "2026-06-01",
            "f_formalizacion": "2026-06-20"})


class FicherosPorAnio(unittest.TestCase):
    def test_guarda_y_recupera_por_anios(self):
        lista = [
            {"id": "a", "estado": "PUB", "f_publicacion": "2025-11-02",
             "actualizado": "2026-01-01", "_geo": {"c": 1}},
            {"id": "b", "estado": "ADJ", "actualizado": "2026-03-01"},
        ]
        rutas = ("DATOS", "INDICE", "TAREAS")
        antes = [getattr(actualizar, r) for r in rutas]
        with tempfile.TemporaryDirectory() as carpeta:
            base = Path(carpeta)
            actualizar.DATOS = base / "data"
            actualizar.INDICE = base / "data" / "indice.json"
            actualizar.TAREAS = base / "tareas.json"
            try:
                actualizar.guardar_datos(lista, {"historico": 13})
                nombres = sorted(f.name for f in actualizar.DATOS.iterdir())
                registros, meta = actualizar.leer_datos()
            finally:
                for r, valor in zip(rutas, antes):
                    setattr(actualizar, r, valor)
        self.assertEqual(nombres, ["2025-abiertas.json", "2026-cerradas.json", "indice.json",
                                   "vinculos.json"])
        self.assertEqual(registros["a"]["_geo"], {"c": 1})
        self.assertEqual(meta["historico"], 13)


class Criterios(unittest.TestCase):
    def test_estudios_previos_entran_con_cualquier_cpv(self):
        self.assertTrue(actualizar.interesa("2", ["79311000"], "Análisis de viabilidad económica"))
        self.assertFalse(actualizar.interesa("2", ["79311000"], "Encuesta de satisfacción"))
        self.assertFalse(actualizar.interesa("1", ["34100000"], "Vehículos de bajo impacto ambiental"))


if __name__ == "__main__":
    unittest.main()
