"""
Aire (PM2.5 por mes y NO₂ de enero, 2025) y sismo del 19 de septiembre de 2017.
Entregas I32 v1 (aire) e I33 v1 (sismo). Sustituyen en el visor a la I30, que viaja dentro de ellas
como antecedente (inputs/) sin cambios.

Solo VISUALIZACIÓN (front). Antes de mostrar se verifica el manifiesto de cada entrega (huella SHA-256
de cada archivo), que el catálogo apunte a esos archivos y que los indicadores de uso sigan en falso.

Reglas que se respetan:
  Aire (I32)
  - Hay 22 estaciones y 264 filas estación-mes: se FILTRA por mes antes de dibujar.
  - 95 meses-estación sin observaciones: media null (gris, "sin dato"), nunca cero.
  - FAR y SAC no tienen ubicación: no se dibujan, pero aparecen en la tabla.
  - Media de horas con lectura, no promedio normativo ni exposición. Ubicaciones no validadas para 2025.
  - NO₂ es columna troposférica en mol/m² (satélite), PM2.5 es µg/m³ en superficie: no se comparan, no se
    calculan cocientes. El NO₂ solo existe para enero de 2025: no se ofrece con otros meses.
  Sismo (I33)
  - Tres GeoTIFF monobanda: MMI (intensidad), PGA (% de g), PGV (cm/s). No se suman ni se convierten.
  - Leyenda propia de la entrega, no escala oficial de daños. NoData no es cero.
  - Evento 2017-09-19; modelo procesado 2020-06-05. No es daño, riesgo actual, suelo ni predicción.
  - El PNG no se pega como cuadrilátero: se usa el GeoTIFF reproyectado sin interpolar (raster_web.py).
  Uso interno: public_release_authorized=false, ui_verified=false. GWR bloqueado.
"""
import hashlib
import html
import json
from pathlib import Path

import folium
import pandas as pd
import streamlit as st
from branca.colormap import linear

try:
    import raster_web as rw
    FALTA = None
except ImportError as e:
    rw, FALTA = None, str(e)

AQUI = Path(__file__).parent
CONFIG = json.loads((AQUI / "config_visor.json").read_text(encoding="utf-8"))
AIRE = AQUI / CONFIG["entrega_i32"]["carpeta"]
SISMO = AQUI / CONFIG["entrega_i33"]["carpeta"]
OPACIDAD = CONFIG["presentacion"].get("opacidad_raster_sismo", 0.6)
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]
BANDAS = {"mmi": "Intensidad: qué tan fuerte se sintió (MMI)", "pga": "Qué tanto se aceleró el suelo (PGA)",
          "pgv": "Qué tan rápido se movió el suelo (PGV)"}
UNIDAD_SISMO = {"mmi": "intensidad, sin unidad", "pga": "% de g", "pgv": "cm/s"}


def _nombre_mes(m):
    return "Todo 2025" if m == "anual" else f"{MESES[int(m[5:]) - 1]} {m[:4]}"


def disponible():
    return FALTA is None and (AIRE / "MANIFIESTO.json").exists() and (SISMO / "MANIFIESTO.json").exists()


def _sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def identidad():
    return _sha(AIRE / "MANIFIESTO.json") + _sha(SISMO / "MANIFIESTO.json")


def _leer(raiz, nombre):
    return json.loads((raiz / nombre).read_text(encoding="utf-8"))


def _revisar(raiz, nombre):
    m = _leer(raiz, "MANIFIESTO.json")
    for rel, h in m["files_sha256"].items():
        if _sha(raiz / rel) != h:
            raise ValueError(f"Archivo alterado en la entrega {nombre}: {rel}")
    cat = _leer(raiz, "catalog.json")
    for capa in cat["layers"]:
        if "sha256" in capa and m["files_sha256"].get(capa["path"]) != capa["sha256"]:
            raise ValueError(f"El catálogo {nombre} no coincide con el manifiesto: {capa['id']}")
    con = _leer(raiz, "contract.json")
    for bandera in ("public_release_authorized", "scientific_eligible", "ui_verified"):
        if con.get(bandera, False) is not False:
            raise ValueError(f"{nombre}: {bandera} debería ser false")
    return m["release"], cat, con


