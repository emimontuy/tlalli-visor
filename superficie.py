"""
Temperatura de la superficie y vegetación — entrega I34 rc2 (+ leyendas I34 v1.1) (Landsat 8/9, marzo a mayo de 2025).

Solo VISUALIZACIÓN (front). Antes de mostrar se verifica el manifiesto (huella SHA-256 de cada
archivo), que el catálogo apunte a esos mismos archivos y que los indicadores de uso sigan en falso.

Reglas del contrato I34 que se respetan:
  - LST = temperatura de la SUPERFICIE de día (°C): techos, calles, tierra y vegetación. No es la del
    suelo ni la del aire, ni máxima diaria, ni riesgo de salud.
  - Leyendas: override externo I34 v1.1 (sin editar el paquete sellado), solo si su contrato apunta a este
    mismo ráster I34. Cambia únicamente el rango de «imágenes con par válido» a 0–9 en esta vista individual.
  - NDVI = índice de verdor (sin unidad); no es porcentaje de vegetación. Los negativos se conservan.
  - Solo 5,875 de 59,400 cuadros de 300 m tienen un par válido (9.89 % del rectángulo regional, NO de
    la CDMX). Los demás se muestran en gris como "sin dato": no se rellenan, no son cero, no se ocultan.
    No se calcula ningún promedio para toda la ciudad.
  - Primero se ofrece la capa de cuentas (cuántas imágenes sirvieron), como pide la entrega.
  - El PNG de la entrega está en rejilla UTM (EPSG:32614): no se pega en el mapa. Se usa el GeoTIFF y
    se reproyecta con vecino más cercano (raster_web.py), sin interpolar sobre los huecos.
  - Los puntos son centros de cuadros de 300 m, no estaciones. Las claves de cuadro NO se unen con I31.
  - Periodo marzo–mayo 2025: no se mezcla con el NO₂ de enero ni con otros periodos.
  - Uso interno: public_release_authorized=false, ui_verified=false, scientific_eligible=false.
"""
import hashlib
import json
from pathlib import Path

import folium
import numpy as np
import pandas as pd
import streamlit as st

try:
    import raster_web as rw
    FALTA = None
except ImportError as e:
    rw, FALTA = None, str(e)

AQUI = Path(__file__).parent
CONFIG = json.loads((AQUI / "config_visor.json").read_text(encoding="utf-8"))
RAIZ = AQUI / CONFIG["entrega_i34"]["carpeta"]
LEYENDAS_V11 = AQUI / CONFIG["leyendas_i34_v1_1"]["carpeta"]

# En el orden que pide la entrega: cuentas primero. (id de capa, nombre sencillo, unidad para leer)
CAPAS = [
    ("paired_image_count", "Cuántas imágenes sirvieron en cada cuadro", "imágenes (no días)"),
    ("lst_day_c_mean", "Qué tan caliente está el suelo de día (°C)", "°C de superficie"),
    ("ndvi_mean", "Qué tan verde está (NDVI)", "índice sin unidad, de -1 a 1"),
    ("paired_valid_area_fraction_mean", "Qué parte de cada cuadro se pudo ver", "fracción de 0 a 1"),
    ("eligible_coverage_image_count", "Imágenes que cubrían bien el cuadro", "imágenes (no días)"),
    ("any_coverage_image_count", "Imágenes que pasaron por el cuadro", "imágenes (no días)"),
]
NOMBRE = {c: n for c, n, _ in CAPAS}
UNIDAD = {c: u for c, _, u in CAPAS}
AYUDA = {
    "paired_image_count": "Para cada cuadro de 300 m, cuántas fotos de satélite sirvieron para medir calor y verde "
                          "a la vez. 0 es un dato real: ninguna sirvió. Son fotos, no días.",
    "lst_day_c_mean": "Qué tan caliente estaba la SUPERFICIE (techos, calles, tierra, vegetación) a la hora en "
                      "que pasó el satélite, de día. No es la temperatura del aire ni la que sientes.",
    "ndvi_mean": "Número de -1 a 1: entre más alto, más plantas vivas suele haber. No es el porcentaje de área "
                 "verde. Los negativos suelen ser agua o superficies sin plantas.",
    "paired_valid_area_fraction_mean": "En promedio, qué parte del cuadro se alcanzó a ver bien en las fotos que "
                                       "sirvieron (1 = todo el cuadro).",
    "eligible_coverage_image_count": "Fotos que cubrían al menos el 80 % del cuadro, sirvieran o no.",
    "any_coverage_image_count": "Fotos que pasaron por encima del cuadro, aunque fuera una parte.",
}
LEYENDA = {"paired_image_count": "Fotos que sirvieron (de 24 posibles)",
           "lst_day_c_mean": "Calor del suelo de día, °C · gris = sin dato",
           "ndvi_mean": "Qué tan verde (NDVI) · gris = sin dato",
           "paired_valid_area_fraction_mean": "Parte vista (0 a 1) · gris = sin dato",
           "eligible_coverage_image_count": "Imágenes que cubrían bien el cuadro",
           "any_coverage_image_count": "Imágenes que pasaron por el cuadro"}
