import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from conocidos import Conocidos  # noqa: E402

CONOCIDOS = Conocidos()


def nombre(titulo):
    lugar = CONOCIDOS.buscar(titulo)
    return lugar["nombre"] if lugar else None


class Buscar(unittest.TestCase):
    def test_estaciones_aeropuertos_y_puertos(self):
        casos = {
            "Remodelación de la estación de Madrid-Chamartín-Clara Campoamor": "Estación de Madrid-Chamartín",
            "Escaleras mecánicas en la estación de Atocha": "Estación de Madrid-Puerta de Atocha",
            "Obras en el Aeropuerto de Barajas": "Aeropuerto Adolfo Suárez Madrid-Barajas",
            "Limpieza del aeropuerto Josep Tarradellas Barcelona-El Prat":
                "Aeropuerto Josep Tarradellas Barcelona-El Prat",
            "Obres a l'aeroport de Barcelona-El Prat": "Aeropuerto Josep Tarradellas Barcelona-El Prat",
            "Dragado del puerto de Algeciras": "Puerto de la Bahía de Algeciras",
            "Ampliación del Port de Barcelona": "Puerto de Barcelona",
            "Obras en la Estació de França de Barcelona": "Estación de Francia (Barcelona)",
            "Pavimentación en el aeropuerto de Madrid-Cuatro Vientos": "Aeropuerto de Madrid-Cuatro Vientos",
            "Nuevo vestíbulo. Madrid-Chamartín": "Estación de Madrid-Chamartín",
        }
        for titulo, esperado in casos.items():
            with self.subTest(titulo=titulo):
                self.assertEqual(nombre(titulo), esperado)

    def test_no_son_el_lugar(self):
        for titulo in (
            "Estación depuradora de aguas residuales de León",
            "Estación de autobuses de Burgos",
            "Rehabilitación de la estación de Valencia de Alcántara",
            "Acondicionamiento del puerto de Somosierra en la N-I",
            "Junta Municipal de Chamartín: reforma del centro cultural",
            "Estación del Norte en Madrid",  # le falta Valencia
            "Línea Madrid-Chamartín - Hendaya. Renovación de vía",
            "Línea 200 Madrid-Chamartín-Barcelona-Estació de França. Cerramientos en Coslada",
            "Línea 300: Madrid Chamartín-Valencia Estación del Norte. Catenaria en La Roda",
            "Viaducto de la línea 030 (Bif. Málaga-AV -Málaga María Zambrano)",
        ):
            with self.subTest(titulo=titulo):
                self.assertIsNone(nombre(titulo))


class Fijar(unittest.TestCase):
    def test_pone_el_punto_y_respeta_lo_exacto(self):
        registros = [
            {"titulo": "Pista del aeropuerto de Barajas", "lat": 40.4, "lon": -3.7,
             "precision": "centro del municipio (según el título)"},
            {"titulo": "Pista del aeropuerto de Barajas", "lat": 40.47, "lon": -3.56,
             "precision": "dirección exacta (según el título)"},
            {"titulo": "Obras en la estación de Oviedo", "lat": None, "lon": None, "precision": None},
        ]
        self.assertEqual(CONOCIDOS.fijar(registros), 2)
        self.assertTrue(registros[0]["precision"].startswith("lugar conocido (Aeropuerto"))
        self.assertEqual(registros[1]["precision"], "dirección exacta (según el título)")
        self.assertIsNotNone(registros[2]["lat"])
        self.assertEqual(CONOCIDOS.fijar(registros), 0)  # una segunda vez no cambia nada

    def test_estacion_lejos_del_municipio_del_titulo(self):
        # El título sitúa la obra en Aranda de Duero: Chamartín es solo una referencia
        registro = {"titulo": "Desvío de la estación de Madrid-Chamartín, en Aranda de Duero",
                    "lat": 41.67041, "lon": -3.6892,
                    "precision": "centro del municipio (según el título)"}
        self.assertEqual(CONOCIDOS.fijar([registro]), 0)

    def test_aeropuerto_aunque_el_municipio_declarado_sea_otro(self):
        registro = {"titulo": "Marquesinas. Aeropuerto De Asturias", "lat": 43.41476, "lon": -6.70381,
                    "precision": "centro del municipio (lugar de ejecución declarado)"}
        self.assertEqual(CONOCIDOS.fijar([registro]), 1)
        self.assertEqual(registro["precision"], "lugar conocido (Aeropuerto de Asturias)")


if __name__ == "__main__":
    unittest.main()
