import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import boe


class Clasificar(unittest.TestCase):
    def test_informacion_publica_de_un_proyecto(self):
        self.assertEqual(boe.clasificar("5B", "Información pública del estudio informativo de la A-1"), "IP")

    def test_expropiacion_aparte(self):
        for titulo in ("Información pública a efectos de declaración de la necesidad de ocupación"
                       " del Proyecto de Construcción de la variante",
                       "Información pública de la relación de bienes y derechos afectados por el"
                       " Proyecto de mejora del ramal",
                       "Convocatoria al levantamiento de actas previas a la ocupación del proyecto X"):
            self.assertEqual(boe.clasificar("5B", titulo), "EX", titulo)

    def test_declaracion_de_impacto(self):
        titulo = "Resolución por la que se formula declaración de impacto ambiental del proyecto X"
        self.assertEqual(boe.clasificar("3", titulo), "IA")

    def test_descarta_aguas(self):
        titulo = "Información pública de la concesión de un aprovechamiento de aguas. Proyecto de riego"
        self.assertIsNone(boe.clasificar("5B", titulo))

    def test_descarta_normas_y_concursos(self):
        for titulo in ("Información pública del proyecto de Decreto del plan de un embalse",
                       "Audiencia del Anteproyecto de Ley de montes",
                       "Información pública: oferta al concurso público. Proyecto de bar"):
            self.assertIsNone(boe.clasificar("5B", titulo), titulo)

    def test_descarta_contratacion(self):
        self.assertIsNone(boe.clasificar("5A", "Licitación del anteproyecto de un puente"))


class Oficinas(unittest.TestCase):
    def test_la_sede_que_anuncia_no_es_el_lugar(self):
        titulo = "Anuncio de la Demarcación de Carreteras del Estado en Madrid sobre el proyecto"
        self.assertNotIn("Madrid", boe.OFICINA.sub(r"\1", titulo))


class Nombres(unittest.TestCase):
    def test_nombre_propio(self):
        self.assertEqual(boe.nombre_propio("COMUNIDAD AUTÓNOMA DE ANDALUCÍA"),
                         "Comunidad Autónoma de Andalucía")


class Leer(unittest.TestCase):
    def test_para_en_el_primer_fallo(self):
        def pedir(dia):
            if dia.day == 3:
                raise OSError("sin red")
            return None

        ultimo = boe.leer(date(2026, 1, 1), date(2026, 1, 5), {}, None, pedir)
        self.assertEqual(ultimo, date(2026, 1, 2))


if __name__ == "__main__":
    unittest.main()
