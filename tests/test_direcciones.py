import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from direcciones import coincide, extraer_calle, extraer_pk, palabras, partir_linea


class Titulos(unittest.TestCase):
    def test_una_calle_con_numero(self):
        self.assertEqual(extraer_calle("Muro construcción en Calle Real 14 COBETA"),
                         ["calle", "Real", "14"])

    def test_una_plaza_sin_numero(self):
        self.assertEqual(extraer_calle("Reurbanización de la Plaza de La Paz"),
                         ["plaza", "de La Paz", ""])

    def test_varias_vias_no_vale(self):
        self.assertIsNone(extraer_calle("Calle González Calvo, Paseo del Ambulatorio y Guadalquivir"))
        self.assertIsNone(extraer_calle("Reasfaltado. Calle Victoria, Toledo, Padilla"))
        self.assertIsNone(extraer_calle("Pavimentación de calles en el casco urbano"))
        self.assertIsNone(extraer_calle("Pavimentación rúa Roberto Forján e outros"))

    def test_numero_tras_coma(self):
        self.assertEqual(extraer_calle("local en la calle Mariano Benlliure, nº 6, de Elche"),
                         ["calle", "Mariano Benlliure", "6"])

    def test_nombre_en_minusculas_no_vale(self):
        self.assertIsNone(extraer_calle("Arreglo del camino rural de acceso"))

    def test_ronda_como_pueblo_no_es_calle(self):
        self.assertIsNone(extraer_calle("Polideportivo de Ronda (Málaga)"))

    def test_carretera_con_pk(self):
        self.assertEqual(extraer_pk("Restitución en la carretera N-330 en el pk 532+850"),
                         ["N-330", 532])
        self.assertIsNone(extraer_pk("Mejora de la N-330 y la A-23"))
        self.assertIsNone(extraer_pk("Mejora de la N-330"))

    def test_formatos_de_punto_kilometrico(self):
        casos = {
            "Variante de Seròs, de la LP-7041, PK 11+675 en la C-45, PK 15+410": ["LP-7041", 11],
            "Refuerzo de firme en la DP 3203 PK 8+400 al 12+500 (Oza-Cesuras)": ["DP-3203", 8],
            "Estabilización entre los P.K. 450,390 y 450,440 de la N-I sentido Irun": ["N-I", 450],
            "viaducto del barranco en el P.K. 441+500 de la A-7, provincia de Almería": ["A-7", 441],
            "Acondicionamiento de la carretera RM-A15 Tramo 1 (Antiguo P.K. 3+000)": ["RM-A15", 3],
            "Nova rotonda al PK 17+100 de la carretera C-1413b. TM Centelles": ["C-1413B", 17],
            "autovía A-49 P.\nK. 31+550": ["A-49", 31],
            "Enlace en el P.K. 13+300 de la carretera M-506 y accesos": ["M-506", 13],
        }
        for titulo, esperado in casos.items():
            self.assertEqual(extraer_pk(titulo), esperado, titulo)

    def test_sin_carretera_clara(self):
        self.assertIsNone(extraer_pk("Renovación de vía entre Amara y Anoeta (PK 1+366 a 1+492)"))
        self.assertIsNone(extraer_pk("Obras en la CV-834 y la CV-83, entre el PK 4+300 y el 6+300"))
        self.assertIsNone(extraer_pk("Sustitución de traviesas en la línea RFIG-100, PK 190+300"))


class Coincidencias(unittest.TestCase):
    def candidato(self, direccion, tipo="CALLE", clase="callejero", municipio="28059"):
        return {"address": direccion, "tip_via": tipo, "type": clase, "muniCode": municipio}

    def test_nombre_identico(self):
        c = self.candidato("CALLE MAYOR 3, Fuente el Saz de Jarama", clase="portal")
        self.assertTrue(coincide(c, "28059", "calle", palabras("Mayor")))

    def test_nombre_parecido_no_vale(self):
        c = self.candidato("CALLE FEDERICO ALCACER AGUILAR, Valencia")
        self.assertFalse(coincide(c, "28059", "calle", palabras("Alcacer")))

    def test_otro_municipio_no_vale(self):
        c = self.candidato("CALLE MAYOR, Algete", municipio="28009")
        self.assertFalse(coincide(c, "28059", "calle", palabras("Mayor")))

    def test_otro_tipo_de_via_no_vale(self):
        c = self.candidato("AVENIDA MAYOR, Fuente el Saz de Jarama", tipo="AVENIDA")
        self.assertFalse(coincide(c, "28059", "calle", palabras("Mayor")))


class Lineas(unittest.TestCase):
    def test_partir(self):
        self.assertEqual(partir_linea("Plaza de España, 1"), ["plaza", "de España", "1"])
        self.assertEqual(partir_linea("C/ Mayor nº 3"), ["calle", "Mayor", "3"])
        self.assertEqual(partir_linea("Marcos Trujillo, 1"), ["", "Marcos Trujillo", "1"])
        self.assertEqual(partir_linea("Plaza Mayor s/n"), ["plaza", "Mayor", ""])


if __name__ == "__main__":
    unittest.main()
