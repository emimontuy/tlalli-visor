# Tlalli · Visor de datos de la Ciudad de México (front en Python)

Proyecto académico del curso *Diseño e implementación de innovaciones públicas* (Tecnológico de Monterrey, ago–dic 2026), dentro del reto Carto-Visor con la Agencia Digital de Innovación Pública (ADIP) de la Ciudad de México. No es un sitio oficial.

Tlalli es una cadena que toma datos reales de la ciudad, los vuelve comparables y los presenta en un visor con su procedencia y sus límites. El equipo se dividió en tres partes: quién procesa los datos (pipeline), quién los muestra (este visor) y quién comunica. Yo fui **project manager** del equipo y construí **el visor en Python**, que es el código de este repositorio.

> **Los datos no están incluidos.** Las entregas del pipeline son de uso interno del proyecto y no se publican. Este repositorio contiene solo el código del visor, sus pruebas y los recibos de verificación, así que no se puede correr tal cual.

## Qué hace el visor

Una app de Streamlit con mapas interactivos (Folium) que lee las entregas selladas del pipeline sin modificarlas:

| Módulo | Qué muestra |
|---|---|
| `carto_visor.py` | App principal: sectores y cuadrantes de la SSC CDMX 2026, filtros por alcaldía y sector, cruce de puntos propios con cuadrantes. |
| `entrega.py` | Acceso a la entrega del pipeline: IDs tal cual, filtros antes de unir, caché atada a la huella (SHA-256) del manifiesto. |
| `transporte.py`, `vialidades.py` | Paradas de transporte e indicadores por sector y alcaldía; calles por alcaldía. |
| `modelos.py` | "¿Con qué se relaciona el número de paradas?": modelos OLS y GWR con validación y soporte de los datos. |
| `ambiente.py` | Calidad del aire (PM2.5 mensual, NO₂ satelital) y mapas del sismo del 19S-2017. |
| `superficie.py`, `sensibilidad.py` | Temperatura de la superficie y vegetación, con escenarios de sensibilidad. |
| `optico.py`, `lluvia.py`, `cobertura_dw.py` | Vegetación Sentinel-2, lluvia CHIRPS y cobertura del suelo Dynamic World. |
| `relieve.py`, `topografia.py` | Altura de la superficie y pendiente, con diagnósticos al hacer clic. |
| `conteos.py` | Conteos por AGEB y alcaldía (robo a transeúnte, encharcamientos, establecimientos DENUE), sin convertirlos en tasas. |
| `raster_web.py` | Pone los GeoTIFF en el mapa sin cambiar valores y consulta el valor de un punto. |
| `revisiones.py`, `cruce.py` | Tareas de revisión en campo y cruce exploratorio de puntos con cuadrantes. |
| `accesibilidad.py`, `paginas.py` | Opciones de accesibilidad y las pestañas *Infórmate* y *Solicita y opina*. |

## Cómo trabajamos

- **Entregas con contrato.** Cada versión del pipeline llega como un paquete con manifiesto y huella SHA-256. El visor la verifica al arrancar (`config_visor.json`) y avisa si no coincide.
- **Nada se inventa en el front.** Las cifras salen de los metadatos de la entrega, un dato nulo no se convierte en cero, y "sin dato", "cero" y "sin cobertura" tienen leyendas distintas.
- **Cada capa dice qué mide y qué no.** Por ejemplo, registros no son eventos y asociación no es causa.
- **Pruebas automáticas y recibos.** `tests/probar_visor.py` verifica cada entrega y corre la app completa con `AppTest`. La última corrida: 13 pruebas OK, 0 fallas, 214 ejecuciones de la app sin errores ([`tests/registro_pruebas.txt`](tests/registro_pruebas.txt)). Cada integración deja un recibo con las huellas de lo recibido y del código (`tests/RECIBO_FRONTEND_*.json`, `tests/corridas/`).
- **Revisión humana aparte.** Las observaciones de la revisión y cómo se atendió cada una están en [`tests/RESPUESTA_PUNTO_E.md`](tests/RESPUESTA_PUNTO_E.md).

## Tecnologías

Python 3.14 · Streamlit · GeoPandas · Shapely · Rasterio · Folium · pandas. Versiones en [`requirements.txt`](requirements.txt).

## Cómo se corre (con los datos del proyecto)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
streamlit run carto_visor.py
python tests/probar_visor.py   # pruebas; escribe tests/registro_pruebas.txt
```

Las entregas van en `data/` según `config_visor.json`. `publicar.sh` comparte el visor con el equipo por un túnel con contraseña; la contraseña se lee de una variable de entorno y nunca se guarda en el repositorio.

## Créditos

- Pipeline de datos y entregas: equipo de datos del proyecto (Ricardo Graffe). El lector oficial de la entrega (`lector_i27.py`) es parte de su trabajo y no se incluye aquí.
- Sectores y cuadrantes: Secretaría de Seguridad Ciudadana de la Ciudad de México (2026).
- Repositorios relacionados: [carto-visor](https://github.com/emimontuy/carto-visor) (primer prototipo web) y [carto-visor-evidencia1](https://github.com/emimontuy/carto-visor-evidencia1) (investigación con usuarios).
