"""
Relieve y pendiente en cuadros de 300 m (covariables de superficie derivadas del DSM I42) — entrega I43 r01.

Solo VISUALIZACIÓN (front). Antes de mostrar se verifica el MANIFIESTO (SHA-256 y tamaño de cada archivo),
que cada capa del catálogo coincida con el manifiesto y que los indicadores de uso sigan en falso.

Reglas del contrato I43 que se respetan:
  - Nueve mapas: altura media, relieve local (máx−mín) y pendiente media, para dos procesamientos (nearest y
    bilinear) más sus tres diferencias bilinear−nearest. No hay procesamiento recomendado ni por defecto: el mapa
    aparece solo después de elegir procesamiento y variable. Sin selector de año (fuente estática).
  - Las diferencias son sensibilidad al procesamiento sobre el mismo DSM; no son cambios en el tiempo, impactos ni
    incertidumbre estadística. Escalas simétricas y fijas.
  - Los quince diagnósticos solo se consultan al hacer clic (con unidades y etiquetas del catálogo). Las fracciones
    de kernel no son porcentajes de área ni probabilidades de error.
  - Clic: celda original de 300 m del mismo procesamiento, con las 10 métricas y el soporte común completo.
    Representación web con vecino más cercano. Cero válido; NoData transparente / «sin dato».
  - Leyendas comunes entre procesamientos; los cortes de color no son umbrales de peligro ni «mejor escenario».
  - Advertencia visible: superficie con edificios y vegetación, no terreno desnudo ni riesgo de inundación.
    Pendiente = promedio de pendientes Horn a 30 m, no la pendiente de una altura promediada.
  - Atribución Copernicus WorldDEM-30. Uso interno: ui_verified=false, scientific_eligible=false, sin publicación.
"""
import hashlib
import json
from pathlib import Path

import folium
import streamlit as st

try:
    import raster_web as rw
    FALTA = None
except ImportError as e:
    rw, FALTA = None, str(e)

AQUI = Path(__file__).parent
CONFIG = json.loads((AQUI / "config_visor.json").read_text(encoding="utf-8"))
RAIZ = AQUI / CONFIG["entrega_i43"]["carpeta"]

PROCESOS = {"nearest": "Forma A: vecino más cercano (nearest)", "bilinear": "Forma B: bilineal (bilinear)",
            "delta": "Diferencia entre las dos formas (B − A)"}
VARIABLES = {"elevation_mean": "Altura promedio", "local_relief": "Cuánto sube y baja dentro del cuadro",
             "slope_mean": "Qué tan inclinado está (pendiente)"}
METRICAS = ["elevation_mean", "local_relief", "slope_mean", "elevation_min", "elevation_max", "slope_max",
            "elevation_n", "slope_n", "edited_kernel_fraction", "HEM_missing_kernel_fraction"]
UNIDADES = {"m EGM2008": "m sobre EGM2008", "m": "m", "degree": "grados", "count_of_grid_centers": "de 100 centros",
            "fraction_of_grid_centers": "fracción de 100 centros (no % de área)", "binary": ""}
ATRIBUCION = ("Derivado de Copernicus WorldDEM-30 © DLR e.V. 2010-2014 y © Airbus Defence and Space GmbH 2014-2018, "
              "provisto bajo COPERNICUS por la Unión Europea y la ESA; todos los derechos reservados.")


def disponible():
    return FALTA is None and (RAIZ / "MANIFIESTO.json").exists()


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def identidad():
    return _sha(RAIZ / "MANIFIESTO.json")


