# Mapa de licitaciones

## 👉 [Abrir el mapa](https://cidalvarml.github.io/mapa-licitaciones/)

Se usa desde el navegador, sin instalar nada.

Mapa web de las licitaciones de **obras** y **servicios técnicos** (redacción de proyectos,
dirección de obra, ingeniería y arquitectura) publicadas en España, con su estado.

## Cómo funciona

1. `scripts/actualizar.py` lee los datos abiertos de la Plataforma de Contratación del Sector
   Público (perfiles de contratante y plataformas agregadas) y filtra obras (tipo 3) y
   servicios (tipo 2) con CPV 710, 712, 713, 714, 715, 90711 o 90712, más los anteproyectos y
   estudios de viabilidad, informativos o ambientales aunque tengan otro CPV.
2. Sitúa cada expediente con la tabla de códigos postales de GeoNames.
   Si el título nombra una gran estación, un aeropuerto o un puerto («estación de
   Madrid-Chamartín», «aeropuerto de Barajas», «puerto de Algeciras»), lo pone en ese sitio:
   la lista está en `scripts/lugares_conocidos.json` (coordenadas de Wikidata), con los nombres
   que identifican cada uno y se puede ampliar a mano.
3. `.github/workflows/actualizar.yml` lo ejecuta cada día a las 9:00 (10:00 en verano) y publica `web/` en GitHub Pages.

La primera ejecución carga los últimos 45 días y puede tardar bastante. Las siguientes solo
leen las novedades.

Para cargar el historial, ejecutar el flujo *Actualizar mapa* desde *Actions* indicando los
meses (o `python scripts/actualizar.py --historico 13` en local).

## Anuncios del BOE

Además de las licitaciones, `scripts/boe.py` recoge del BOE la información pública de
anteproyectos, estudios informativos, proyectos y estudios de impacto ambiental, y las
resoluciones de evaluación ambiental. Los de información pública se separan en dos: los que
hablan de expropiación u ocupación de terrenos (bienes y derechos afectados, necesidad de
ocupación, utilidad pública, actas previas) y el resto. No incluye los boletines autonómicos ni provinciales.
Se sitúan por el municipio que nombra el título; si no lo nombra, por el que nombra el texto
del anuncio: el primero que sigue a «término municipal de» o, si no usa esa fórmula, el más
citado; si tampoco, por la provincia.

## Comunidad de Madrid

`scripts/madrid.py` añade los expedientes en consulta y exposición pública del Portal de
Transparencia de la Comunidad de Madrid, por apartados: proyectos y obras, energía, evaluación
ambiental, urbanismo, expropiaciones, ocupación de vías pecuarias y otros. Las expropiaciones,
las vías pecuarias y los otros salen desmarcados al abrir el mapa.

## Boletines autonómicos

Información pública, expropiaciones y evaluación ambiental de proyectos con los mismos criterios
que el BOE:

- **BOA (Aragón)**: datos abiertos por día con el texto completo; se lee el último año y, si el
  título no da el municipio, se busca en el texto.
- **DOG (Galicia)** y **DOE (Extremadura)**: solo dan por RSS lo publicado estos días, así que se
  van acumulando desde que se empezaron a leer.

### BOCM (Comunidad de Madrid)

Información pública, expropiaciones y evaluación ambiental de la Comunidad y del Estado, y el
urbanismo de los ayuntamientos sometido a información pública (proyectos de urbanización, planes,
estudios de detalle, expropiaciones). Se lee como pide su `robots.txt`: una petición cada 10
segundos, sin el índice XML del boletín. Cada día se leen los boletines nuevos y, con el tiempo
que quede, los anteriores hasta el 1 de enero.

Si el anuncio ya está en el mapa (el mismo del BOE, por la primera frase, o un expediente del
portal de la Comunidad, por su código SIA, el número de acuerdo o el nombre del proyecto entre
comillas), no se añade otro punto: la ficha que ya existe gana el enlace «Ver también en el BOCM».

## Recorrido del proyecto

La ficha de cada anuncio lista los demás del mismo proyecto (estudio, información pública,
expropiaciones, licitación de la obra y de sus asistencias técnicas). Se agrupan por la clave de
obra del Ministerio (por ejemplo «33-T-50170», igual en la obra y en su control y vigilancia) o
por el nombre del proyecto entre comillas de un anuncio cuando aparece entero en una licitación.

## Filtros del mapa

Los datos se guardan en un fichero por año de publicación y no se borran. El mapa muestra el
año en curso; los demás se descargan al elegirlos o al filtrar por fechas.

Texto, estado, tipo, presupuesto entre dos cifras y fechas entre dos días para el anuncio previo,
la publicación, el fin de plazo, la adjudicación y la formalización.

## Probar en local

```powershell
python scripts/actualizar.py --dias 3
```

```powershell
python -m http.server 8765 --directory web
```

Después, abrir <http://localhost:8765>.

## Límites

- Orden de ubicación (la ficha indica cuál se usó):
  1. Dirección exacta o punto kilométrico, buscados en CartoCiudad solo si coinciden sin dudas
     (mismo municipio, tipo de vía, nombre y número).
  2. Centro del municipio de la obra: el que nombra el título, el lugar de ejecución declarado o
     el del ayuntamiento que contrata.
  3. Sede del organismo, con su dirección exacta si se encuentra.
  4. Centro de la provincia o comunidad (también cuando la sede está fuera de la provincia de la obra).
- Las direcciones se buscan poco a poco (60 minutos por ejecución) y se guardan para no repetirlas.
- No aparecen contratos menores ni expedientes sin actividad en el periodo cargado.
- GitHub puede desactivar las tareas programadas de un repositorio público tras 60 días sin
  actividad; se reactivan desde la pestaña *Actions*.

## Fuentes

- [Plataforma de Contratación del Sector Público](https://contrataciondelestado.es/)
- [GeoNames](https://www.geonames.org/), licencia CC BY 4.0
- Mapa base © [OpenStreetMap](https://www.openstreetmap.org/copyright)
