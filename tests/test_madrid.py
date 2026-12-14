import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import madrid


class Apartados(unittest.TestCase):
    def test_cada_tipo_en_su_apartado(self):
        casos = {
            "0445/26 Ocupación temporal de la vía pecuaria Colada de San Pedro en Anchuelo": "MO",
            "SIA 26/171 Proyecto de Alcance Regional del Parque Logístico en Meco": "MA",
            "2024P1062 Autorización para la instalación de la planta de almacenamiento en baterías": "ME",
            "Exp 441 Canal de Isabel II - Relación de bienes y derechos: Proyecto de renovación": "MX",
            "Modificación Puntual nº 6 del Plan General de Ordenación Urbana de Pozuelo": "MU",
            "Proyecto de renovación del colector de Arganda": "MP",
            "Expediente de declaración de la pintura Inmaculada Concepción": "MR",
            "Expediente de declaración como BIC de la obra pictórica de Goya": "MR",
        }
        for titulo, codigo in casos.items():
            self.assertEqual(madrid.apartado(titulo), codigo, titulo)


class Lectura(unittest.TestCase):
    def test_tabla_y_fechas(self):
        tabla = ('<tbody><tr class="odd"><td>SIA 26/1 Proyecto en Meco</td><td>Consejería X</td>'
                 '<td>En Plazo de alegaciones</td><td>https://www.comunidad.madrid/transparencia/a</td> </tr>'
                 '<tr><td>B</td><td>C</td><td>Plazo finalizado</td>'
                 '<td>https://www.comunidad.madrid/transparencia/b</td></tr>')
        self.assertEqual(madrid.expedientes(tabla),
                         [("SIA 26/1 Proyecto en Meco", "Consejería X", True, "/transparencia/a"),
                          ("B", "C", False, "/transparencia/b")])
        listado = ('<div class="views-row views-row-1"><div class="views-field views-field-title">'
                   '<span><a href="/transparencia/a">SIA</a></span></div>'
                   '<span class="date-display-start" content="2026-12-10T00:00:00+01:00">'
                   '</span><span class="date-display-end" content="2027-01-11T00:00:00+01:00">')
        self.assertEqual(madrid.fechas_del_listado(listado),
                         {"/transparencia/a": ["2026-12-10", "2027-01-11"]})


if __name__ == "__main__":
    unittest.main()
