"""
Lluvia estimada CHIRPS, 2022 y 2023 (por mes y por año) — entrega I39 r01, normalización n01.

Solo VISUALIZACIÓN (front). Antes de mostrar se verifica el MANIFIESTO (SHA-256 y tamaño de cada archivo),
que cada capa del catálogo coincida con el manifiesto y que los indicadores de uso sigan en falso.

Reglas del contrato I39 que se respetan:
  - 52 GeoTIFF de una banda: por año, 12 meses + anual, lluvia acumulada (mm) y días válidos.
  - Abre por defecto con la lluvia anual de 2022. Leyendas fijas de LEYENDAS.json (mensual 0–350 mm,
    anual 0–1500 mm), iguales entre años y entre meses.
  - Rejilla nativa 0.05° (unos 5 km), EPSG:4326, 10 × 13 celdas sobre un rectángulo que encierra la CDMX:
    se dibuja con vecino más cercano, sin suavizar. El clic consulta la celda original.
  - Cero mm es lluvia cero; NoData (-9999) es «sin dato» en gris. Días válidos: cero sería ningún día válido.
  - No es riesgo de inundación, lluvia a 300 m, observación de estación ni intensidad por hora.
    La media del rectángulo no es un «promedio de la CDMX». El contorno de la CDMX es solo referencia.
  - Se informa la normalización n01 (se quitó una columna externa vacía; ningún valor interior cambió).
  - Uso interno: ui_verified=false, scientific_eligible=false, sin publicación.
"""
import hashlib
import json
from pathlib import Path

import folium
import numpy as np
import streamlit as st

try:
    import raster_web as rw
    FALTA = None
except ImportError as e:
    rw, FALTA = None, str(e)

AQUI = Path(__file__).parent
CONFIG = json.loads((AQUI / "config_visor.json").read_text(encoding="utf-8"))
RAIZ = AQUI / CONFIG["entrega_i39"]["carpeta"]

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]
PERIODOS = ["year"] + [f"{i:02d}" for i in range(1, 13)]
VARIABLES = {"precipitation_sum_mm": "Cuánta lluvia cayó (mm)", "valid_days": "Días que se pudieron medir"}
LEYENDA_TEXTO = ("Es la lluvia que se calcula que cayó en todo el periodo, sumada (1 mm = 1 litro por metro "
                 "cuadrado). No representa riesgo de inundación.")


def _periodo(p):
    return "Todo el año" if p == "year" else MESES[int(p) - 1]


def disponible():
    return FALTA is None and (RAIZ / "MANIFIESTO.json").exists()


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def identidad():
    return _sha(RAIZ / "MANIFIESTO.json")


@st.cache_resource(show_spinner="Verificando la entrega I39 (huellas y reglas)…")
def _verificado(ident):
    m = json.loads((RAIZ / "MANIFIESTO.json").read_text(encoding="utf-8"))
    for f in m["files"]:
        p = RAIZ / f["path"]
        if ".." in Path(f["path"]).parts or not p.is_file() or p.stat().st_size != f["bytes"] or _sha(p) != f["sha256"]:
            raise ValueError("Archivo alterado o ausente en la entrega I39: " + f["path"])
    hashes = {f["path"]: f["sha256"] for f in m["files"]}
    cat = json.loads((RAIZ / "capas" / "CATALOGO.json").read_text(encoding="utf-8"))
    qa = json.loads((RAIZ / "QA.json").read_text(encoding="utf-8"))
    for fuente in [qa] + cat:
        for b in ("scientific_eligible", "ui_verified", "public_release_authorized"):
            if fuente.get(b, False) is not False:
                raise ValueError(f"I39: {b} debería ser false")
    for c in cat:
        if hashes.get("capas/" + c["file"]) != c["sha256"]:
            raise ValueError("El catálogo I39 no coincide con el manifiesto: " + c["file"])
    if qa["status"] != "technical_passed":
        raise ValueError("I39: QA técnica no aprobada")
    return {"release": m["release"], "capas": {(c["year"], c["period"], c["variable"]): c for c in cat},
            "leyendas": json.loads((RAIZ / "LEYENDAS.json").read_text(encoding="utf-8")), "qa": qa}


def _d():
    return _verificado(identidad())


def version():
    return _d()["release"]


def aviso_version():
    if disponible() and identidad() != CONFIG["entrega_i39"]["manifiesto_sha256"]:
        st.warning("La entrega I39 en data/ no coincide con config_visor.json. Revisa su versión y contrato.")


def panel():
    vacio = {"capa": None, "anio": None, "periodo": None, "var": None, "contorno": False, "encuadre": False}
    if not disponible():
        st.info("Falta la librería rasterio." if FALTA else "No se encontró la entrega I39 (ver config_visor.json).")
        return vacio
    st.caption("Cuánta lluvia cayó en 2022 y 2023, calculada con satélites y estaciones, en cuadros de unos 5 km. "
               "(Nombre de la fuente: CHIRPS.)")
    if not st.checkbox("Ver la lluvia", False, key="llu_ver"):
        return vacio
    anio = st.radio("Año", [2022, 2023], horizontal=True, key="llu_anio")
    periodo = st.selectbox("Periodo", PERIODOS, format_func=_periodo, key="llu_periodo")
    var = st.radio("Qué ver", list(VARIABLES), format_func=VARIABLES.get, key="llu_var",
                   help="«Días que se pudieron medir» cuenta los días que entraron en la suma; no son días sin "
                        "lluvia.")
    contorno = st.checkbox("Contorno de la CDMX (INEGI, dic. 2025)", True, key="llu_contorno")
    encuadre = st.checkbox("Acercar al rectángulo de la lluvia", False, key="llu_encuadre")
    return {"capa": (anio, periodo, var), "anio": anio, "periodo": periodo, "var": var,
            "contorno": contorno, "encuadre": encuadre}


