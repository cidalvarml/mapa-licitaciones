import json
import sys
import time
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import autonomicos
from autonomicos import clasificar


class Clasificar(unittest.TestCase):
    def test_apartados(self):
        self.assertEqual(clasificar(
            "ANUNCIO del Instituto Aragonés de Gestión Ambiental, por el que se da publicidad a la"
            " Resolución por la que se formula informe de impacto ambiental del proyecto de planta"
            " solar en Fuentes de Ebro"), "AIA")
        self.assertEqual(clasificar(
            "ANUNCIO del Servicio Provincial de Huesca, por el que se somete a información pública"
            " la solicitud de declaración de utilidad pública del proyecto de línea eléctrica"), "AEX")
        self.assertEqual(clasificar(
            "ANUNCIO por el que se somete a información pública el estudio informativo de la"
            " variante de Alcañiz"), "AIP")
        self.assertIsNone(clasificar("RESOLUCIÓN por la que se convoca concurso de traslado"))


class LeerBoa(unittest.TestCase):
    def test_un_dia(self):
        anuncios = [{
            "DOCN": "1", "Titulo": "ANUNCIO por el que se somete a información pública el estudio"
            " informativo de la variante de Alcañiz", "Emisor": "DEPARTAMENTO DE FOMENTO",
            "Texto": "", "UrlPdf": "`https://www.boa.aragon.es/doc1´`otro´"}]

        class Geo:
            def situar(self, *args):
                return (41.05, -0.13, "centro del municipio (según el título)", "44013")

        registros = {}
        ultimo = autonomicos.leer_boa(
            date(2026, 12, 15), date(2026, 12, 15), registros, Geo(), time.time() + 60,
            descargar=lambda url: json.dumps(anuncios).encode("latin-1"))
        self.assertEqual(ultimo, date(2026, 12, 15))
        r = registros["BOA-1"]
        self.assertEqual((r["estado"], r["boletin"], r["url"]),
                         ("AIP", "BOA", "https://www.boa.aragon.es/doc1"))
        self.assertEqual(r["f_publicacion"], "2026-12-15")


if __name__ == "__main__":
    unittest.main()
