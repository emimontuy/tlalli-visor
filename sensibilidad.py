"""
Sensibilidad ST_QA — entrega I36 rc2 (mismas 24 imágenes Landsat de marzo a mayo de 2025 que I34).

Solo VISUALIZACIÓN (front). Antes de mostrar se verifica: el MANIFIESTO de la carpeta (SHA-256 de cada
archivo), que el catálogo apunte a esos archivos, que el ZIP original coincida con CIERRE_ENTREGA.json
(estado accepted_private_descriptive) y que los indicadores de uso sigan en falso.

Reglas del contrato I36 que se respetan:
  - 2 K es la referencia (igual a I34). 3 K y 4 K son escenarios EXPLORATORIOS de tolerancia a la
    incertidumbre térmica (filtro ST_QA): no son años, ni temperatura, ni umbrales recomendados.
    Más cobertura no significa más exactitud; no se elige un umbral.
  - Escalas fijas del catálogo, iguales en los tres escenarios (sin autoescala). Cuentas 0–24.
  - Se abre primero con las cuentas a 2 K y el aviso de cobertura.
  - Soporte propio vs. mismas imágenes-celda que 2 K: los píxeles nativos pueden variar.
  - Diferencias (deltas) solo existen en las 5,875 celdas de referencia; NoData no es cero.
  - Las bandas de violación de anidamiento son control de calidad: no se ofrecen como mapa.
  - LST se rotula «temperatura de la superficie» (no del suelo ni del aire).
  - GeoTIFF EPSG:32614 como autoridad; reproyección solo para dibujar (vecino más cercano); el clic
    consulta la celda original. Las claves rRRR_cCCC no se unen con I31.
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
RAIZ = AQUI / CONFIG["entrega_i36"]["carpeta"]
CIERRE = AQUI / CONFIG["entrega_i36"]["cierre"]
ZIP = AQUI / "data" / "originales" / CONFIG["entrega_i36"]["zip_origen"]

ESCENARIOS = {2: "Filtro estricto: 2 K (referencia)", 3: "Filtro intermedio: 3 K (prueba)",
              4: "Filtro flexible: 4 K (prueba)"}
VARIABLES = {  # sufijo de capa → (nombre sencillo, unidad para leer, ¿existe con mismas imágenes-celda?)
    "pair_count": ("Cuántas imágenes sirvieron en cada cuadro", "imágenes (no días)", True),
    "lst_mean": ("Temperatura de la superficie de día", "°C de superficie", True),
    "ndvi_mean": ("Qué tan verde está (NDVI)", "índice sin unidad, -1 a 1", True),
    "valid_fraction_mean": ("Qué parte de cada cuadro se pudo ver", "fracción 0 a 1", True),
    "eligible_count": ("Imágenes que cubrían bien el cuadro", "imágenes (no días)", False),
    "any_count": ("Imágenes que pasaron por el cuadro", "imágenes (no días)", False),
    "lst_delta": ("Cuánto cambia la temperatura frente al filtro estricto", "°C (mismas imágenes-celda)", None),
    "ndvi_delta": ("Cuánto cambia el verde (NDVI) frente al filtro estricto", "índice (mismas imágenes-celda)", None),
}
CORTO = {"pair_count": "imágenes con par válido", "lst_mean": "superficie °C", "ndvi_mean": "NDVI",
         "valid_fraction_mean": "parte vista (0 a 1)", "eligible_count": "imágenes que cubrían bien",
         "any_count": "imágenes que pasaron", "lst_delta": "cambio °C vs 2 K", "ndvi_delta": "cambio NDVI vs 2 K"}
SOPORTES = {"propio": "Todas las imágenes que pasan este filtro", "comun": "Solo las que también pasaron el filtro estricto"}


def disponible():
    return FALTA is None and (RAIZ / "MANIFIESTO.json").exists() and CIERRE.exists() and ZIP.exists()


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def identidad():
    return _sha(RAIZ / "MANIFIESTO.json")


def _leer(nombre):
    return json.loads((RAIZ / nombre).read_text(encoding="utf-8"))


@st.cache_resource(show_spinner="Verificando la entrega I36 (cierre, huellas y reglas)…")
def _verificado(ident):
    cierre = json.loads(CIERRE.read_text(encoding="utf-8"))
    if cierre["status"] != "accepted_private_descriptive" or cierre["public_release_authorized"] \
            or cierre["scientific_eligible"] or cierre["ui_verified"]:
        raise ValueError("I36: el cierre no autoriza consumo privado descriptivo")
    if not ZIP.exists():  # se exige en cada arranque: sin el ZIP no se puede comparar con el cierre
        raise ValueError(f"I36: falta {ZIP.name} en data/originales; no se puede verificar contra el cierre")
    if _sha(ZIP) != cierre["packages"][ZIP.name]["sha256"]:
        raise ValueError("I36: el ZIP original no coincide con CIERRE_ENTREGA.json")
    m = _leer("MANIFIESTO.json")
    for rel, h in m["files_sha256"].items():
        if _sha(RAIZ / rel) != h:
            raise ValueError("Archivo alterado en la entrega I36: " + rel)
    cat, con = _leer("catalog.json"), _leer("contract.json")
    for capa in cat["layers"]:
        if m["files_sha256"].get(capa["path"]) != capa["sha256"]:
            raise ValueError("El catálogo I36 no coincide con el manifiesto: " + capa["id"])
    for fuente in (cat, con):
        for b in ("public_release_authorized", "scientific_eligible", "ui_verified", "preferred_threshold_selected"):
            if fuente.get(b, False) is not False:
                raise ValueError(f"I36: {b} debería ser false")
    resumen = _leer("summary.json")
    return {"release": m["release"], "catalogo": cat, "contrato": con, "rejilla": _leer("grid.json"),
            "capas": {c["id"]: c for c in cat["layers"]},
            "escenarios": {s["threshold_K"]: s for s in resumen["scenarios"]},
            "estadisticas": {s["id"]: s for s in _leer("statistics.json")}}


def _d():
    return _verificado(identidad())


def version():
    return _d()["release"]


def aviso_version():
    if disponible() and identidad() != CONFIG["entrega_i36"]["manifiesto_sha256"]:
        st.warning("La entrega I36 en data/ no coincide con config_visor.json. Revisa su versión y contrato.")


def capa_id(k, var, soporte):
    """Traduce lo elegido al id del catálogo, tal cual (sin inventar capas)."""
    if var in ("lst_delta", "ndvi_delta"):
        return f"k{k}_{var.split('_')[0]}_delta_same_image_cells" if k > 2 else None
    if soporte == "comun" and k > 2 and VARIABLES[var][2]:
        return f"k{k}_common_{var}"
    return f"k{k}_{var}"


def panel():
    vacio = {"capa": None, "k": None, "var": None, "soporte": None, "encuadre": False}
    if not disponible():
        st.info("Falta la librería rasterio." if FALTA else
                "No se puede verificar la entrega I36: falta su carpeta, su cierre o el ZIP original en "
                "data/originales (ver config_visor.json). La sección queda bloqueada.")
        return vacio
    st.caption("¿Cambia el mapa de calor del suelo si somos más o menos exigentes con la calidad de las imágenes? "
               "Mismas fotos de satélite de marzo a mayo de 2025; solo cambia el filtro. No son años distintos.")
    ver = st.checkbox("Ver esta comparación", False, key="sen_ver")
    if not ver:
        return vacio
    k = st.radio("Qué tan exigente es el filtro", list(ESCENARIOS), format_func=ESCENARIOS.get, key="sen_k",
                 help="Cada medición de temperatura del satélite trae un margen de error (en grados, K). El filtro "
                      "estricto solo acepta hasta 2 grados de error; los otros aceptan 3 o 4, así que cubren más "
                      "zonas pero con menos precisión. (Nombre técnico: ST_QA.)")
    opciones = [v for v in VARIABLES if k > 2 or not v.endswith("delta")]
    var = st.selectbox("Qué ver", opciones, format_func=lambda v: VARIABLES[v][0], key="sen_var",
                       help="Empieza por «Cuántas imágenes sirvieron» para ver dónde hay dato.")
    soporte = "propio"
    if k > 2 and VARIABLES[var][2]:
        soporte = st.radio("Con qué imágenes", list(SOPORTES), format_func=SOPORTES.get, key="sen_soporte",
                           horizontal=False,
                           help="La segunda opción usa solo las fotos que también pasaron el filtro estricto en "
                                "cada cuadro, para comparar más parejo.")
    encuadre = st.checkbox("Acercar a toda el área de estudio", False, key="sen_encuadre")
    return {"capa": capa_id(k, var, soporte), "k": k, "var": var, "soporte": soporte, "encuadre": encuadre}


def nombre_mapa(sel):
    if not sel.get("capa"):
        return None
    return f"Calor del suelo, filtro {sel['k']} K · {VARIABLES[sel['var']][0]}"


@st.cache_data(show_spinner="Preparando el mapa de sensibilidad…")
def _imagen(ident, capa):
    d = _verificado(ident)
    c = d["capas"][capa]
    valores, limites, info = rw.a_web(RAIZ / c["path"], 1, sobremuestreo=3)
    dentro, _, _ = rw.a_web(RAIZ / d["capas"]["k2_any_count"]["path"], 1, sobremuestreo=3)  # toda la rejilla
    gris = np.isfinite(dentro) if c["unit"] != "images" else None  # a las cuentas NO se les pone máscara
    return rw.colorear(valores, c["palette_rgb"], c["range"], opacidad=0.8, gris_sin_dato=gris), limites, info


def dibujar(m, sel):
    if not sel.get("capa"):
        return
    d = _d()
    c = d["capas"][sel["capa"]]
    rgba, limites, _ = _imagen(identidad(), sel["capa"])
    folium.raster_layers.ImageOverlay(rgba, bounds=limites, mercator_project=False, name=nombre_mapa(sel),
                                      interactive=False, zindex=1).add_to(m)
    gris = "" if c["unit"] == "images" else " · gris = sin dato"
    rw.escala(c["palette_rgb"], c["range"], f"{sel['k']} K · {CORTO[sel['var']]}{gris}").add_to(m)
    folium.GeoJson(json.loads((AQUI / CONFIG["entrega_i34"]["carpeta"] / "regional_footprint.geojson").read_text()),
                   name="Área de estudio", style_function=lambda f: {"color": "#111", "weight": 1.5,
                                                                    "dashArray": "4 4", "fillOpacity": 0},
                   tooltip="Área de estudio (rectángulo regional, no es el límite de la CDMX)").add_to(m)


def encuadre(sel):
    if sel.get("capa") and sel.get("encuadre"):
        from rasterio.warp import transform_bounds
        g = _d()["rejilla"]
        o, s, e, n = transform_bounds(g["crs"], "EPSG:4326", *g["bounds"])
        return [[s, o], [n, e]]
    return None


def consulta(lat, lon, sel):
    """Valores del cuadro ORIGINAL del clic para el escenario elegido (todas sus variables)."""
    if not sel.get("capa"):
        return None
    d = _d()
    filas, celda = [], None
    for var, (nombre, unidad, _) in VARIABLES.items():
        cid = capa_id(sel["k"], var, sel["soporte"])
        if cid is None:
            continue
        v, celda = rw.valor_en(RAIZ / d["capas"][cid]["path"], lat, lon)
        if celda is None:
            return {"fuera": True}
        filas.append((nombre, "sin dato (no es cero)" if v is None else
                      (f"{v:.0f}" if "imágenes" in unidad else f"{v:.3f}" if "ndvi" in var else f"{v:.2f}"), unidad))
    return {"fuera": False, "cuadro": f"r{celda[0]:03d}_c{celda[1]:03d}", "filas": filas}


def notas(sel):
    if not sel.get("capa"):
        return
    d = _d()
    esc = d["escenarios"][sel["k"]]
    st.warning(f"**Escenarios exploratorios: no elijas el filtro solo porque cubre más.** Con el filtro de "
               f"{sel['k']} K hay dato en {esc['observed_cells']:,} de 59,400 cuadros "
               f"({esc['observed_fraction_rectangle'] * 100:.1f} % del rectángulo de estudio, no de la CDMX). Cubrir "
               "más no es medir mejor: los filtros de 3 y 4 K aceptan más error. El de 2 K sigue siendo la referencia.")
    if sel["var"].endswith("delta"):
        st.caption("**Cómo leerlo:** cuánto cambia el valor frente al filtro estricto, usando las mismas fotos en cada "
                   "cuadro. Solo existe en los 5,875 cuadros que tienen dato con el filtro estricto; el resto queda en "
                   "gris (sin dato, no es cero). Rojo = sale más alto; azul = más bajo. Solo describe la diferencia.")
    else:
        st.caption("**Cómo leerlo:** mismo periodo (marzo a mayo de 2025) con los tres filtros; solo cambia cuánto "
                   "error se acepta. Es la temperatura del suelo de día (techos, calles, tierra, plantas), no la del "
                   "aire que sentimos. Los colores significan lo mismo con los tres filtros.")
    with st.expander("Tabla: cuánto cambian los promedios entre filtros"):
        t = pd.read_csv(RAIZ / "comparisons.csv")
        st.dataframe(pd.DataFrame({
            "Escenario": t["threshold_K"].map(lambda x: f"{x} K"),
            "Variable": t["variable"].map({"lst": "Temperatura de la superficie", "ndvi": "NDVI"}),
            "Comparación": t["comparison"].map({
                "own_support_minus_baseline": "Todas sus imágenes − filtro estricto",
                "same_image_cells_minus_baseline": "Mismas imágenes − filtro estricto",
                "own_minus_same_image_cells": "Todas sus imágenes − mismas imágenes"}),
            "Promedio del cambio": t["mean_delta_unweighted_cells"].round(3),
            "Unidad": t["unit"].map({"degC": "°C", "dimensionless": "sin unidad"}),
        }), hide_index=True)
        st.caption("Promedio simple de los 5,875 cuadros con dato en el filtro estricto; no toma en cuenta cuánta gente "
                   "vive ahí y no es un promedio de toda la CDMX.")
    with st.expander("Límites de estos datos (texto técnico de la fuente)"):
        for x in d["contrato"]["limits"]:
            st.markdown(f"- {x}")
    st.caption(f"Fuente: satélite Landsat procesado por el equipo · entrega {version()} · uso interno, no publicable.")
