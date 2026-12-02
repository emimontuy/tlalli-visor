"""
CARTO-VISOR en Python
Visor de sectores y cuadrantes de la SSC CDMX 2026. Los datos vienen ya
procesados por el pipeline del equipo (entrega "handoff v1"); este archivo
solo los lee y los muestra (front).
Proyecto académico · Diseño e implementación de innovaciones públicas

CÓMO CORRERLO EN VISUAL STUDIO CODE
1. Las capas del pipeline deben estar en data/seguridad_y_transporte/
   (capas/, entrega/, insumos/), tal como vienen en la entrega.
2. Abre la carpeta en VS Code y abre una terminal (menú Terminal > New Terminal).
3. Instala las librerías (solo la primera vez):
       pip install streamlit geopandas folium streamlit-folium
4. Corre la app:
       streamlit run carto_visor.py
   Se abre sola en el navegador (http://localhost:8501).
   Para apagarla: Ctrl + C en la terminal.

Qué hace:
 - Mapa interactivo con sectores coloreados por zona SSC y cuadrantes.
 - Filtros por alcaldía y sector, con conteos y km².
 - "Auditoría": clic en cualquier lugar del mapa o en un punto del CSV
   -> dice en qué cuadrante, sector y zona SSC cae.
 - Importar un CSV propio (Nombre, Giro, Latitud, Longitud), cruzarlo
   con los cuadrantes y descargar el resultado.
 - Resalta los cuadrantes que el diagnóstico del pipeline marca para revisar
   (alerta geométrica, no de seguridad) y muestra el resumen del diagnóstico.
"""
import hmac
import json
import os
from datetime import datetime
from pathlib import Path

import folium
import geopandas as gpd
import pandas as pd
import streamlit as st
from shapely.geometry import Point
from streamlit_folium import st_folium

import transporte as tr  # capas de transporte del pipeline (paradas, km por unidad)
import vialidades as vi  # vialidades por alcaldía (entrega Vialidades ligeras v1)
import modelos as mo  # asociaciones OLS/GWR (entrega vigente)
import revisiones as rv  # tareas de revisión y SCALL (entrega vigente)
import accesibilidad as acc  # tamaño de letra, contraste, etc.
import paginas  # pestañas Infórmate y Solicita y opina
import entrega as en  # lector de la entrega vigente del pipeline (I27)
import ambiente as amb  # aire PM2.5 mensual, NO2 de enero (I32) y sismo 19S (I33)
import superficie as sup  # temperatura de la superficie y vegetación (I34 rc2 + leyendas v1.1)
import sensibilidad as sen  # sensibilidad ST_QA 2/3/4 K (I36 rc2)
import optico as opt  # vegetación Sentinel-2 2022/2023 (I37 r06, exploratorio)
import lluvia as llu  # lluvia estimada CHIRPS 2022/2023 (I39 n01)
import cobertura_dw as dw  # tipo de cobertura Dynamic World 2022/2023 (I40 r02)
import relieve as dsm  # altura de la superficie DSM Copernicus (I42 r01)
import conteos as cnt  # conteos de seguridad, agua y DENUE por unidad (I44/I46 en I54, corte I58)
import topografia as top  # relieve y pendiente a 300 m (I43 r01)
from cruce import asignar_cuadrante  # cruce exploratorio de puntos (sin sello del pipeline)

# ---------------------------------------------------------------------
# 1. DÓNDE ESTÁN LOS ARCHIVOS
# ---------------------------------------------------------------------
# Entrega del pipeline (handoff v1): GeoJSON en lat/lon, sin modificar
_aqui = Path(__file__).parent
HANDOFF = _aqui / "data" / "seguridad_y_transporte"
GJ_SECTORES = HANDOFF / "capas" / "sectores_diagnostico.geojson"
GJ_CUADRANTES = HANDOFF / "capas" / "cuadrantes_diagnostico.geojson"
RESUMEN_SSC = HANDOFF / "insumos" / "ssc_cross_summary.json"
QA_SSC = HANDOFF / "insumos" / "ssc_cross_qa.json"