@st.cache_resource(show_spinner="Verificando las entregas I32 e I33 (huellas y reglas)…")
def _verificado(ident):
    ra, cat_a, con_a = _revisar(AIRE, "I32")
    rs, cat_s, con_s = _revisar(SISMO, "I33")
    q = _leer(AIRE, "monthly_qa.json")
    mensual = _leer(AIRE, "monthly.geojson")["features"]
    if len(mensual) != q["station_months"] or len({f["properties"]["station_code"] for f in mensual}) != q["stations"]:
        raise ValueError("I32: filas estación-mes distintas a las declaradas")
    return {"aire": {"release": ra, "catalogo": cat_a, "contrato": con_a, "qa": q},
            "sismo": {"release": rs, "catalogo": {c["id"]: c for c in cat_s["layers"]}, "contrato": con_s,
                      "leyendas": {l["id"]: l for l in _leer(SISMO, "legends.json")["layers"]},
                      "qa": _leer(SISMO, "qa.json")}}


def _d():
    return _verificado(identidad())


def version():
    d = _d()
    return f"{d['aire']['release']} (aire) e {d['sismo']['release']} (sismo)"


def aviso_version():
    if not disponible():
        return
    if (_sha(AIRE / "MANIFIESTO.json") != CONFIG["entrega_i32"]["manifiesto_sha256"]
            or _sha(SISMO / "MANIFIESTO.json") != CONFIG["entrega_i33"]["manifiesto_sha256"]):
        st.warning("Las entregas I32/I33 en data/ no coinciden con config_visor.json. Revisa su versión y contrato.")


# ------------------------------------------------------------------ panel
def panel():
    vacio = {"aire": False, "mes": None, "color_aire": None, "no2": False, "sismo": None, "encuadre": False}
    if not disponible():
        st.info("Falta la librería rasterio: en la terminal, con el .venv activado, corre "
                "`pip install rasterio==1.5.1` y reinicia el visor." if FALTA else
                "No se encontraron las entregas I32/I33 (ver config_visor.json).")
        return vacio
    st.caption("Contaminación del aire medida en 2025 y qué tan fuerte se sintió el sismo del 19 de septiembre de 2017.")
    aire = st.checkbox("Contaminación del aire en estaciones (PM2.5, 2025)", False, key="amb_aire",
                       help="PM2.5 son partículas muy finas que flotan en el aire. Cada punto es una estación que las "
                            "mide; se muestra el promedio de las horas que sí midió. No es la norma oficial ni lo que "
                            "respira cada persona, y no se inventan valores entre estaciones.")
    mes, color_aire = None, None
    if aire:
        meses = _d()["aire"]["catalogo"]["layers"][0]["allowed_months"]
        mes = st.selectbox("Periodo", ["anual"] + meses, format_func=_nombre_mes, key="amb_mes")
        color_aire = st.radio("Color de los puntos", ["promedio", "completitud"], horizontal=True,
                              key="amb_color",
                              format_func=lambda x: "Promedio de PM2.5" if x == "promedio" else "Qué tanto midió",
                              help="«Qué tanto midió» = horas con lectura entre horas del periodo.")
    puede_no2 = (not aire) or mes == "2025-01"
    no2 = st.checkbox("Dióxido de nitrógeno visto por satélite (NO₂, enero 2025)", False, key="amb_no2",
                      disabled=not puede_no2,
                      help="Solo existe para enero de 2025. Es la cantidad de NO₂ en la columna de aire sobre "
                           "cada cuadro, medida desde el espacio: no es lo que mide una estación a ras de suelo."
                      if puede_no2 else "Solo existe para enero de 2025: elige «enero 2025» en Periodo.")
    sismo = st.selectbox("Mapa del sismo del 19 de septiembre de 2017", ["Ninguno"] + list(BANDAS), key="amb_sismo",
                         format_func=lambda b: BANDAS.get(b, b),
                         help="Sacudida estimada por el modelo ShakeMap del USGS para ese sismo. No es daño, riesgo "
                              "actual ni imagen de satélite.")
    encuadre = False
    if sismo != "Ninguno":
        encuadre = st.checkbox("Acercar a toda la región del sismo", False, key="amb_encuadre",
                               help="El mapa del sismo cubre una región mucho mayor que la ciudad; el epicentro "
                                    "está fuera de la CDMX.")
    return {"aire": aire, "mes": mes, "color_aire": color_aire, "no2": bool(no2 and puede_no2),
            "sismo": None if sismo == "Ninguno" else sismo, "encuadre": encuadre}


