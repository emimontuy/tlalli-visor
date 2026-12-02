# Carto-Visor front v03 — respuesta al punto E (I26/I27)

Entrega consumida: Cartovisor_Frontend_Reportes_I27_v1 (ZIP SHA256 186661e8…1484; MANIFIESTO SHA256
744234723c…a5265; verificar_paquete.py: valid=true, 1652 archivos). Se conservan aparte handoff v1 (sectores/
cuadrantes SSC y geometría de trazos) y vialidades ligeras v1. I28 todavía no se integra.

| Observación de la revisión | Qué se hizo en v03 |
|---|---|
| Lector y cachés sin identidad de versión | Se usa `lector_i27.py` sin cambios. Todas las cachés llevan la huella del MANIFIESTO; `config_visor.json` fija release y huella y el visor avisa si no coinciden. Nada se escribe en la carpeta de entrega. |
| Reconstrucción de IDs (`json.loads` / `::`) | Eliminada para datos del pipeline: uniones `unit_id == Feature.id` tal cual, con `for_map=True` y todos los filtros de `asset.join.filters`. El filtro alcaldía/sector del visor es geométrico (punto representativo). El `::` sólo se usa para etiquetar la capa SSC del handoff, nunca para unir. |
| Textos fijos históricos | Cifras desde `claims` del reporte (registros, asignados, exteriores, SCALL, fechas, sectores vacíos), conteos fuera de rango/soporte y "quién gana" desde las tablas; acciones enumeradas desde la tabla; alcance desde `effective_display`. |
| "cohorte" visible en SCALL | Retirado de toda la UI (la prueba lo verifica). "Registros de donación"; QUETZAL/TEOTONGO como sectores. |
| Gris = sin dato o cero | Tres estados con leyenda propia: 0 (observado), null/no aplica (gris con borde punteado), sin cobertura (sin color). |
| Rango marginal vs soporte I24 | Mapas de asociación: "rango marginal (criterio I11)". Validación: soporte conjunto I24 (`support_units`, `support_set=all_train` configurable), con "fuera sólo al revisar variables juntas". |
| Error/coeficiente como déficit o efecto | Signo observado − estimado; textos "no significa que sobren o falten paradas"; inferencia local mostrada como `blocked_calibration`. |
| Simplificación de trazos en grados | Ahora 3 m en EPSG:32614 y de vuelta a 4326, sólo para dibujar (configurable). |
| Cruce de CSV: primera coincidencia, sin frontera | `cruce.py` usa `intersects`, lista todas las coincidencias, marca "ambiguo: frontera entre N" y etiqueta todo como cálculo exploratorio sin sello del pipeline. |
| Pruebas no incluidas | `tests/probar_visor.py` (repetible), registro, manifiesto y exportaciones incluidos. |

## Contenido
- Código: `*.py`, `config_visor.json`, `requirements.txt`, `LEEME.md`.
- `tests/probar_visor.py` → `tests/registro_pruebas.txt` (9 bloques OK, 0 fallas; 85 ejecuciones AppTest).
- `tests/generar_manifiesto.py` → `tests/MANIFIESTO_CONSUMO.json` (17 activos con ruta/SHA y join, reportes,
  entregas separadas con SHA, huellas del código).
- `tests/exportar_vistas.py` → `tests/exportaciones/*.html` y `tests/capturas/*.png`: transporte, paradas con
  exteriores y soporte, tarea filtrada antes de unir, SCALL 0 vs registros, validación filtrada con soporte I24,
  relación con rango marginal.

Arranque: `pip install -r requirements.txt` y `streamlit run carto_visor.py` desde la carpeta Cartovisor.

## Límites honestos
- Pruebas corridas en Linux (Python 3.10, streamlit 1.65, geopandas 1.1.4), no en la Mac del visor
  (Python 3.14, versiones fijadas en requirements). Falta repetir `python tests/probar_visor.py` allí.
- AppTest comprueba ejecución sin errores y textos; no es una prueba visual ni de rendimiento. Las capturas son
  exportaciones Folium de las mismas funciones, renderizadas sin mapa base.
- En los mapas actuales no aparece ningún null dibujado (el caso null se probó en la tabla SCALL de acciones,
  68 `not_applicable`); la leyenda y el color existen para cuando ocurra.
- `ui_verified` lo decide el pipeline; esta entrega no lo cambia.
