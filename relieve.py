"""
Altura de la superficie (DSM Copernicus WorldDEM-30, edición 2024_1) — entrega I42 r01.

Solo VISUALIZACIÓN (front). Antes de mostrar se verifica el MANIFIESTO (SHA-256 y tamaño de cada archivo),
que cada capa del catálogo coincida con el manifiesto y que los indicadores de uso sigan en falso.

Reglas del contrato I42 que se respetan:
  - Un solo mapa: «Altura de la superficie (DSM; m EGM2008)», escala fija 2200–4000 m con los colores y
    posiciones de LEYENDAS.json. Sin selector de año ni escenario; sin diferencias temporales.
  - Los seis diagnósticos (EDM, FLM, HEM, WBM, TILE_SUPPORT, HEM_AVAILABLE) solo se consultan al hacer clic,
    nunca como mapa. Las categorías se traducen con el diccionario del catálogo (no son grados de severidad).
  - Clic: celda original EPSG:4326 a resolución completa (no overview, no imagen suavizada). NoData → «sin dato».
    HEM_AVAILABLE=0 → «HEM no disponible en este píxel; no equivale a error cero».
  - Advertencias visibles: DSM incluye vegetación y construcciones (no es terreno desnudo); WBM no es riesgo de
    inundación ni inventario actual de agua; HEM es un indicador parcial, no un intervalo de confianza total.
  - Para dibujar se reproyecta con vecino más cercano a una imagen más ligera (solo presentación); la consulta
    usa siempre el TIFF original. Contorno CDMX solo como referencia (no se recorta el archivo).
  - Atribución Copernicus WorldDEM-30 visible. Uso interno: ui_verified=false, sin publicación.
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
RAIZ = AQUI / CONFIG["entrega_i42"]["carpeta"]
DIAGNOSTICOS = ["EDM", "FLM", "HEM", "WBM", "TILE_SUPPORT", "HEM_AVAILABLE"]
ATRIBUCION = ("Producido con Copernicus WorldDEM-30 © DLR e.V. 2010-2014 y © Airbus Defence and Space GmbH 2014-2018, "
              "provisto bajo COPERNICUS por la Unión Europea y la ESA; todos los derechos reservados. Esta adaptación no "
              "implica respaldo de Copernicus, ESA, DLR o Airbus.")
REDUCCION = 0.5  # mitad de ancho y alto de la imagen reproyectada; el clic usa la celda original de 1"


def disponible():
    return FALTA is None and (RAIZ / "MANIFIESTO.json").exists()


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def identidad():
    return _sha(RAIZ / "MANIFIESTO.json")


@st.cache_resource(show_spinner="Verificando la entrega I42 (huellas y reglas)…")
def _verificado(ident):
    m = json.loads((RAIZ / "MANIFIESTO.json").read_text(encoding="utf-8"))["files"]
    for f in m:
        p = RAIZ / f["path"]
        if ".." in Path(f["path"]).parts or not p.is_file() or p.stat().st_size != f["bytes"] or _sha(p) != f["sha256"]:
            raise ValueError("Archivo alterado o ausente en la entrega I42: " + f["path"])
    hashes = {f["path"]: f["sha256"] for f in m}
    cat = json.loads((RAIZ / "CATALOGO.json").read_text(encoding="utf-8"))
    con = json.loads((RAIZ / "CONTRATO_FRONTEND.json").read_text(encoding="utf-8"))
    ley = json.loads((RAIZ / "LEYENDAS.json").read_text(encoding="utf-8"))
    for fuente in [con] + cat["layers"]:
        for b in ("scientific_eligible", "ui_verified", "public_release_authorized"):
            if fuente.get(b, False) is not False:
                raise ValueError(f"I42: {b} debería ser false")
    capas = {c["band_name"]: c for c in cat["layers"]}
    for c in cat["layers"]:
        if hashes.get(c["file"]) != c["sha256"]:
            raise ValueError("El catálogo I42 no coincide con el manifiesto: " + c["file"])
    if [c for c in capas.values() if c["role"] == "map_and_query"] != [capas["DEM"]] or ley["diagnostics_map_allowed"]:
        raise ValueError("I42: solo DEM debe ser mapa")
    if sorted(con["diagnostics"]) != sorted(DIAGNOSTICOS):
        raise ValueError("I42: los diagnósticos del contrato no son los esperados")
    return {"release": cat["release"], "capas": capas, "contrato": con, "leyenda": ley}


def _d():
    return _verificado(identidad())


def version():
    return _d()["release"]


def aviso_version():
    if disponible() and identidad() != CONFIG["entrega_i42"]["manifiesto_sha256"]:
        st.warning("La entrega I42 en data/ no coincide con config_visor.json. Revisa su versión y contrato.")


def panel():
    vacio = {"capa": None, "contorno": False, "encuadre": False}
    if not disponible():
        st.info("Falta la librería rasterio." if FALTA else "No se encontró la entrega I42 (ver config_visor.json).")
        return vacio
    st.caption("A cuántos metros sobre el nivel del mar está cada punto, contando edificios y árboles (no solo el "
               "suelo). Es una sola foto del terreno, sin años. (Nombre técnico: DSM.)")
    if not st.checkbox("Ver la altura", False, key="dsm_ver"):
        return vacio
    contorno = st.checkbox("Contorno de la CDMX (referencia)", True, key="dsm_contorno")
    encuadre = st.checkbox("Acercar a toda el área de estudio", False, key="dsm_encuadre")
    return {"capa": "DEM", "contorno": contorno, "encuadre": encuadre}


def nombre_mapa(sel):
    return _d()["capas"]["DEM"]["label"] if sel.get("capa") else None


@st.cache_data(show_spinner="Preparando el mapa de altura…")
def _imagen(ident):
    d = _verificado(ident)
    ley = d["leyenda"]["DEM"]
    valores, limites, info = rw.a_web(RAIZ / d["capas"]["DEM"]["file"], 1, sobremuestreo=REDUCCION)
    rgba = rw.colorear(valores, rw.hex_rgb(ley["colors"]), ley["domain"], opacidad=0.75,
                       posiciones=ley["color_positions"])
    return rgba, limites, info


def dibujar(m, sel):
    if not sel.get("capa"):
        return
    ley = _d()["leyenda"]["DEM"]
    rgba, limites, _ = _imagen(identidad())
    folium.raster_layers.ImageOverlay(rgba, bounds=limites, mercator_project=False, name=nombre_mapa(sel),
                                      interactive=False, zindex=1).add_to(m)
    rw.escala(rw.hex_rgb(ley["colors"]), ley["domain"], "Altura de la superficie (m EGM2008)",
              posiciones=ley["color_positions"], marcas=ley["ticks"]).add_to(m)
    if sel.get("contorno"):
        folium.GeoJson(json.loads((RAIZ / "contexto" / "CDMX_solo_geometria.geojson").read_text()),
                       name="CDMX (referencia)",
                       style_function=lambda f: {"color": "#111", "weight": 1.5, "dashArray": "5 4", "fillOpacity": 0},
                       tooltip="Límite CDMX (solo referencia; el mapa es un rectángulo)").add_to(m)


def encuadre(sel):
    if sel.get("capa") and sel.get("encuadre"):
        c = _d()["capas"]["DEM"]
        t = c["transform"]
        return [[t[5] + t[4] * c["height"], t[2]], [t[5], t[2] + t[0] * c["width"]]]
    return None


def _texto(c, v, hem_disponible):
    if c["band_name"] == "HEM" and hem_disponible == 0:
        return d_contrato()["HEM_missing_text"], ""
    if v is None:
        return "sin dato", ""
    if c["classes"]:
        clave = str(int(v))
        return f"{c['classes'].get(clave, 'código ' + clave)} (código {clave})", ""
    if c["band_name"] == "HEM":
        return f"{v:.2f}", "m (indicador parcial)"
    return f"{v:.1f}", "m sobre EGM2008"


def d_contrato():
    return _d()["contrato"]


def consulta(lat, lon, sel):
    """Celda original (resolución completa) del clic: altura y los seis diagnósticos."""
    if not sel.get("capa"):
        return None
    capas = _d()["capas"]
    hem_disp, celda = rw.valor_en(RAIZ / capas["HEM_AVAILABLE"]["file"], lat, lon)
    if celda is None:
        return {"fuera": True}
    filas = []
    for banda in ["DEM"] + DIAGNOSTICOS:
        c = capas[banda]
        v, _ = rw.valor_en(RAIZ / c["file"], lat, lon)
        valor, unidad = _texto(c, v, hem_disp)
        filas.append((c["label"] + ("" if banda == "DEM" else " (diagnóstico)"), valor, unidad))
    return {"fuera": False, "cuadro": f"fila {celda[0]}, columna {celda[1]}", "filas": filas}


def notas(sel):
    if not sel.get("capa"):
        return
    st.warning("**Ojo: incluye árboles y edificios, no es el terreno desnudo.** Las zonas marcadas como agua (WBM) no "
               "son riesgo de inundación ni el agua que hay hoy. El dato de error (HEM) es solo una pista parcial de "
               "qué tan precisa es la altura.")
    st.caption("**Cómo leerlo:** metros sobre el nivel del mar (referencia EGM2008), en cuadritos de unos 30 m. Los "
               "colores van de 2,200 a 4,000 m y no marcan peligro. Es una medición fija (edición 2024_1), no de un "
               "año en particular. El dibujo es más ligero y puede saltarse detalles pequeños; al hacer clic se "
               "consulta el dato original, que puede ser un poco distinto del color que ves. Al hacer clic verás la "
               "altura y seis datos técnicos de ese cuadrito. El contorno de la CDMX es solo de referencia.")
    st.caption(f"Fuente: {ATRIBUCION} Entrega {version()} · uso interno, no publicable.")