@st.cache_resource(show_spinner="Verificando la entrega I43 (huellas y reglas)…")
def _verificado(ident):
    m = json.loads((RAIZ / "MANIFIESTO.json").read_text(encoding="utf-8"))["files"]
    for f in m:
        p = RAIZ / f["path"]
        if ".." in Path(f["path"]).parts or not p.is_file() or p.stat().st_size != f["bytes"] or _sha(p) != f["sha256"]:
            raise ValueError("Archivo alterado o ausente en la entrega I43: " + f["path"])
    hashes = {f["path"]: f["sha256"] for f in m}
    cat = json.loads((RAIZ / "CATALOGO_FRONTEND.json").read_text(encoding="utf-8"))
    con = json.loads((RAIZ / "CONTRATO_FRONTEND.json").read_text(encoding="utf-8"))
    for fuente in [con] + cat["layers"]:
        for b in ("scientific_eligible", "ui_verified", "public_release_authorized"):
            if fuente.get(b, False) is not False:
                raise ValueError(f"I43: {b} debería ser false")
    if con["scenario_recommended"] is not None or cat["scenario_default"] is not None or not con["scenario_selection_required"]:
        raise ValueError("I43: el contrato ya no exige elegir procesamiento; revisar")
    capas = {}
    for c in cat["layers"]:
        if hashes.get(c["file"]) != c["sha256"]:
            raise ValueError("El catálogo I43 no coincide con el manifiesto: " + c["file"])
        esc = "delta" if c["scenario"] == "bilinear_minus_nearest" else c["scenario"] or "comun"
        capas[(esc, c["variable"])] = c
    if sum(c["role"] == "map_and_query" for c in cat["layers"]) != con["counts"]["maps"]:
        raise ValueError("I43: número de mapas distinto al contrato")
    return {"release": cat["release"], "capas": capas, "contrato": con,
            "leyendas": json.loads((RAIZ / "LEYENDAS.json").read_text(encoding="utf-8"))["legends"]}


def _d():
    return _verificado(identidad())


def version():
    return _d()["release"]


def aviso_version():
    if disponible() and identidad() != CONFIG["entrega_i43"]["manifiesto_sha256"]:
        st.warning("La entrega I43 en data/ no coincide con config_visor.json. Revisa su versión y contrato.")


def panel():
    vacio = {"capa": None, "proc": None, "var": None, "contorno": False, "encuadre": False}
    if not disponible():
        st.info("Falta la librería rasterio." if FALTA else "No se encontró la entrega I43 (ver config_visor.json).")
        return vacio
    st.caption("La altura resumida en cuadros de 300 m: qué tan alto está en promedio, cuánto sube y baja dentro del "
               "cuadro y qué tan inclinado está. Sirve para ver cerros y laderas. Una sola foto, sin años.")
    if not st.checkbox("Ver cerros y pendientes", False, key="top_ver"):
        return vacio
    proc = st.radio("Forma de cálculo (elige una)", list(PROCESOS), index=None, format_func=PROCESOS.get,
                    key="top_proc",
                    help="Hay dos maneras técnicas de preparar los datos antes de resumirlos. Ninguna es la "
                         "recomendada. La diferencia muestra cuánto cambia el resultado según la manera; no es un "
                         "cambio en el tiempo.")
    var = st.selectbox("Qué ver", list(VARIABLES), format_func=VARIABLES.get, key="top_var")
    contorno = st.checkbox("Contorno de la CDMX (referencia)", True, key="top_contorno")
    encuadre = st.checkbox("Acercar a toda el área de estudio", False, key="top_encuadre")
    if proc is None:
        st.caption("Elige una forma de cálculo para ver el mapa.")
    return {"capa": (proc, var) if proc else None, "proc": proc, "var": var, "contorno": contorno,
            "encuadre": encuadre}


def nombre_mapa(sel):
    if not sel.get("capa"):
        return None
    return f"Cerros y pendientes · {PROCESOS[sel['proc']]} · {VARIABLES[sel['var']]}"


def _leyenda(clave):
    proc, var = clave
    return _d()["leyendas"][("delta_" + var) if proc == "delta" else var]


@st.cache_data(show_spinner="Preparando el mapa de topografía…")
def _imagen(ident, clave):
    c = _verificado(ident)["capas"][clave]
    ley = _leyenda(clave)
    valores, limites, info = rw.a_web(RAIZ / c["file"], 1, sobremuestreo=3)
    return rw.colorear(valores, rw.hex_rgb(ley["colors"]), [ley["min"], ley["max"]], opacidad=0.8), limites, info


