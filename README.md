# Mapa de licitaciones

Mapa web de las licitaciones de **obras** y **servicios técnicos** (redacción de proyectos,
dirección de obra, ingeniería y arquitectura) publicadas en España, con su estado.

## Cómo funciona

1. `scripts/actualizar.py` lee los datos abiertos de la Plataforma de Contratación del Sector
   Público (perfiles de contratante y plataformas agregadas) y filtra obras (tipo 3) y
   servicios (tipo 2) con CPV 710, 712, 713, 714 o 715.
2. Sitúa cada expediente con la tabla de códigos postales de GeoNames.
3. `.github/workflows/actualizar.yml` lo ejecuta cada día y publica `web/` en GitHub Pages.

La primera ejecución carga los últimos 45 días y puede tardar bastante. Las siguientes solo
leen las novedades. Los expedientes se conservan 400 días desde su último cambio.

Para cargar el historial, ejecutar el flujo *Actualizar mapa* desde *Actions* indicando los
meses (o `python scripts/actualizar.py --historico 13` en local).

## Filtros del mapa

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

- La ubicación es aproximada. Manda el lugar que nombre el título; si no nombra ninguno, el
  lugar de ejecución declarado (por nombre de pueblo; el código postal solo de reserva) y, en último caso, la sede del organismo (la ficha lo indica).
- No aparecen contratos menores ni expedientes sin actividad en el periodo cargado.
- GitHub puede desactivar las tareas programadas de un repositorio público tras 60 días sin
  actividad; se reactivan desde la pestaña *Actions*.

## Fuentes

- [Plataforma de Contratación del Sector Público](https://contrataciondelestado.es/)
- [GeoNames](https://www.geonames.org/), licencia CC BY 4.0
- Mapa base © [OpenStreetMap](https://www.openstreetmap.org/copyright)
