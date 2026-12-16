import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from vinculos import agrupar, claves, nombre_del_proyecto


def anuncio(ident, tipo, titulo, expediente=""):
    return {"id": ident, "tipo": tipo, "titulo": titulo, "expediente": expediente}


class Claves(unittest.TestCase):
    def test_nucleo_comun_de_obra_y_asistencia(self):
        self.assertEqual(claves(anuncio("a", "obras", "14-SE-5130.A; 54.1121/25 Autovía SE-40")),
                         {"SE-5130"})
        self.assertEqual(claves(anuncio("b", "tecnicos", "30.1160/25; AT-SE-5130.A Control")),
                         {"SE-5130"})

    def test_una_carretera_no_es_una_clave(self):
        self.assertEqual(claves(anuncio("a", "obras", "Refuerzo de la carretera ZA-P-2665")), set())


class Agrupar(unittest.TestCase):
    def test_por_clave_y_por_nombre(self):
        registros = [
            anuncio("obra", "obras", "38-O-6540; 51.738/25 Estabilización del talud en la A-8"),
            anuncio("boe1", "boe", "Anuncio de expropiación de la obra 38-O-6540"),
            anuncio("boe2", "boe", 'Información pública del "Proyecto de construcción del acceso'
                                   ' ferroviario al Puerto Exterior de A Coruña"'),
            anuncio("obra2", "obras", "Ejecución de las obras del Proyecto Constructivo del Acceso"
                                      " Ferroviario al Puerto exterior de A Coruña"),
            anuncio("suelta", "obras", "Reforma de un colegio"),
        ]
        grupos = agrupar(registros)
        self.assertEqual(grupos["obra"], grupos["boe1"])
        self.assertEqual(grupos["boe2"], grupos["obra2"])
        self.assertNotEqual(grupos["obra"], grupos["boe2"])
        self.assertNotIn("suelta", grupos)

    def test_nombre_generico_no_vale(self):
        self.assertIsNone(nombre_del_proyecto('Anuncio del "Proyecto de construcción de la obra"'))


if __name__ == "__main__":
    unittest.main()