def dibujar(m, sel):
    if not sel.get("capa"):
        return
    rgba, limites, _ = _imagen(identidad(), sel["capa"])
    folium.raster_layers.ImageOverlay(rgba, bounds=limites, mercator_project=False, name=nombre_mapa(sel),
                                      interactive=False, zindex=1).add_to(m)
    ley = _leyenda(sel["capa"])
    unidad = {"elevation_mean": "m", "local_relief": "m", "slope_mean": "grados"}[sel["var"]]
    pref = "bilinear − nearest · " if sel["proc"] == "delta" else f"{sel['proc']} · "
    rw.escala(rw.hex_rgb(ley["colors"]), [ley["min"], ley["max"]],
              f"{pref}{VARIABLES[sel['var']].split(' (')[0].lower()} ({unidad})").add_to(m)
    if sel.get("contorno"):
        folium.GeoJson(json.loads((AQUI / CONFIG["entrega_i42"]["carpeta"] / "contexto" /
                                   "CDMX_solo_geometria.geojson").read_text()),
                       name="CDMX (referencia)",
                       style_function=lambda f: {"color": "#111", "weight": 1.5, "dashArray": "5 4", "fillOpacity": 0},
                       tooltip="Límite CDMX (solo referencia; el mapa es un rectángulo)").add_to(m)


def encuadre(sel):
    if sel.get("capa") and sel.get("encuadre"):
        from rasterio.warp import transform_bounds
        c = _d()["capas"][sel["capa"]]
        t = c["transform"]
        o, s, e, n = transform_bounds(c["crs"], "EPSG:4326", t[2], t[5] + t[4] * c["height"],
                                      t[2] + t[0] * c["width"], t[5])
        return [[s, o], [n, e]]
    return None


def _fmt(c, v):
    if v is None:
        return "sin dato"
    if c["unit"] == "binary":
        return "sí" if v == 1 else "no"
    if c["unit"] == "count_of_grid_centers":
        return f"{v:.0f}"
    if c["unit"] == "fraction_of_grid_centers":
        return f"{v:.2f}"
    return f"{v:.1f}" if c["unit"] == "m EGM2008" else f"{v:.2f}"


def consulta(lat, lon, sel):
    """Celda original de 300 m: con un procesamiento, sus 10 métricas; con diferencia, las 3 diferencias. Siempre
    el soporte completo común."""
    if not sel.get("capa"):
        return None
    capas = _d()["capas"]
    if sel["proc"] == "delta":
        claves = [("delta", v) for v in VARIABLES]
    else:
        claves = [(sel["proc"], v) for v in METRICAS]
    claves.append(("comun", "common_full_support"))
    filas, celda = [], None
    for clave in claves:
        c = capas[clave]
        v, celda = rw.valor_en(RAIZ / c["file"], lat, lon)
        if celda is None:
            return {"fuera": True}
        diag = "" if c["role"] == "map_and_query" else " (diagnóstico)"
        filas.append((c["label"] + diag, _fmt(c, v), UNIDADES.get(c["unit"], c["unit"])))
    return {"fuera": False, "cuadro": f"r{celda[0]}_c{celda[1]}", "filas": filas}


def notas(sel):
    if not sel.get("capa"):
        return
    st.warning("**Ojo: incluye edificios y árboles, no es el terreno desnudo ni riesgo de inundación.** Ningún "
               "procesamiento es el recomendado; la diferencia entre las dos formas no es un cambio en el tiempo ni un "
               "error de medición.")
    st.caption("**Cómo leerlo:** cada cuadro de 300 m resume 100 puntitos de 30 m. «Cuánto sube y baja» es la altura "
               "más alta menos la más baja dentro del cuadro. La inclinación es el promedio de las inclinaciones de "
               "esos puntitos (método Horn). Los colores no marcan peligro. Haz clic en un cuadro para ver todos sus "
               "datos.")
    st.caption(f"Fuente: {ATRIBUCION} Entrega {version()} · uso interno, no publicable.")