SIN_DATO_ES_DESCONOCIDO = {"lst_day_c_mean", "ndvi_mean", "paired_valid_area_fraction_mean"}


def disponible():
    return FALTA is None and (RAIZ / "MANIFIESTO.json").exists()


def identidad():
    return hashlib.sha256((RAIZ / "MANIFIESTO.json").read_bytes()).hexdigest()


def _leer(nombre):
    return json.loads((RAIZ / nombre).read_text(encoding="utf-8"))


@st.cache_resource(show_spinner="Verificando la entrega I34 (huellas y reglas)…")
def _verificado(ident):
    m = _leer("MANIFIESTO.json")
    for rel, h in m["files_sha256"].items():
        if hashlib.sha256((RAIZ / rel).read_bytes()).hexdigest() != h:
            raise ValueError("Archivo alterado en la entrega I34: " + rel)
    cat, con, qa = _leer("catalog.json"), _leer("contract.json"), _leer("qa.json")
    for capa in cat["layers"]:
        if m["files_sha256"].get(capa["path"]) != capa["sha256"]:
            raise ValueError("El catálogo I34 no coincide con el manifiesto: " + capa["id"])
    for fuente in (cat, con, qa):
        for bandera in ("public_release_authorized", "scientific_eligible", "ui_verified"):
            if fuente.get(bandera, False) is not False:
                raise ValueError(f"I34: {bandera} debería ser false")
    if sum(qa["states"].values()) != qa["cells"]:
        raise ValueError("I34: los estados de celda no suman el total")
    leyendas = {l["band"]: l for l in _leer("legends.json")}
    leyendas_version = "I34 rc2 (del paquete)"
    if (LEYENDAS_V11 / "MANIFIESTO.json").exists():  # override externo versionado
        mv = json.loads((LEYENDAS_V11 / "MANIFIESTO.json").read_text(encoding="utf-8"))
        for rel, h in mv["files_sha256"].items():
            if hashlib.sha256((LEYENDAS_V11 / rel).read_bytes()).hexdigest() != h:
                raise ValueError("Archivo alterado en leyendas I34 v1.1: " + rel)
        oc = json.loads((LEYENDAS_V11 / "legend_override_contract.json").read_text(encoding="utf-8"))
        padre = hashlib.sha256((RAIZ / "thermal_vegetation.tif").read_bytes()).hexdigest()
        if oc["target_release"] == m["release"] and oc["parent_raster_sha256"] == padre and not oc["original_data_modified"]:
            leyendas = {l["band"]: l for l in json.loads((LEYENDAS_V11 / "legends_I34_v1_1.json").read_text(encoding="utf-8"))}
            leyendas_version = oc["release"]
    return {"release": m["release"], "catalogo": cat, "contrato": con, "qa": qa, "leyendas_version": leyendas_version,
            "leyendas": leyendas, "rejilla": _leer("grid.json"),
            "capas": {c["id"]: c for c in cat["layers"]}}


def _d():
    return _verificado(identidad())


def version():
    return _d()["release"]


def aviso_version():
    if disponible() and identidad() != CONFIG["entrega_i34"]["manifiesto_sha256"]:
        st.warning("La entrega I34 en data/ no coincide con config_visor.json. Revisa su versión y contrato.")


