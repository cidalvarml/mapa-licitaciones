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
leen las novedades. Los expedientes abiertos se conservan 365 días sin cambios y los cerrados 90.

## Probar en local

```powershell
python scripts/actualizar.py --dias 3
```

```powershell
python -m http.server 8765 --directory web
```

Después, abrir <http://localhost:8765>.

## Límites

- La ubicación es aproximada: centro del municipio o, si no consta, de la provincia o comunidad.
  Cuando falta el lugar de ejecución se usa la dirección del órgano de contratación.
- No aparecen contratos menores ni expedientes sin actividad en el periodo cargado.
- GitHub puede desactivar las tareas programadas de un repositorio público tras 60 días sin
  actividad; se reactivan desde la pestaña *Actions*.

## Fuentes

- [Plataforma de Contratación del Sector Público](https://contrataciondelestado.es/)
- [GeoNames](https://www.geonames.org/), licencia CC BY 4.0
- Mapa base © [OpenStreetMap](https://www.openstreetmap.org/copyright)
