"""
Tipo de cobertura del suelo según Dynamic World (Google), marzo–mayo de 2022 y 2023 — entrega I40 r02.

Solo VISUALIZACIÓN (front). Antes de mostrar se verifica el MANIFIESTO (SHA-256 y tamaño de cada archivo),
que cada capa del catálogo coincida con el manifiesto y que los indicadores de uso sigan en falso.

Reglas del contrato I40 que se respetan:
  - Seis periodos exactos (mar/abr/may de 2022 y 2023); sin años completos, sin 2025.
  - Se abre con el soporte «días equivalentes válidos» de marzo 2022 (entrada recomendada por la entrega);
    no se impone ningún umbral «óptimo».
  - p_* = probabilidad media del modelo; f_* = frecuencia de etiqueta entre posiciones-día válidas. Escala fija
    0–1 compartida entre meses; no se llaman «porcentaje de cobertura». top1/margen = ambigüedad del modelo,
    no confianza calibrada. Soportes en días con escala fija 0–31.
  - invalid_equiv_days es auditoría (show_as_thematic=false): solo aparece al hacer clic, no como mapa.
  - NoData transparente; cero es un valor válido. El soporte del mes siempre se muestra al hacer clic.
  - No se ofrecen diferencias 2023−2022, sumas entre meses, ni un mapa de «uso de suelo» por clase ganadora.
  - GeoTIFF EPSG:32614 como autoridad; reproyección solo para dibujar (vecino más cercano); el clic consulta la
    celda original r{fila}_c{columna}. Contorno CDMX INEGI dic. 2025 solo como referencia.
  - Atribución CC-BY 4.0 visible. Uso interno: ui_verified=false, scientific_eligible=false, sin publicación.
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
RAIZ = AQUI / CONFIG["entrega_i40"]["carpeta"]
OVERRIDE = AQUI / CONFIG["leyendas_i40_v1_1"]["carpeta"]  # leyenda externa opcional 0–6 (solo valid_equiv_days)
ZIP = AQUI / "data" / "originales" / CONFIG["entrega_i40"]["zip_origen"]

MESES = {"03": "marzo", "04": "abril", "05": "mayo"}
PERIODOS = ["2022_03", "2022_04", "2022_05", "2023_03", "2023_04", "2023_05"]
CLASES = ["trees", "grass", "shrub_and_scrub", "crops", "built", "bare", "water", "flooded_vegetation", "snow_and_ice"]
TIPOS = {"soporte": "Cuánto se pudo observar (soporte)", "p": "Qué tan probable es cada tipo de suelo",
         "f": "Qué tan seguido se vio cada tipo de suelo", "ambig": "Qué tan dudoso estuvo el modelo"}
SOPORTES = ["valid_equiv_days", "days_any", "joint_equiv_days", "area_ever"]
AMBIG = ["mean_top1", "mean_margin"]
ATRIBUCION = ("Dynamic World, Google con National Geographic Society y World Resources Institute (CC-BY 4.0). "
              "Contiene datos modificados de Copernicus Sentinel. Brown et al. (2022), Scientific Data 9, 251.")


def _periodo(p):
    return f"{MESES[p[5:]]} {p[:4]}"


def disponible():
    return FALTA is None and (RAIZ / "MANIFIESTO.json").exists()


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def identidad():
    return _sha(RAIZ / "MANIFIESTO.json")


@st.cache_resource(show_spinner="Verificando la entrega I40 (huellas y reglas)…")
def _verificado(ident):
    m = json.loads((RAIZ / "MANIFIESTO.json").read_text(encoding="utf-8"))["files"]
    for f in m:
        p = RAIZ / f["path"]
        if ".." in Path(f["path"]).parts or not p.is_file() or p.stat().st_size != f["bytes"] or _sha(p) != f["sha256"]:
            raise ValueError("Archivo alterado o ausente en la entrega I40: " + f["path"])
    hashes = {f["path"]: f["sha256"] for f in m}
    cat = json.loads((RAIZ / "CATALOGO_FRONTEND.json").read_text(encoding="utf-8"))
    for c in cat["layers"]:
        if hashes.get(c["file"]) != c["sha256"]:
            raise ValueError("El catálogo I40 no coincide con el manifiesto: " + c["file"])
        for b in ("scientific_eligible", "ui_verified", "public_release_authorized"):
            if c.get(b, False) is not False:
                raise ValueError(f"I40: {b} debería ser false")
    if sorted({c["period"] for c in cat["layers"]}) != PERIODOS:
        raise ValueError("I40: los periodos del catálogo no son los seis esperados")
    capas = {(c["period"], c["variable"]): c for c in cat["layers"]}
    return {"release": cat["release"], "aviso": cat["warning"], "entrada": cat["default_recommendation"],
            "capas": capas, "leyendas": json.loads((RAIZ / "LEYENDAS.json").read_text(encoding="utf-8")),
            "detalle": _override(capas)}


def _override(capas):
    """Leyenda externa I40 v1.1: solo si está íntegra, atada a este ZIP y a esta leyenda, y ningún valor pasa de 6."""
    if not (OVERRIDE / "MANIFIESTO.json").exists():
        return {"ok": False, "motivo": "no se encontró la leyenda externa I40 v1.1"}
    for f in json.loads((OVERRIDE / "MANIFIESTO.json").read_text(encoding="utf-8"))["files"]:
        p = OVERRIDE / f["path"]
        if not p.is_file() or p.stat().st_size != f["bytes"] or _sha(p) != f["sha256"]:
            return {"ok": False, "motivo": "leyenda externa alterada: " + f["path"]}
    o = json.loads((OVERRIDE / "LEYENDAS_I40_v1_1_OVERRIDE.json").read_text(encoding="utf-8"))
    if not ZIP.exists() or _sha(ZIP) != o["parent_package_sha256"] or _sha(RAIZ / "LEYENDAS.json") != o["parent_legend_sha256"]:
        return {"ok": False, "motivo": "la leyenda externa no corresponde a este paquete I40"}
    import rasterio
    tope = o["optional_individual_view"]["max"]
    for p in o["periods"]:
        with rasterio.open(RAIZ / capas[(p, o["apply_only_to_variable"])]["file"]) as r:
            a = r.read(1)
        if (a[a != -9999] > tope).any():  # nunca recortar en silencio: se bloquea y se usa 0–31
            return {"ok": False, "motivo": f"hay valores mayores que {tope} en {p}; se usa la escala original"}
    return {"ok": True, "variable": o["apply_only_to_variable"], "leyenda": o["optional_individual_view"],
            "version": o["version"]}


def _d():
    return _verificado(identidad())


def version():
    return _d()["release"]


def aviso_version():
    if disponible() and identidad() != CONFIG["entrega_i40"]["manifiesto_sha256"]:
        st.warning("La entrega I40 en data/ no coincide con config_visor.json. Revisa su versión y contrato.")


def _nombre_clase(clase):
    return _d()["capas"][("2022_03", "p_" + clase)]["label"].split(": ", 1)[1]


def _etiqueta(var):
    return _d()["capas"][("2022_03", var)]["label"]


def panel():
    vacio = {"capa": None, "periodo": None, "var": None, "contorno": False, "encuadre": False}
    if not disponible():
        st.info("Falta la librería rasterio." if FALTA else "No se encontró la entrega I40 (ver config_visor.json).")
        return vacio
    st.caption("Un programa de Google mira fotos de satélite y dice qué hay en cada cuadro de 300 m: árboles, pasto, "
               "construcciones, agua… Mes por mes, de marzo a mayo de 2022 y 2023. (Nombre: Dynamic World.)")
    if not st.checkbox("Ver qué cubre el suelo", False, key="dw_ver"):
        return vacio
    periodo = st.selectbox("Mes", PERIODOS, format_func=_periodo, key="dw_periodo")
    detalle = False
    tipo = st.radio("Qué ver", list(TIPOS), format_func=TIPOS.get, key="dw_tipo",
                    help="Empieza por «Cuánto se pudo observar»: donde casi no hubo fotos útiles, lo demás es poco "
                         "confiable.")
    if tipo == "soporte":
        var = st.selectbox("Medida", SOPORTES, format_func=_etiqueta, key="dw_var_sop")
        det = _d()["detalle"]
        if var == "valid_equiv_days":
            if det["ok"]:
                detalle = st.checkbox("Detalle individual 0–6 días equivalentes válidos", False, key="dw_detalle",
                                      help="Leyenda opcional (I40 v1.1) para ver mejor un mes. Para comparar meses usa "
                                           "la escala original 0–31. No es un umbral de calidad.")
            else:
                st.caption("Detalle 0–6 no disponible: " + det["motivo"] + ".")
    elif tipo == "ambig":
        var = st.selectbox("Medida", AMBIG, format_func=_etiqueta, key="dw_var_amb",
                           help="Valores bajos = el programa dudó entre dos tipos de suelo. No es un porcentaje de "
                                "acierto.")
    else:
        clase = st.selectbox("Tipo de suelo", CLASES, format_func=_nombre_clase, key="dw_clase")
        var = f"{tipo}_{clase}"
    contorno = st.checkbox("Contorno de la CDMX (INEGI, dic. 2025)", True, key="dw_contorno")
    encuadre = st.checkbox("Acercar a toda el área de estudio", False, key="dw_encuadre")
    return {"capa": (periodo, var), "periodo": periodo, "var": var, "contorno": contorno, "encuadre": encuadre,
            "detalle": bool(tipo == "soporte" and var == "valid_equiv_days" and _d()["detalle"]["ok"] and detalle)}


def nombre_mapa(sel):
    if not sel.get("capa"):
        return None
    return f"Dynamic World {_periodo(sel['periodo'])} · {_etiqueta(sel['var'])}"


@st.cache_data(show_spinner="Preparando el mapa de Dynamic World…")
def _imagen(ident, clave, detalle=False):
    d = _verificado(ident)
    c = d["capas"][clave]
    ley = d["detalle"]["leyenda"] if detalle else d["leyendas"][c["legend_id"]]
    valores, limites, info = rw.a_web(RAIZ / c["file"], 1, sobremuestreo=3)
    return rw.colorear(valores, rw.hex_rgb(ley["colors"]), [ley["min"], ley["max"]], opacidad=0.8), limites, info


def dibujar(m, sel):
    if not sel.get("capa"):
        return
    d = _d()
    c = d["capas"][sel["capa"]]
    detalle = sel.get("detalle", False)
    rgba, limites, _ = _imagen(identidad(), sel["capa"], detalle)
    folium.raster_layers.ImageOverlay(rgba, bounds=limites, mercator_project=False, name=nombre_mapa(sel),
                                      interactive=False, zindex=1).add_to(m)
    ley = d["detalle"]["leyenda"] if detalle else d["leyendas"][c["legend_id"]]
    corto = c["label"].replace("Probabilidad media: ", "Prob. ").replace("Frecuencia de etiqueta: ", "Frec. ")
    modo = " · DETALLE 0–6" if detalle else ""
    rw.escala(rw.hex_rgb(ley["colors"]), [ley["min"], ley["max"]],
              f"{_periodo(sel['periodo'])} · {corto[:30]}{modo}").add_to(m)
    if sel.get("contorno"):
        folium.GeoJson(json.loads((RAIZ / "referencia" / "CDMX_INEGI_diciembre2025.geojson").read_text()),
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


def _fmt(c, v):
    if v is None:
        return "sin dato (no es cero)"
    return f"{v:.0f}" if c["unit"] == "days" else f"{v:.1f}" if c["unit"] == "equivalent_full_cell_days" else f"{v:.2f}"


def consulta(lat, lon, sel):
    """Celda original del clic: la medida elegida, el soporte del mes (incluida la auditoría) y la ambigüedad."""
    if not sel.get("capa"):
        return None
    d = _d()
    p = sel["periodo"]
    variables = [sel["var"]]
    familia = sel["var"].split("_")[0]
    if familia in ("p", "f"):  # las nueve clases de la misma familia, en el mismo mes
        variables += [f"{familia}_{c}" for c in CLASES if f"{familia}_{c}" != sel["var"]]
    variables += [v for v in SOPORTES + ["invalid_equiv_days"] + AMBIG if v not in variables]
    filas, celda = [], None
    for var in variables:
        c = d["capas"][(p, var)]
        v, celda = rw.valor_en(RAIZ / c["file"], lat, lon)
        if celda is None:
            return {"fuera": True}
        aud = " (auditoría)" if not c["show_as_thematic"] else ""
        filas.append((c["label"] + aud, _fmt(c, v), _periodo(p)))
    return {"fuera": False, "cuadro": f"r{celda[0]}_c{celda[1]}", "filas": filas}


def notas(sel):
    if not sel.get("capa"):
        return
    d = _d()
    c = d["capas"][sel["capa"]]
    st.warning(f"**{d['aviso']}** Cada mes usa sus propias fotos: si comparas meses o años, la diferencia no mide un "
               "cambio real en la ciudad.")
    if sel.get("detalle"):
        st.info("**Modo: Detalle individual 0–6 días equivalentes válidos** (leyenda externa I40 v1.1). Sirve para ver "
                "un mes; para comparar meses vuelve a la escala original 0–31. Los valores no cambian.")
    st.caption(f"**Cómo leerlo:** {_periodo(sel['periodo'])}, con {c['available_UTC_dates']} fechas con fotos. La "
               "probabilidad y la frecuencia van de 0 a 1 y dicen lo que opinó el programa, no el porcentaje real de "
               "árboles o de construcción. Sin color = sin dato; un 0 sí es un valor. Haz clic en un cuadro para ver "
               "su valor, cuántas fotos hubo y qué tan seguro estuvo el programa; si elegiste probabilidad o "
               "frecuencia, también verás los otros tipos de suelo.")
    st.caption(f"Fuente: {ATRIBUCION} Entrega {version()} · uso interno, no publicable.")
