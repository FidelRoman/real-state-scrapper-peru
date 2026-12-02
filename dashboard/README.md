# Dashboard del mercado inmobiliario de Lima

Tablero web (HTML + JS, sin build step) sobre los datos que scrapea este repo.
Mapa con coropleta por distrito, filtros cruzados, siete gráficos y tabla de unidades.

## Mapa sin API key

El mapa usa Leaflet con las teselas de OpenStreetMap Standard
(`https://tile.openstreetmap.org/{z}/{x}/{y}.png`), sin clave ni registro.
Las etiquetas vienen incluidas; el tema oscuro se aplica con CSS solo al mapa base,
sin cambiar los colores de los proyectos, distritos o leyendas.

Se mantiene la atribución visible y la caché normal del navegador conforme a la
[política de uso de teselas](https://operations.osmfoundation.org/policies/tiles/).
No se precargan mapas ni se ofrecen descargas sin conexión.

## Regenerar los datos

```bash
python dashboard/build_data.py
```

Fuentes que combina:

| Fuente | Qué aporta |
|---|---|
| `data/projects_data.csv` | catálogo público actual de departamentos, oficinas, casas y lotes en los ubigeos de Lima configurados |
| Google Sheet `projects_data_updated` | coordenadas revisadas; tienen prioridad sobre las del catálogo para proyectos existentes |
| Google Sheet `ubigeos` | nombres de distrito y polígonos (`geo_shape`) |
| `data/departments_info_new_*.csv` | unidades (modelo, área, precio, dormitorios, entrega) |

Las credenciales salen de `tools.json` en la raíz del repo o de la variable de entorno
`GOOGLE_SERVICE_ACCOUNT_JSON`. **Si no hay ninguna de las dos**, el script usa el
snapshot commiteado en `dashboard/snapshot/` y funciona igual (con las coordenadas de
la última ejecución con credenciales y las del catálogo para proyectos nuevos).

El catálogo se lee de `search_all_data` en los listados públicos de Nexo, con una
validación del total para evitar usar únicamente las primeras 24 tarjetas. El API
antiguo `/api/get_project_by_district` ya no se utiliza.

Si una ficha devuelve HTTP 403/404, falla la red o no hay modelos legibles, se conserva
el último detalle válido de ese proyecto. Los modelos nuevos reemplazan los anteriores
solo cuando se obtienen correctamente. Cada CSV, incluso un bloque sin modelos, lleva
cabecera; el ETL también tolera archivos antiguos sin cabecera. Si no existe ningún
modelo válido, el proceso falla y no publica un tablero vacío.

`data/scrape_status.json` registra los proyectos actualizados, los que conservan detalle
anterior, los que no tienen detalle y los errores de la fuente. El dashboard muestra
**detalle parcial**, o **detalle anterior** si no se actualizó ninguna ficha. El resumen está disponible al pasar el cursor
sobre la fecha del catálogo. La fecha se muestra en `America/Lima`.

Salida — commiteada, porque es lo que sirve GitHub Pages:

- `dashboard/data/dashboard.json` — proyectos y unidades ya normalizados
- `dashboard/data/districts.geojson` — polígonos con métricas por distrito

Variables opcionales:

- `USD_PEN` — tipo de cambio para pasar a soles las unidades en dólares (por defecto `3.75`).

## Verlo en local

```bash
python -m http.server 8765 --directory dashboard
```

Y abrir <http://localhost:8765>. Hace falta un servidor HTTP: abrir el `index.html`
directamente con `file://` no deja que el navegador haga `fetch` de los JSON.

## Publicación

El workflow `.github/workflows/scraper.yml` verifica las regresiones y regenera los datos
cada domingo. `.github/workflows/pages.yml` publica `dashboard/` después de un scraper
exitoso o de un cambio del dashboard en `main`. Un scraper fallido no dispara una nueva
publicación. Para que funcione hay que hacer dos cosas una sola vez:

1. Crear el secret `GOOGLE_SERVICE_ACCOUNT_JSON` con el contenido de `tools.json`
   (Settings → Secrets and variables → Actions). Sin él el sitio se publica igual,
   pero las coordenadas dejan de refrescarse.
2. Activar Pages: Settings → Pages → Source: **GitHub Actions**.

Verificación local de la automatización:

```bash
python -m unittest discover -s tests -v
python projects/get_projects.py
python departments/run_project_info_batch.py
python dashboard/build_data.py
```

## Notas de diseño

- Precios normalizados a soles; el tooltip conserva la moneda original.
- Las unidades con precio 0 en la fuente cuentan como stock pero no entran en las
  medianas de S/ /m².
- Con filtros de unidad activos (dormitorios, tipo, entrega, precio, área) solo se
  muestran proyectos con al menos un modelo que los cumpla; sin ellos aparecen también
  los ~109 proyectos que todavía no tienen detalle de unidades scrapeado.
- Paletas verificadas para daltonismo y contraste sobre la superficie oscura `#14171d`:
  categórica de 3 etapas, rampa ordinal de dormitorios y rampa secuencial de la coropleta.
- `window.dashboard` expone `map`, `charts`, `filtros` y `render()` para depurar desde
  la consola del navegador.