def mapa_color(sel):
    """Nombre del mapa de colores de esta sección (para la regla de uno a la vez)."""
    if sel.get("sismo"):
        return BANDAS[sel["sismo"]]
    if sel.get("no2"):
        return "NO₂ satelital (enero 2025)"
    return None


# ------------------------------------------------------------------ aire
@st.cache_data(show_spinner=False)
def _filas_aire(ident, mes):
    """Filas del periodo elegido (filtradas ANTES de dibujar) y nombres de estación."""
    ref = _leer(AIRE, "stations_reference.geojson")["features"]
    nombres = {f["properties"]["station_code"]: f["properties"]["station_name"] for f in ref}
    if mes == "anual":
        filas = ref
    else:
        filas = [f for f in _leer(AIRE, "monthly.geojson")["features"] if f["properties"]["month"] == mes]
    return filas, nombres


def _pct(v):
    return "sin dato" if v is None else f"{v * 100:.0f} %"


def _num(v, fmt="{:.1f}"):
    return "sin dato" if v is None else fmt.format(v)


def estaciones(m, sel):
    if not sel["aire"]:
        return
    filas, nombres = _filas_aire(identidad(), sel["mes"])
    con = [f for f in filas if f["geometry"] is not None]
    if sel["color_aire"] == "completitud":
        escala = linear.Blues_09.scale(0, 1)
        escala.caption = f"Qué tanto midió, {_nombre_mes(sel['mes'])} (1 = todas las horas)"
        valor = lambda p: p["calendar_completeness"]
    else:
        medias = [f["properties"]["mean_observed_ug_m3"] for f in con
                  if f["properties"]["mean_observed_ug_m3"] is not None]
        escala = linear.YlOrRd_09.scale(min(medias), max(medias))
        escala.caption = f"PM2.5 {_nombre_mes(sel['mes'])} (µg/m³) · gris = sin lecturas"
        valor = lambda p: p["mean_observed_ug_m3"]
    capa = folium.FeatureGroup(name=f"Estaciones PM2.5 ({_nombre_mes(sel['mes'])})")
    for f in con:
        p = f["properties"]
        lon, lat = f["geometry"]["coordinates"]
        media, v = p["mean_observed_ug_m3"], valor(p)
        texto = (f"<b>{html.escape(nombres.get(p['station_code'], p['station_code']))}</b> ({p['station_code']}) · "
                 f"{_nombre_mes(sel['mes'])}<br>"
                 + (f"Promedio de horas con lectura: <b>{_num(media)} µg/m³</b><br>" if media is not None else
                    "<b>Sin lecturas de PM2.5 en este periodo</b> (sin dato, no cero)<br>")
                 + f"Horas con lectura: {p['n_observed']:,} de {p['n_slots']:,} ({_pct(p['calendar_completeness'])})<br>"
                 f"Mín.–máx. observado: {_num(p['min_observed_ug_m3'], '{:.0f}')}–"
                 f"{_num(p['max_observed_ug_m3'], '{:.0f}')} µg/m³<br>"
                 "<i>Ubicación de referencia, no validada para 2025. No es la norma oficial.</i>")
        folium.CircleMarker([lat, lon], radius=9, color="#111", weight=1.2, fill=True,
                            fill_color="#9ca3af" if v is None else escala(v), fill_opacity=0.95,
                            tooltip=folium.Tooltip(texto)).add_to(capa)
    capa.add_to(m)
    escala.add_to(m)


@st.cache_data(show_spinner="Preparando el NO₂ de enero…")
def _no2(ident):
    return _leer(AIRE, "no2_cells.geojson")