def panel():
    vacio = {"capa": None, "puntos": False, "contorno": False, "encuadre": False}
    if not disponible():
        st.info("Falta la librería rasterio: en la terminal, con el .venv activado, corre "
                "`pip install rasterio==1.5.1` y reinicia el visor." if FALTA else
                "No se encontró la entrega I34 (ver config_visor.json).")
        return vacio
    q = _d()["qa"]
    st.caption(f"Qué tan caliente y qué tan verde está el suelo según fotos de satélite, de marzo a mayo de 2025. "
               f"Ojo: solo {q['states']['observed']:,} de {q['cells']:,} cuadros tienen dato.")
    capa = st.selectbox("Qué mapa ver", ["Ninguno"] + [c for c, _, _ in CAPAS],
                        format_func=lambda c: "Ninguno" if c == "Ninguno" else NOMBRE[c], key="sup_capa",
                        help="Te conviene empezar por «Cuántas imágenes sirvieron» para ver dónde hay dato.")
    if capa != "Ninguno":
        st.caption(AYUDA[capa])
    puntos = st.checkbox("Puntos para consultar cada cuadro con dato", False, key="sup_puntos",
                         help="Un punto en el centro de cada cuadro de 300 m que sí tiene dato. Toman el color del "
                              "mapa que elijas arriba. Pasa el cursor para ver sus valores. No son estaciones.")
    contorno = st.checkbox("Contorno del área de estudio", capa != "Ninguno", key="sup_contorno",
                           help="Rectángulo regional que se analizó. No es el límite de la CDMX.")
    encuadre = False
    if capa != "Ninguno" or puntos:
        encuadre = st.checkbox("Acercar a toda el área de estudio", False, key="sup_encuadre")
    return {"capa": None if capa == "Ninguno" else capa, "puntos": puntos, "contorno": contorno,
            "encuadre": encuadre}


@st.cache_data(show_spinner="Preparando el mapa de superficie…")
def _imagen(ident, capa):
    d = _verificado(ident)
    ruta = RAIZ / d["capas"][capa]["path"]
    valores, limites, info = rw.a_web(ruta, 1, sobremuestreo=3)
    # Máscara "dentro de la rejilla": cualquier banda de conteo tiene valor en las 59,400 celdas
    dentro, _, _ = rw.a_web(RAIZ / d["capas"]["any_coverage_image_count"]["path"], 1, sobremuestreo=3)
    ley = d["leyendas"][capa]
    gris = np.isfinite(dentro) if capa in SIN_DATO_ES_DESCONOCIDO else None
    rgba = rw.colorear(valores, ley["palette_rgb"], ley["range"], opacidad=0.8, gris_sin_dato=gris)
    return rgba, limites, info


@st.cache_data(show_spinner=False)
def _puntos(ident):
    g = json.loads((RAIZ / _verificado(ident)["catalogo"]["points"]["path"]).read_text(encoding="utf-8"))
    for f in g["features"]:  # solo para mostrar: se redondea el texto, los números del TIFF no cambian
        p = f["properties"]
        f["properties"] = {
            "_v": {c: p.get(c) for c, _, _ in CAPAS},  # valores tal cual, solo para el color del punto
            "Cuadro": p["cell_id"],
            "Temperatura de la superficie (°C)": f"{p['lst_day_c_mean']:.1f}",
            "Verdor (NDVI)": f"{p['ndvi_mean']:.3f}",
            "Imágenes que sirvieron": p["paired_image_count"],
            "Parte del cuadro vista": f"{p['paired_valid_area_fraction_mean']:.2f}",
        }
    return g


def _contorno(ident):
    return _leer(_verificado(ident)["contrato"]["assets"]["footprint"]["path"].split("/")[-1])