# Letra inicial de la clave del cuadrante -> zona SSC (C-1.1.1 = Centro, etc.)
LETRA_ZONA = {"C": "CENTRO", "N": "NORTE", "O": "ORIENTE", "S": "SUR", "P": "PONIENTE"}

ZONA_COLORES = {"CENTRO": "#9F2241", "NORTE": "#2563eb", "ORIENTE": "#d97706",
                "SUR": "#059669", "PONIENTE": "#7c3aed"}


def titulo(x):
    return str(x).title() if pd.notna(x) else "—"


# ---------------------------------------------------------------------
# 2. LEER LAS CAPAS DEL PIPELINE (se lee una sola vez y se guarda en caché)
# ---------------------------------------------------------------------
# El front NO limpia ni repara datos: eso ya lo hizo el pipeline. Aquí solo se
# toman los campos que necesita el visor y se derivan etiquetas para mostrarlos:
#  - alcaldía y nombre del sector: se separan de la clave declarada "ALCALDIA::SECTOR"
#  - zona y clave del sector: salen de la clave del cuadrante (N-1.5.14 -> Norte, N-1.5)
#  - km²: área en m² del pipeline / 1,000,000
@st.cache_data(show_spinner="Leyendo las capas SSC del pipeline…")
def cargar_datos():
    for f in (GJ_SECTORES, GJ_CUADRANTES):
        if not f.exists():
            raise FileNotFoundError(f"No encuentro {f}. Copia la entrega del pipeline en data/seguridad_y_transporte/.")

    cua_raw = gpd.read_file(GJ_CUADRANTES)
    sec_raw = gpd.read_file(GJ_SECTORES)

    cua = gpd.GeoDataFrame({
        "nomenclatura": cua_raw["feature_id"],
        "sector_id": cua_raw["declared_sector_id"],
        "alcaldia": cua_raw["declared_sector_id"].str.split("::").str[0],
        "sector": cua_raw["declared_sector_id"].str.split("::").str[1],
        "zona": cua_raw["feature_id"].str[0].map(LETRA_ZONA),
        "clave_sector": cua_raw["feature_id"].str.extract(r"^([A-Z]-\d+\.\d+)\.")[0],
        "area_km2": (cua_raw["area_m2"] / 1e6).round(3),
        "fuera_pct": cua_raw["fuera_declarado_pct"].round(3),
        "revisar": cua_raw["revisar"].astype(bool),
    }, geometry=cua_raw.geometry, crs=cua_raw.crs)
    cua["revisar_txt"] = cua["revisar"].map({True: "Sí", False: "No"})

    # Datos de cada sector que vienen de sus cuadrantes (todos comparten zona y clave)
    por_sector = cua.groupby("sector_id").agg(zona=("zona", "first"), clave=("clave_sector", "first"))
    sec = gpd.GeoDataFrame({
        "sector_id": sec_raw["feature_id"],
        "alcaldia": sec_raw["feature_id"].str.split("::").str[0],
        "sector": sec_raw["feature_id"].str.split("::").str[1],
        "area_km2": (sec_raw["area_m2"] / 1e6).round(2),
        "n_cuadrantes": sec_raw["cuadrantes_declarados"],
        "cuadrantes_revisar": sec_raw["cuadrantes_revisar"],
    }, geometry=sec_raw.geometry, crs=sec_raw.crs)
    sec = sec.join(por_sector, on="sector_id")

    # Resumen del diagnóstico SSC tal como lo entregó el pipeline
    res = json.loads(RESUMEN_SSC.read_text(encoding="utf-8")) if RESUMEN_SSC.exists() else {}
    qa = json.loads(QA_SSC.read_text(encoding="utf-8")) if QA_SSC.exists() else []
    reporte = {
        "Fuente": "Pipeline del equipo · entrega handoff v1 (uso interno, no publicable)",
        "Sectores / cuadrantes": f"{res.get('sectors', len(sec))} / {res.get('quadrants', len(cua))}",
        "Pares cuadrante–sector con área en común": f"{res.get('intersection_pairs', '—'):,}",
        "Cuadrantes a revisar (≥ 0.1 % fuera de su sector)": res.get("quadrants_to_review", int(cua["revisar"].sum())),
        "Máximo fuera de su sector": f"{res.get('max_fraction_outside_declared', 0) * 100:.2f} %",
        "Controles técnicos del pipeline": (f"{sum(c.get('ok', False) for c in qa)} de {len(qa)} aprobados"
                                            if qa else "—"),
    }
    return sec, cua, reporte


