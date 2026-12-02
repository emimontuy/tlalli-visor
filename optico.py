"""
Vegetación con Sentinel-2, marzo–mayo de 2022 y 2023 — entrega I37 r06 (exploratoria).

Solo VISUALIZACIÓN (front). Antes de mostrar se verifica el MANIFIESTO (SHA-256 y tamaño de cada archivo),
que cada capa del catálogo coincida con el manifiesto y que los indicadores de uso sigan en falso.

Reglas del contrato I37 que se respetan:
  - 18 capas «map_and_query» se ofrecen como mapa (NDVI, fracción válida y días con algún soporte; dos años
    y tres escenarios cs_cdf 0.50/0.60/0.65). Las 20 «query_diagnostic» solo se consultan al hacer clic.
  - No hay escenario recomendado (default_selection=null): el usuario debe elegir uno. Ninguno se presenta
    como preferido.
  - Escalas fijas comunes del catálogo (NDVI -1 a 1, fracciones 0 a 1, días 0 a 19), sin autoescala.
  - NoData -9999 transparente y rotulado «sin dato»; cero es un valor válido.
  - Rótulo «NDVI medio de píxeles-día válidos», no porcentaje de arbolado. Periodo y soporte propio visibles.
  - No se ofrecen restas entre años ni entre escenarios (no se entregan deltas).
  - GeoTIFF EPSG:32614 como autoridad; reproyección solo para dibujar (vecino más cercano); el clic consulta
    la celda original r{fila}_c{columna}. Contorno CDMX INEGI dic. 2025 solo como referencia visual.
  - No reemplaza a I34/I36. Uso interno: ui_verified=false, scientific_eligible=false, sin publicación.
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
RAIZ = AQUI / CONFIG["entrega_i37"]["carpeta"]

ANIOS = [2022, 2023]
ESCENARIOS = {50: "Filtro de nubes menos estricto (cs_cdf ≥ 0.50)", 60: "Filtro de nubes intermedio (cs_cdf ≥ 0.60)",
              65: "Filtro de nubes más estricto (cs_cdf ≥ 0.65)"}
VARIABLES = {"ndvi": "Qué tan verde está (NDVI promedio)",
             "valid_fraction": "Qué parte de las fotos se pudo usar (sin nubes)",
             "days_any": "En cuántos días hubo al menos una foto útil"}
CORTO = {"ndvi": "NDVI medio", "valid_fraction": "fracción válida",
         "days_any": "días con algún soporte"}
UNIDADES = {"1": "sin unidad", "days": "días", "equivalent_days": "días equivalentes"}


def disponible():
    return FALTA is None and (RAIZ / "MANIFIESTO.json").exists()


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def identidad():
    return _sha(RAIZ / "MANIFIESTO.json")


@st.cache_resource(show_spinner="Verificando la entrega I37 (huellas y reglas)…")
def _verificado(ident):
    m = json.loads((RAIZ / "MANIFIESTO.json").read_text(encoding="utf-8"))["files"]
    for f in m:
        p = RAIZ / f["path"]
        if ".." in Path(f["path"]).parts or not p.is_file() or p.stat().st_size != f["bytes"] or _sha(p) != f["sha256"]:
            raise ValueError("Archivo alterado o ausente en la entrega I37: " + f["path"])
    hashes = {f["path"]: f["sha256"] for f in m}
    cat = json.loads((RAIZ / "CATALOGO_CAPAS.json").read_text(encoding="utf-8"))
    estado = json.loads((RAIZ / "ESTADO_ACTUAL.json").read_text(encoding="utf-8"))
    for fuente in [cat, estado] + cat["layers"]:
        for b in ("scientific_eligible", "ui_verified", "public_release_authorized"):
            if fuente.get(b, False) is not False:
                raise ValueError(f"I37: {b} debería ser false")
    if cat["default_selection"] is not None or not cat["no_preferred_threshold"]:
        raise ValueError("I37: el catálogo ya no dice que no hay escenario preferido; revisar contrato")
    for capa in cat["layers"]:
        if hashes.get(capa["path"]) != capa["sha256"]:
            raise ValueError("El catálogo I37 no coincide con el manifiesto: " + capa["id"])
    return {"revision": estado["revision"], "export_id": cat["export_id"],
            "capas": {c["id"]: c for c in cat["layers"]},
            "cobertura": json.loads((RAIZ / "qa" / "COBERTURA_CDMX.json").read_text(encoding="utf-8"))}


def _d():
    return _verificado(identidad())


def version():
    return f"I37 {_d()['revision']}"


def aviso_version():
    if disponible() and identidad() != CONFIG["entrega_i37"]["manifiesto_sha256"]:
        st.warning("La entrega I37 en data/ no coincide con config_visor.json. Revisa su versión y contrato.")


def capa_id(anio, esc, var):
    return f"I37_r06_{anio}_{var}_{esc}"


def panel():
    vacio = {"capa": None, "anio": None, "esc": None, "var": None, "contorno": False, "encuadre": False}
    if not disponible():
        st.info("Falta la librería rasterio." if FALTA else "No se encontró la entrega I37 (ver config_visor.json).")
        return vacio
    st.caption("Qué tan verde se ve cada zona desde el satélite Sentinel-2, de marzo a mayo de 2022 y de 2023, en "
               "cuadros de 300 m. Es exploratorio.")
    if not st.checkbox("Ver áreas verdes por satélite", False, key="opt_ver"):
        return vacio
    anio = st.radio("Año", ANIOS, horizontal=True, key="opt_anio",
                    help="Mismo periodo en ambos años: 1 de marzo al 31 de mayo.")
    esc = st.radio("Filtro de nubes (elige uno)", list(ESCENARIOS), index=None, format_func=ESCENARIOS.get,
                   key="opt_esc",
                   help="Las nubes tapan el suelo, así que se descartan los pedacitos de foto que parecen nublados. "
                        "Un filtro más estricto descarta más, pero eso no lo hace mejor. Ninguno es el recomendado: "
                        "elige uno para ver el mapa. (Nombre técnico: Cloud Score+.)")
    var = st.selectbox("Qué ver", list(VARIABLES), format_func=VARIABLES.get, key="opt_var")
    contorno = st.checkbox("Contorno de la CDMX (INEGI, dic. 2025)", True, key="opt_contorno",
                           help="Solo referencia visual. El valor de cada cuadro representa el cuadro completo.")
    encuadre = st.checkbox("Acercar a toda el área de estudio", False, key="opt_encuadre")
    if esc is None:
        st.caption("Elige un filtro de nubes para ver el mapa.")
    return {"capa": capa_id(anio, esc, var) if esc else None, "anio": anio, "esc": esc, "var": var,
            "contorno": contorno, "encuadre": encuadre}


def nombre_mapa(sel):
    if not sel.get("capa"):
        return None
    return f"Áreas verdes {sel['anio']} · {ESCENARIOS[sel['esc']]} · {VARIABLES[sel['var']]}"


@st.cache_data(show_spinner="Preparando el mapa Sentinel-2…")
def _imagen(ident, capa):
    c = _verificado(ident)["capas"][capa]
    valores, limites, info = rw.a_web(RAIZ / c["path"], 1, sobremuestreo=3)
    ley = c["legend"]
    rgba = rw.colorear(valores, rw.hex_rgb(ley["palette"]), [ley["min"], ley["max"]], opacidad=0.8)
    return rgba, limites, info


def dibujar(m, sel):
    if not sel.get("capa"):
        return
    c = _d()["capas"][sel["capa"]]
    rgba, limites, _ = _imagen(identidad(), sel["capa"])
    folium.raster_layers.ImageOverlay(rgba, bounds=limites, mercator_project=False, name=nombre_mapa(sel),
                                      interactive=False, zindex=1).add_to(m)
    ley = c["legend"]
    rw.escala(rw.hex_rgb(ley["palette"]), [ley["min"], ley["max"]],
              f"{sel['anio']} · {CORTO[sel['var']]} · sin color = sin dato").add_to(m)
    if sel.get("contorno"):
        folium.GeoJson(json.loads((RAIZ / "referencia" / "cdmx_INEGI_diciembre_2025.geojson").read_text()),
                       name="CDMX (INEGI dic. 2025)",
                       style_function=lambda f: {"color": "#111", "weight": 1.5, "dashArray": "5 4", "fillOpacity": 0},
                       tooltip="Límite CDMX, INEGI diciembre 2025 (referencia; no verificado para 2022/2023)").add_to(m)


def encuadre(sel):
    if sel.get("capa") and sel.get("encuadre"):
        from rasterio.warp import transform_bounds
        c = _d()["capas"][sel["capa"]]
        t = c["transform"]
        o, s, e, n = transform_bounds(c["crs"], "EPSG:4326", t[2], t[5] + t[4] * c["height"],
                                      t[2] + t[0] * c["width"], t[5])
        return [[s, o], [n, e]]
    return None


def consulta(lat, lon, sel):
    """Celda original del clic: las capas del escenario elegido y los diagnósticos del año (incluye los 20)."""
    if not sel.get("capa"):
        return None
    d = _d()
    filas, celda = [], None
    pref = f"I37_r06_{sel['anio']}_"
    for cid, c in d["capas"].items():
        if not cid.startswith(pref):
            continue
        esc = c["scenario_cs_cdf"]
        if esc is not None and round(esc * 100) != sel["esc"]:
            continue
        v, celda = rw.valor_en(RAIZ / c["path"], lat, lon)
        if celda is None:
            return {"fuera": True}
        tipo = "" if c["role"] == "map_and_query" else " (diagnóstico)"
        fmt = "{:.0f}" if c["unit"] == "days" else "{:.1f}" if c["unit"] == "equivalent_days" else "{:.3f}"
        filas.append((c["role"] != "map_and_query", c["title"] + tipo,
                      "sin dato (no es cero)" if v is None else fmt.format(v), UNIDADES.get(c["unit"], c["unit"])))
    filas.sort(key=lambda f: f[0])  # primero lo que se ve en el mapa, luego los diagnósticos
    return {"fuera": False, "cuadro": f"r{celda[0]}_c{celda[1]}", "filas": [f[1:] for f in filas]}


def notas(sel):
    if not sel.get("capa"):
        return
    st.warning("**Exploratorio, sin escenario recomendado.** Cada filtro y cada año usan sus propias fotos y fechas: "
               "si comparas dos mapas, la diferencia no mide un cambio real, una tendencia ni el efecto de algo.")
    st.caption(f"**Cómo leerlo:** fotos del 1 de marzo al 31 de mayo de {sel['anio']}, con el "
               f"{ESCENARIOS[sel['esc']].lower()}. El NDVI va de -1 a 1: entre más alto, más plantas vivas suele "
               "haber, pero no es el porcentaje de árboles. «Días» cuenta fechas con al menos un pedacito de foto "
               "útil; no son días despejados. Haz clic en un cuadro para ver todos sus valores.")
    st.caption("El rectángulo incluye zonas fuera de la CDMX; el contorno de la ciudad es solo referencia. Fuente: "
               f"satélite Sentinel-2 (ESA) procesado por el equipo · entrega {version()} · uso interno, no publicable.")