def dibujar(m, sel):
    if not (sel["capa"] or sel["puntos"] or sel["contorno"]):
        return
    ident = identidad()
    d = _d()
    if sel["capa"]:
        rgba, limites, _ = _imagen(ident, sel["capa"])
        folium.raster_layers.ImageOverlay(rgba, bounds=limites, mercator_project=False, name=NOMBRE[sel["capa"]],
                                          interactive=False, zindex=1).add_to(m)
        ley = d["leyendas"][sel["capa"]]
        rw.escala(ley["palette_rgb"], ley["range"], LEYENDA[sel["capa"]]).add_to(m)
    if sel["contorno"]:
        folium.GeoJson(_contorno(ident), name="Área de estudio I34",
                       style_function=lambda f: {"color": "#111", "weight": 1.5, "dashArray": "4 4", "fillOpacity": 0},
                       tooltip="Área de estudio (rectángulo regional, no es el límite de la CDMX)").add_to(m)
    if sel["puntos"]:
        campos = ["Cuadro", "Temperatura de la superficie (°C)", "Verdor (NDVI)", "Imágenes que sirvieron",
                  "Parte del cuadro vista"]
        capa = sel["capa"]
        if capa:  # mismo color que el mapa elegido (paleta y rango de la entrega)
            ley = d["leyendas"][capa]
            color = rw.escala(ley["palette_rgb"], ley["range"], "")
            lo, hi = ley["range"]
        estilo = (lambda f: {"fillColor": color(min(max(f["properties"]["_v"][capa], lo), hi))
                             if f["properties"]["_v"].get(capa) is not None else "#9ca3af",
                             "color": "#111", "weight": 0.4, "fillOpacity": 0.95}) if capa else \
                 (lambda f: {"fillColor": "#334155", "color": "#334155", "weight": 0, "fillOpacity": 0.8})
        folium.GeoJson(_puntos(ident), name="Cuadros con dato (centros)",
                       marker=folium.CircleMarker(radius=2, fill=True), style_function=estilo,
                       tooltip=folium.GeoJsonTooltip(campos)).add_to(m)


def encuadre(sel):
    if sel.get("encuadre") and (sel.get("capa") or sel.get("puntos")):
        b = _d()["rejilla"]["bounds"]
        from rasterio.warp import transform_bounds
        o, s, e, n = transform_bounds(_d()["rejilla"]["crs"], "EPSG:4326", *b)
        return [[s, o], [n, e]]
    return None


def consulta(lat, lon, sel):
    """Valores del cuadro original que contiene el clic, si hay una capa de superficie prendida."""
    if not (sel.get("capa") or sel.get("puntos")):
        return None
    d = _d()
    filas = []
    for capa, nombre, unidad in CAPAS:
        v, celda = rw.valor_en(RAIZ / d["capas"][capa]["path"], lat, lon)
        if celda is None:
            return {"fuera": True}
        filas.append((nombre, "sin dato (no es cero)" if v is None else
                      (f"{v:.0f}" if "imágenes" in unidad else f"{v:.3f}" if capa == "ndvi_mean" else f"{v:.2f}"),
                      unidad))
    return {"fuera": False, "cuadro": f"r{celda[0]:03d}_c{celda[1]:03d}", "filas": filas}


@st.cache_data(show_spinner=False)
def _conteos(ident):
    c = pd.read_csv(RAIZ / "cells.csv", usecols=["value_state", "paired_image_count"])
    obs = c[c["value_state"] == "observed"]
    return int((obs["paired_image_count"] == 1).sum())


def notas(sel):
    if not (sel["capa"] or sel["puntos"]):
        return
    d = _d()
    q = d["qa"]
    obs, total = q["states"]["observed"], q["cells"]
    una = _conteos(identidad())
    st.warning(f"**Cobertura limitada: hay muy pocos datos.** Solo {obs:,} de {total:,} cuadros de 300 m "
               f"({obs / total * 100:.2f} % del rectángulo de estudio, no de la CDMX) tienen dato, y {una:,} de ellos "
               "salen de una sola foto. Los demás están en gris («sin dato»): no son cero y no se inventaron. No "
               "sirve para describir toda la ciudad ni para hablar de riesgo.")
    st.caption("**Cómo leerlo:** cada cuadro mide 300 m por lado. Los datos salen de "
               f"{q['source_image_count']} fotos de los satélites Landsat 8 y 9 del 1 de marzo al 31 de mayo de 2025. "
               "Es qué tan caliente estaba el suelo (techos, calles, tierra) a la hora en que pasó el satélite, no la "
               "temperatura del aire que sentimos.")
    with st.expander("Límites de estos datos (texto técnico de la fuente)"):
        for x in d["contrato"]["limits"]:
            st.markdown(f"- {x}")
    st.caption(f"Fuente: satélites Landsat 8 y 9 procesados por el equipo · entrega {version()} · leyendas "
               f"{d['leyendas_version']} · uso interno, no publicable.")