# ---------------------------------------------------------------------
# 3. PUNTOS IMPORTADOS (CSV DEL USUARIO)
# ---------------------------------------------------------------------
COLOR_PUNTO = {"CSV importado": "#f59e0b"}


def ficha_html(nombre, extra, r):
    if pd.isna(r["sector"]):
        return f"**{nombre}**  \n{extra}  \n_Este punto queda fuera de los sectores de la policía (SSC)._"
    cuad = r["nomenclatura"] if pd.notna(r["nomenclatura"]) else "sin cuadrante asignado"
    nota = f"  \n_Ubicación calculada por el visor (aproximada): {r['cruce']}._" if "cruce" in r else ""
    color = ZONA_COLORES.get(r["zona"], "#888")
    return (f"**{nombre}**  \n{extra}\n\n"
            f"<span style='background:{color};color:#fff;padding:2px 8px;border-radius:10px;"
            f"font-size:12px'>Zona {titulo(r['zona'])}</span>\n\n"
            f"**Cuadrante de policía:** {cuad}  \n**Sector de policía:** {titulo(r['sector'])}  \n"
            f"**Alcaldía:** {titulo(r['alcaldia'])}{nota}")


# ---------------------------------------------------------------------
# 4. INTERFAZ
# ---------------------------------------------------------------------
st.set_page_config(page_title="Carto-Visor", layout="wide")

# ---- Contraseña del equipo (solo cuando se comparte con publicar.sh) ----
# publicar.sh define CARTOVISOR_CLAVE; si el visor se abre normal (streamlit run), no pide nada.
_CLAVE = os.environ.get("CARTOVISOR_CLAVE")
if _CLAVE and not st.session_state.get("acceso_equipo"):
    st.title("Carto-Visor")
    st.caption("Proyecto académico · uso interno del equipo · datos no publicables")
    _intento = st.text_input("Contraseña del equipo", type="password")
    if _intento and hmac.compare_digest(_intento, _CLAVE):
        st.session_state["acceso_equipo"] = True
        st.rerun()
    if _intento:
        st.error("Contraseña incorrecta.")
    st.stop()
st.markdown("""<style>
  h1 {color:#9F2241;} .block-container {padding-top:1.5rem;}
</style>""", unsafe_allow_html=True)
st.title("Carto-Visor")
en.aviso_version()
amb.aviso_version()
sup.aviso_version()
sen.aviso_version()
opt.aviso_version()
llu.aviso_version()
dw.aviso_version()
dsm.aviso_version()
top.aviso_version()
cnt.aviso_version()
st.caption("Mapa de la Ciudad de México con datos de seguridad, transporte, clima y terreno · proyecto académico "
           "del Tec · uso interno, no publicable")

try:
    sectores, cuadrantes, reporte = cargar_datos()
except FileNotFoundError as e:
    st.error(str(e))
    st.stop()