def no2(m, sel):
    if not sel["no2"]:
        return
    g = _no2(identidad())
    vals = [f["properties"]["no2_mean_mol_m2"] for f in g["features"] if f["properties"]["no2_mean_mol_m2"] is not None]
    # Solo la LEYENDA usa 0.0001 mol/m² como paso (dicho en el título) para que se lean los números;
    # el cursor y las tablas muestran el valor tal cual en mol/m².
    escala = linear.PuRd_09.scale(min(vals) * 1e4, max(vals) * 1e4)
    escala.caption = "NO₂ enero 2025 (× 0.0001 mol/m²)"

    def estilo(f):
        v = f["properties"]["no2_mean_mol_m2"]
        return {"fillColor": "#9ca3af" if v is None else escala(v * 1e4), "color": "#00000000", "weight": 0,
                "fillOpacity": 0.65}

    for f in g["features"]:  # texto para el cursor; el número se muestra tal cual, en mol/m²
        p = f["properties"]
        p["NO₂ (mol/m²)"] = "sin dato" if p["no2_mean_mol_m2"] is None else f"{p['no2_mean_mol_m2']:.2e}"
        p["Imágenes válidas"] = p["valid_image_observations"]
    folium.GeoJson(g, name="NO₂ satelital (enero 2025)", style_function=estilo,
                   tooltip=folium.GeoJsonTooltip(["cell_id", "NO₂ (mol/m²)", "Imágenes válidas"],
                                                 aliases=["Cuadro", "NO₂ (mol/m²)", "Imágenes válidas"])).add_to(m)
    escala.add_to(m)


# ------------------------------------------------------------------ sismo
@st.cache_data(show_spinner="Preparando el mapa del sismo…")
def _imagen(ident, banda):
    d = _verificado(ident)["sismo"]
    valores, limites, info = rw.a_web(SISMO / d["catalogo"][banda]["path"], 1, sobremuestreo=1)
    ley = d["leyendas"][banda]
    paleta = [s["rgb"] for s in ley["stops"]]
    return rw.colorear(valores, paleta, ley["domain"], opacidad=OPACIDAD), limites, info


def sismo(m, sel):
    if not sel["sismo"]:
        return
    d = _d()["sismo"]
    rgba, limites, _ = _imagen(identidad(), sel["sismo"])
    folium.raster_layers.ImageOverlay(rgba, bounds=limites, mercator_project=False, name=BANDAS[sel["sismo"]],
                                      interactive=False, zindex=1).add_to(m)
    ley = d["leyendas"][sel["sismo"]]
    rw.escala([s["rgb"] for s in ley["stops"]], ley["domain"],
              f"{ley['band_name']} ({UNIDAD_SISMO[sel['sismo']]}) · leyenda propia").add_to(m)
    folium.GeoJson(_leer(SISMO, "footprint.geojson"), name="Región del modelo del sismo",
                   style_function=lambda f: {"color": "#1e3a8a", "weight": 1, "dashArray": "4 4", "fillOpacity": 0},
                   tooltip="Región que cubre el modelo (no es un límite administrativo)").add_to(m)
    e = _leer(SISMO, "epicenter.geojson")["features"][0]
    p = e["properties"]
    lon, lat = e["geometry"]["coordinates"]
    folium.CircleMarker([lat, lon], radius=8, color="#111", weight=2, fill=True, fill_color="#fff", fill_opacity=1,
                        tooltip=folium.Tooltip(
                            f"<b>Epicentro</b> ({p['event_id']})<br>Magnitud {p['magnitude']} {p['magnitude_type']} · "
                            f"profundidad {p['depth_km']} km<br>{p['time_utc']} (UTC)<br>"
                            "<i>Magnitud y profundidad no son la intensidad en cada lugar.</i>")).add_to(m)


def encuadre(sel):
    if sel.get("sismo") and sel.get("encuadre"):
        b = _leer(SISMO, "grid.json")["bounds_wsen"]
        return [[b[1], b[0]], [b[3], b[2]]]
    return None


def consulta(lat, lon, sel):
    """Valor de las tres bandas del sismo en la celda del clic (cada una con su unidad, sin sumarlas)."""
    if not sel.get("sismo"):
        return None
    d = _d()["sismo"]
    filas = []
    for b in BANDAS:
        v, celda = rw.valor_en(SISMO / d["catalogo"][b]["path"], lat, lon)
        if celda is None:
            return {"fuera": True}
        filas.append((BANDAS[b], "sin dato (no es cero)" if v is None else f"{v:.2f}", UNIDAD_SISMO[b]))
    return {"fuera": False, "filas": filas}