def nombre_mapa(sel):
    if not sel.get("capa"):
        return None
    return f"Lluvia {sel['anio']} · {_periodo(sel['periodo'])} · {VARIABLES[sel['var']]}"


def _leyenda(c, ley):
    l = ley[c["legend_id"]]
    colores = l.get("colors") or ley["rain_month"]["colors"]  # días válidos no traen colores: misma rampa azul
    return rw.hex_rgb(colores), l["domain"], l["unit"]


@st.cache_data(show_spinner="Preparando el mapa de lluvia…")
def _imagen(ident, clave):
    d = _verificado(ident)
    c = d["capas"][clave]
    valores, limites, info = rw.a_web(RAIZ / "capas" / c["file"], 1, sobremuestreo=25)
    paleta, dominio, _ = _leyenda(c, d["leyendas"])
    dias = d["capas"][(clave[0], clave[1], "valid_days")]  # sin NoData: marca dónde está la rejilla
    dentro, _, _ = rw.a_web(RAIZ / "capas" / dias["file"], 1, sobremuestreo=25)
    gris = rw.hex_rgb([d["leyendas"]["noData"]["color"]])[0]  # #BDBDBD según LEYENDAS.json
    rgba = rw.colorear(valores, paleta, dominio, opacidad=0.7, gris_sin_dato=np.isfinite(dentro), color_gris=gris)
    return rgba, limites, info


def dibujar(m, sel):
    if not sel.get("capa"):
        return
    d = _d()
    c = d["capas"][sel["capa"]]
    rgba, limites, _ = _imagen(identidad(), sel["capa"])
    folium.raster_layers.ImageOverlay(rgba, bounds=limites, mercator_project=False, name=nombre_mapa(sel),
                                      interactive=False, zindex=1).add_to(m)
    paleta, dominio, unidad = _leyenda(c, d["leyendas"])
    rw.escala(paleta, dominio, f"{sel['anio']} · {_periodo(sel['periodo'])} · "
                               f"{'lluvia, mm' if unidad == 'mm' else 'días con dato'}").add_to(m)
    if sel.get("contorno"):
        folium.GeoJson(json.loads((RAIZ / "CDMX_referencia_diciembre2025.geojson").read_text()),
                       name="CDMX (INEGI dic. 2025)",
                       style_function=lambda f: {"color": "#111", "weight": 1.5, "dashArray": "5 4", "fillOpacity": 0},
                       tooltip="Límite CDMX, INEGI diciembre 2025 (referencia; no verificado para 2022/2023)").add_to(m)


def encuadre(sel):
    if sel.get("capa") and sel.get("encuadre"):
        b = _d()["qa"]["years"][0]["window"]["bounds"]
        return [[b[1], b[0]], [b[3], b[2]]]
    return None


def consulta(lat, lon, sel):
    if not sel.get("capa"):
        return None
    d = _d()
    lluvia = d["capas"][(sel["anio"], sel["periodo"], "precipitation_sum_mm")]
    dias = d["capas"][(sel["anio"], sel["periodo"], "valid_days")]
    v, celda = rw.valor_en(RAIZ / "capas" / lluvia["file"], lat, lon)
    if celda is None:
        return {"fuera": True}
    n, _ = rw.valor_en(RAIZ / "capas" / dias["file"], lat, lon)
    return {"fuera": False, "cuadro": f"r{celda[0]}_c{celda[1]}", "filas": [
        ("Lluvia acumulada", "sin dato" if v is None else f"{v:.1f}", f"mm · {_periodo(sel['periodo'])} {sel['anio']}"),
        ("Días con dato válido", "sin dato" if n is None else f"{n:.0f}", f"de {lluvia['expected_days']} esperados"),
        ("Tamaño de la celda", "0.05°", "unos 5 km por lado"),
        ("Fuente", "CHIRPS diario (UCSB-CHG)", "Funk et al., 2015"),
    ]}


def notas(sel):
    if not sel.get("capa"):
        return
    st.caption(f"**Cómo leerlo:** {LEYENDA_TEXTO} Cada cuadro mide unos 5 km, así que no muestra la lluvia calle por "
               "calle ni hora por hora. El rectángulo es más grande que la CDMX; su promedio no es el de la ciudad. "
               "0 mm sí quiere decir que no llovió; el gris quiere decir que no hay dato.")
    st.caption(f"Fuente: CHIRPS (UC Santa Barbara) procesado por el equipo · entrega {version()} · uso interno, no "
               "publicable · no muestra riesgo de inundación ni la causa de nada.")