# ---- Panel izquierdo (como el HUD de RadarMX) ----
with st.sidebar:
    acc.panel()
    st.markdown("**1 · ¿Qué zona quieres ver?**")
    with st.expander("Zona y división de la policía", expanded=True):
        st.caption("La policía (SSC) divide la ciudad en sectores y estos en cuadrantes. Elige una alcaldía o un "
                   "sector para acercar el mapa.")
        ver_sec = st.checkbox("Sectores", True)
        ver_cua = st.checkbox("Cuadrantes", True)
        ver_rev = st.checkbox("Resaltar cuadrantes a revisar", True,
                              help="Cuadrantes cuyo dibujo se sale un poco (0.1 % o más) de su sector. Es solo un "
                                   "detalle del mapa para revisar; no tiene que ver con delitos ni con la policía.")
        alcaldias = sorted(sectores["alcaldia"].unique())
        alcaldia = st.selectbox("Alcaldía", ["Todas"] + alcaldias,
                                format_func=lambda a: "Todas las alcaldías" if a == "Todas" else titulo(a))
        sec_opc = sectores if alcaldia == "Todas" else sectores[sectores["alcaldia"] == alcaldia]
        sec_opc = sec_opc.sort_values("clave")
        etiquetas = dict(zip(sec_opc["sector"], sec_opc["clave"] + " · " + sec_opc["sector"].str.title()))
        sector = st.selectbox("Sector policial", ["Todos"] + list(sec_opc["sector"]),
                              format_func=lambda s: f"Todos los sectores ({len(sec_opc)})" if s == "Todos" else etiquetas[s])
    st.markdown("**2 · Ciudad: seguridad, transporte y servicios**")
    with st.expander("Robos, encharcamientos y negocios por zona"):
        sel_cnt = cnt.panel()
    with st.expander("Transporte público y calles"):
        sel_tr = tr.panel()
        ver_vial = vi.panel(alcaldia)
    with st.expander("Paradas por revisar y captación de lluvia"):
        sel_rv = rv.panel()
    with st.expander("¿Por qué unas zonas tienen más paradas? (análisis)"):
        sel_mo = mo.panel()
    st.markdown("**3 · Ambiente: aire, calor, verde y lluvia**")
    with st.expander("Contaminación del aire y sismo de 2017"):
        sel_amb = amb.panel()
    with st.expander("Calor del suelo y vegetación (2025)"):
        sel_sup = sup.panel()
    with st.expander("Calor del suelo: ¿cambia con otro filtro? (2025)"):
        sel_sen = sen.panel()
    with st.expander("Áreas verdes vistas por satélite (2022 y 2023)"):
        sel_opt = opt.panel()
    with st.expander("¿Qué cubre el suelo? Árboles, pasto, construcción… (2022 y 2023)"):
        sel_dw = dw.panel()
    with st.expander("Lluvia (2022 y 2023)"):
        sel_llu = llu.panel()
    st.markdown("**4 · Terreno: altura y cerros**")
    with st.expander("Altura del terreno con edificios y árboles"):
        sel_dsm = dsm.panel()
    with st.expander("Cerros y pendientes (cuadros de 300 m)"):
        sel_top = top.panel()
    st.markdown("**5 · Tus datos**")
    with st.expander("Sube tus propios puntos (CSV)"):
        archivo = st.file_uploader("Archivo CSV con columnas: Nombre, Giro, Latitud, Longitud", type="csv",
                                   help="Cada fila es un lugar. El visor te dice en qué sector y cuadrante cae.")
    with st.expander("Datos técnicos de la fuente (para el equipo)"):
        for k, v in reporte.items():
            st.write(f"**{k}:** {v}")

# ---- Filtros ----
sec_f = sectores if sector == "Todos" and alcaldia == "Todas" else (
    sectores[sectores["sector"] == sector] if sector != "Todos" else sectores[sectores["alcaldia"] == alcaldia])
cua_f = cuadrantes[cuadrantes["sector"].isin(sec_f["sector"])]