# ------------------------------------------------------------------ notas
def notas(sel):
    d = _d()
    if sel["aire"]:
        filas, nombres = _filas_aire(identidad(), sel["mes"])
        con = [f for f in filas if f["geometry"] is not None]
        sin = [f["properties"]["station_code"] for f in filas if f["geometry"] is None]
        vacias = [f["properties"]["station_code"] for f in con if f["properties"]["mean_observed_ug_m3"] is None]
        st.caption(f"**Cómo leerlo (aire, {_nombre_mes(sel['mes'])}):** cada punto es una estación de monitoreo. "
                   f"{len(con)} estaciones en el mapa"
                   + (f"; en gris, {', '.join(vacias)}: no registraron ninguna lectura en este periodo (sin dato, no "
                      "cero)" if vacias else "")
                   + f". {', '.join(sin)} no tienen ubicación y no se dibujan, pero están en la tabla.")
        st.caption("Es lo que midió cada estación, no lo que respira toda la zona: no se rellena entre estaciones. "
                   "El promedio no es la norma oficial. Horas sin lectura quedan como desconocidas, no como cero. "
                   "Zona horaria del archivo sin confirmar.")
        with st.expander("Tabla de estaciones del periodo (incluye las que no tienen ubicación)"):
            t = pd.DataFrame([f["properties"] for f in filas])
            st.dataframe(pd.DataFrame({
                "Estación": t["station_code"].map(lambda c: f"{nombres.get(c, c)} ({c})"),
                "Promedio (µg/m³)": t["mean_observed_ug_m3"].round(1),
                "Horas con lectura": t["n_observed"], "Horas del periodo": t["n_slots"],
                "% del periodo con lectura": (t["calendar_completeness"] * 100).round(0),
                "¿En el mapa?": t["station_code"].map(lambda c: "no: sin ubicación" if c in sin else "sí"),
            }), hide_index=True)
        if sel["mes"] == "anual":
            q = d["aire"]["qa"]
            st.caption(f"En todo 2025 hay {q['months_without_observations']} meses-estación sin ninguna lectura; "
                       "elige un mes en «Periodo» para verlos.")
    if sel["no2"]:
        st.caption("**Cómo leerlo (NO₂):** cada cuadro de unos 1 km muestra cuánto dióxido de nitrógeno había en la "
                   "columna de aire encima, visto por satélite, en enero de 2025 (mol/m²). No es lo mismo que el "
                   "PM2.5 de las estaciones (µg/m³ a ras de suelo): no se comparan ni se dividen.")
        if sel["aire"]:
            with st.expander("Enero 2025: estación y cuadro de NO₂ donde cae (solo descriptivo)"):
                c = pd.read_csv(AIRE / "context.csv")
                st.dataframe(pd.DataFrame({
                    "Estación": c["station_code"],
                    "PM2.5 enero (µg/m³)": c["mean_observed_ug_m3"].round(1),
                    "Cuadro NO₂": c["no2_cell_id"].fillna("—"),
                    "NO₂ enero (mol/m²)": c["no2_mean_mol_m2"].map(lambda v: "sin dato" if pd.isna(v) else f"{v:.2e}"),
                    "Estado": c["no2_context_state"].map({"observed": "con dato",
                                                          "unknown_location": "estación sin ubicación"}),
                }), hide_index=True)
                st.caption("Solo dice en qué cuadro cae cada estación. Las horas no están armonizadas (estación: "
                           "calendario local sin confirmar; satélite: UTC). No es validación entre sensores.")
    if sel["sismo"]:
        e = _leer(SISMO, "epicenter.geojson")["features"][0]["properties"]
        con = d["sismo"]["contrato"]
        st.caption(f"**Cómo leerlo (sismo):** qué tan fuerte se estima que se sintió el sismo del 19 de septiembre de "
                   f"2017 (magnitud {e['magnitude']}) en cada lugar de la región, según el modelo ShakeMap del USGS "
                   f"(procesado el {con['product_process_timestamp'][:10]}). Azul más oscuro = sacudida estimada "
                   "mayor. El punto blanco es el epicentro. Haz clic en el mapa para ver los tres valores del lugar.")
        st.caption("Es una estimación de un evento histórico: no muestra daños, ni riesgo actual, ni tipo de suelo. "
                   "Cada mapa (MMI, PGA, PGV) tiene su propia unidad; no se suman. La leyenda es propia, no una "
                   "escala oficial de daños. No incluye banda de incertidumbre.")
    if sel["aire"] or sel["no2"] or sel["sismo"]:
        st.caption(f"Fuente: estaciones de monitoreo de la CDMX, satélite Sentinel-5P y ShakeMap del USGS, procesados "
                   f"por el equipo · entregas {version()} · uso interno, no publicable.")