# ---- Puntos: solo los del CSV importado ----
puntos = pd.DataFrame(columns=["tipo", "nombre", "giro", "lat", "lon"])
if archivo is not None:
    u = pd.read_csv(archivo)
    u.columns = [c.strip().lower() for c in u.columns]
    u = pd.DataFrame({"tipo": "CSV importado", "nombre": u["nombre"], "giro": u.get("giro", ""),
                      "lat": pd.to_numeric(u["latitud"], errors="coerce"),
                      "lon": pd.to_numeric(u["longitud"], errors="coerce")}).dropna(subset=["lat", "lon"])
    puntos = u.reset_index(drop=True)
cruce = asignar_cuadrante(puntos, sectores, cuadrantes) if len(puntos) else puntos

# ---- Pestañas (arquitectura por intención del usuario: consulta · infórmate · solicita) ----
tab_mapa, tab_info, tab_opina = st.tabs(["Consulta el mapa", "Infórmate", "Solicita y opina"])
with tab_mapa:
    st.markdown("**Hola.** Así se usa: **1)** en el panel de la izquierda elige una zona; **2)** abre un tema y "
                "prende un mapa; **3)** haz clic en el mapa para ver los datos de ese punto aquí a la derecha. "
                "¿Primera vez? Hay una visita guiada en **Infórmate**.")
    col_mapa, col_ficha = st.columns([2.2, 1])
    with col_mapa:
        st.markdown(f"Estás viendo **{len(sec_f)}** sectores · **{len(cua_f)}** cuadrantes · "
                    f"**{sec_f['area_km2'].sum():.1f}** km²")

        b = sec_f.total_bounds
        m = folium.Map(tiles=None, control_scale=True, prefer_canvas=True)  # canvas: más fluido con muchas líneas
        folium.TileLayer("Esri.WorldGrayCanvas", name="Claro").add_to(m)
        folium.TileLayer("OpenStreetMap", name="Calles").add_to(m)

        # Filtro espacial para las capas de transporte (misma área que sectores/cuadrantes)
        area = None if (sector == "Todos" and alcaldia == "Todas") else sec_f.union_all()
        # Un solo mapa de colores a la vez; si se eligen varios, gana el de la sección más abajo
        fuentes = [("tr", sel_tr["coropleta"]), ("mo", sel_mo["mapa"]), ("rv", sel_rv["mapa"]),
                   ("sismo", amb.BANDAS.get(sel_amb["sismo"])), ("no2", "NO₂ satelital (enero 2025)" if sel_amb["no2"] else None),
                   ("sup", sup.NOMBRE.get(sel_sup["capa"])), ("sen", sen.nombre_mapa(sel_sen)),
                   ("opt", opt.nombre_mapa(sel_opt)), ("dw", dw.nombre_mapa(sel_dw)),
                   ("llu", llu.nombre_mapa(sel_llu)), ("dsm", dsm.nombre_mapa(sel_dsm)),
                   ("top", top.nombre_mapa(sel_top)), ("cnt", cnt.nombre_mapa(sel_cnt))]
        elegidos = [(k, x) for k, x in fuentes if x]
        if len(elegidos) > 1:
            st.warning(f"Prendiste {len(elegidos)} mapas de colores, pero solo cabe uno a la vez: solo se muestra "
                       f"«{elegidos[-1][1]}». Apaga los demás para ver el que quieras.")
            gana = elegidos[-1][0]
            sel_tr = sel_tr if gana == "tr" else {**sel_tr, "coropleta": None}
            sel_mo = sel_mo if gana == "mo" else {**sel_mo, "mapa": None}
            sel_rv = sel_rv if gana == "rv" else {**sel_rv, "mapa": None}
            sel_amb = {**sel_amb, "sismo": sel_amb["sismo"] if gana == "sismo" else None,
                       "no2": sel_amb["no2"] and gana == "no2"}
            sel_sup = sel_sup if gana == "sup" else {**sel_sup, "capa": None}
            sel_sen = sel_sen if gana == "sen" else {**sel_sen, "capa": None}
            sel_opt = sel_opt if gana == "opt" else {**sel_opt, "capa": None}
            sel_llu = sel_llu if gana == "llu" else {**sel_llu, "capa": None}
            sel_dw = sel_dw if gana == "dw" else {**sel_dw, "capa": None}
            sel_dsm = sel_dsm if gana == "dsm" else {**sel_dsm, "capa": None}
            sel_top = sel_top if gana == "top" else {**sel_top, "capa": None}
            sel_cnt = sel_cnt if gana == "cnt" else {**sel_cnt, "capa": None}
        hay_color = bool(elegidos)
        # Capas del pipeline: filtradas por la geometría del área elegida, sin reconstruir IDs
        tr.coropleta(m, sel_tr, area)  # va debajo de sectores y cuadrantes
        tr.soporte(m, sel_tr, area)
        mo.coropleta(m, sel_mo, area)
        rv.coropleta(m, sel_rv, area)
        amb.sismo(m, sel_amb)  # ráster regional, debajo de los contornos
        sup.dibujar(m, sel_sup)  # ráster de superficie (I34), contorno y puntos consultables
        sen.dibujar(m, sel_sen)  # sensibilidad ST_QA (I36)
        opt.dibujar(m, sel_opt)  # vegetación Sentinel-2 (I37)
        dw.dibujar(m, sel_dw)  # cobertura Dynamic World (I40)
        llu.dibujar(m, sel_llu)  # lluvia CHIRPS (I39)
        dsm.dibujar(m, sel_dsm)  # altura de la superficie (I42)
        top.dibujar(m, sel_top)  # relieve y pendiente a 300 m (I43)
        cnt.dibujar(m, sel_cnt)  # conteos por AGEB/alcaldía (I44/I46)
        amb.no2(m, sel_amb)  # cuadros de NO₂ de enero

        if ver_sec:
            folium.GeoJson(
                sec_f, name="Sectores",
                style_function=lambda f: {"fillColor": ZONA_COLORES.get(f["properties"]["zona"], "#888"),
                                          "color": ZONA_COLORES.get(f["properties"]["zona"], "#888"),
                                          "weight": 2,
                                          "fillOpacity": 0 if hay_color else 0.18},
                tooltip=folium.GeoJsonTooltip(["clave", "sector", "alcaldia", "n_cuadrantes", "area_km2"],
                                              aliases=["Clave", "Sector", "Alcaldía", "Cuadrantes", "km²"]),
            ).add_to(m)
        if ver_cua:
            folium.GeoJson(
                cua_f, name="Cuadrantes",
                style_function=lambda f: {"color": ZONA_COLORES.get(f["properties"]["zona"], "#888"),
                                          "weight": 0.8, "fillOpacity": 0},
                highlight_function=lambda f: {"fillColor": "#2C1619", "fillOpacity": 0.4, "weight": 2},
                tooltip=folium.GeoJsonTooltip(["nomenclatura", "sector", "area_km2", "fuera_pct", "revisar_txt"],
                                              aliases=["Cuadrante", "Sector", "km²", "% fuera de su sector",
                                                       "Revisar (geométrico)"]),
            ).add_to(m)
        if ver_rev and cua_f["revisar"].any():
            folium.GeoJson(
                cua_f[cua_f["revisar"]], name="Cuadrantes a revisar",
                style_function=lambda f: {"color": "#dc2626", "weight": 3, "dashArray": "6 4",
                                          "fillColor": "#dc2626", "fillOpacity": 0.15},
                tooltip=folium.GeoJsonTooltip(["nomenclatura", "sector", "fuera_pct"],
                                              aliases=["Cuadrante a revisar", "Sector declarado",
                                                       "% fuera de su sector"]),
            ).add_to(m)
        n_vial = vi.dibujar(m, ver_vial, alcaldia, sec_f.union_all() if sector != "Todos" else None)
        tr.trazos(m, sel_tr, area)   # líneas de transporte, encima de las vialidades
        tr.paradas(m, sel_tr, area)  # puntos, hasta arriba
        amb.estaciones(m, sel_amb)

        for _, p in cruce.iterrows():
            folium.CircleMarker([p["lat"], p["lon"]], radius=7, color="#fff", weight=2,
                                fill=True, fill_color=COLOR_PUNTO.get(p["tipo"], "#888"), fill_opacity=1,
                                tooltip=p["nombre"]).add_to(m)

        leyenda = "".join(f"<div><span style='display:inline-block;width:10px;height:10px;"
                          f"background:{c};border-radius:2px;margin-right:6px'></span>{z.title()}</div>"
                          for z, c in ZONA_COLORES.items())
        m.get_root().html.add_child(folium.Element(
            f"<div style='position:fixed;bottom:30px;right:20px;z-index:9999;background:#fff;"
            f"padding:8px 10px;border-radius:8px;font-size:12px;color:#111;box-shadow:0 1px 6px rgba(0,0,0,.2)'>"
            f"<b>Zona SSC</b>{leyenda}"
            f"<div style='margin-top:4px'><span style='display:inline-block;width:10px;height:10px;"
            f"border:2px dashed #dc2626;margin-right:6px'></span>Cuadrante a revisar</div></div>"))
        folium.LayerControl(collapsed=True).add_to(m)
        m.fit_bounds(amb.encuadre(sel_amb) or sup.encuadre(sel_sup) or sen.encuadre(sel_sen) or opt.encuadre(sel_opt)
                     or llu.encuadre(sel_llu) or dw.encuadre(sel_dw)
                     or dsm.encuadre(sel_dsm) or top.encuadre(sel_top)
                     or [[b[1], b[0]], [b[3], b[2]]])

        salida = st_folium(m, height=620, use_container_width=True,
                           returned_objects=["last_clicked", "last_object_clicked"])
        tr.notas(sel_tr)
        vi.nota(n_vial)
        mo.notas(sel_mo, len(sec_f))
        rv.notas(sel_rv)
        amb.notas(sel_amb)
        sup.notas(sel_sup)
        sen.notas(sel_sen)
        opt.notas(sel_opt)
        dw.notas(sel_dw)
        llu.notas(sel_llu)
        dsm.notas(sel_dsm)
        top.notas(sel_top)
        cnt.notas(sel_cnt)

    # ---- Auditoría ----
    with col_ficha:
        st.subheader("¿Qué hay en este punto?")
        clic = (salida or {}).get("last_object_clicked") or (salida or {}).get("last_clicked")
        if clic:
            lat, lon = clic["lat"], clic["lng"]
            cerca = cruce[(abs(cruce["lat"] - lat) < 1e-4) & (abs(cruce["lon"] - lon) < 1e-4)] if len(cruce) else cruce
            if len(cerca):
                r = cerca.iloc[0]
                st.markdown(ficha_html(r["nombre"], f"{r['tipo']} · {r['giro']}", r), unsafe_allow_html=True)
            else:
                r = asignar_cuadrante(pd.DataFrame({"lat": [lat], "lon": [lon]}), sectores, cuadrantes).iloc[0]
                st.markdown(ficha_html(f"Punto {lat:.5f}, {lon:.5f}", "Clic en el mapa", r), unsafe_allow_html=True)
            for nombre_c, res in (("Sismo de 2017 aquí", amb.consulta(lat, lon, sel_amb)),
                                  ("Calor del suelo y vegetación aquí (mar–may 2025)", sup.consulta(lat, lon, sel_sup)),
                                  (f"Calor del suelo con filtro de {sel_sen['k']} K aquí", sen.consulta(lat, lon, sel_sen)),
                                  (f"Áreas verdes por satélite aquí ({sel_opt['anio']})", opt.consulta(lat, lon, sel_opt)),
                                  ("Qué cubre el suelo aquí", dw.consulta(lat, lon, sel_dw)),
                                  (f"Lluvia aquí ({sel_llu['anio']})", llu.consulta(lat, lon, sel_llu)),
                                  ("Altura del terreno aquí", dsm.consulta(lat, lon, sel_dsm)),
                                  ("Cerros y pendientes aquí", top.consulta(lat, lon, sel_top)),
                                  ("Conteos en esta zona", cnt.consulta(lat, lon, sel_cnt))):
                if res:
                    st.markdown(f"**{nombre_c}**" + (f" · {'unidad' if nombre_c.startswith('Conteos') else 'cuadro'} {res['cuadro']}"
                                                          if res.get("cuadro") else ""))
                    if res["fuera"]:
                        st.caption("Este mapa no cubre el punto donde hiciste clic.")
                    else:
                        st.markdown("\n".join(f"- {nombre}: **{valor}**" + (f" · {unidad}" if unidad else "")
                                               for nombre, valor, unidad in res["filas"]))
        else:
            st.info("Haz clic en cualquier punto del mapa y aquí verás en qué sector y cuadrante de la policía cae, "
                    "y los datos de los mapas que tengas prendidos.")

        if len(cruce):
            st.subheader("Puntos y su cuadrante")
            st.caption("Ubicación calculada por el visor (aproximada). Si un punto cae justo en la línea entre dos "
                       "cuadrantes, se marca como dudoso y se listan los dos.")
            tabla = pd.DataFrame({"Nombre": cruce["nombre"],
                                  "Cuadrante": cruce["nomenclatura"].fillna("—"),
                                  "Sector": cruce["sector"].map(lambda x: titulo(x) if isinstance(x, str) else "—"),
                                  "Dónde cayó": cruce["cruce"]})
            st.dataframe(tabla, hide_index=True, use_container_width=True)
            st.download_button("Descargar tus puntos con su cuadrante (CSV)",
                               cruce.to_csv(index=False).encode("utf-8-sig"),
                               "cruce_cuadrantes_ssc.csv", "text/csv")

    # ---- Resumen en texto (lectura rápida o lector de pantalla) ----
    capas = [n for n, on in [("Sectores", ver_sec), ("Cuadrantes", ver_cua), ("Paradas", sel_tr["paradas"]),
                             ("Rutas de transporte", sel_tr["trazos"]), ("Área usada para los cálculos",
                             sel_tr.get("soporte")),
                             (f"Estaciones PM2.5 ({amb._nombre_mes(sel_amb['mes'])})" if sel_amb["mes"] else "",
                              sel_amb["aire"]),
                             ("Cuadros con dato de superficie (I34)", sel_sup["puntos"])] if on]
    mapas = [x for _, x in elegidos]
    resumen = "\n".join([
        f"Carto-Visor · resumen del {datetime.now():%d/%m/%Y %H:%M}",
        f"Zona: {'todas las alcaldías' if alcaldia == 'Todas' else titulo(alcaldia)}"
        + ('' if sector == 'Todos' else f" · sector {titulo(sector)}"),
        f"{len(sec_f)} sectores · {len(cua_f)} cuadrantes · {sec_f['area_km2'].sum():.1f} km²",
        "Capas: " + (", ".join(capas) or "ninguna"),
        "Mapa de colores: " + (mapas[-1] if mapas else "ninguno"),
        "Uso interno, no publicable. Proyecto académico.",
    ])
    st.download_button("Descargar un resumen en texto de lo que ves", resumen.encode("utf-8"),
                       "resumen_cartovisor.txt", "text/plain",
                       help="Para leerlo rápido o con un lector de pantalla.")
    st.divider()
    paginas.te_sirvio()

with tab_info:
    paginas.informate()
with tab_opina:
    paginas.opina()

# Cómo correr el visor (en la terminal):
# cd ~/Desktop/Diseño_implementacion/Cartovisor
# source .venv/bin/activate
# streamlit run carto_visor.py
