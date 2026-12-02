"""
Capas de transporte del Carto-Visor.

Solo VISUALIZACIÓN (front): lee y dibuja; no recalcula indicadores.

Fuentes (CONTRATO_I27 y decisiones de Ricky):
  - Paradas, indicadores por sector/alcaldía y soporte analítico → entrega I27 (activos i22:transporte:*),
    vía entrega.py y el lector oficial.
  - Geometría de los trazos GTFS → handoff v1 (entrega separada, se conserva). No se mezclan sus km con
    los indicadores de la entrega vigente.

Reglas:
  - Cifras (registros, asignados, exteriores) se leen de las afirmaciones del reporte técnico.
  - Los exteriores pertenecen al soporte analítico; se muestran en gris, no se ocultan.
  - Categoría desconocida (código 0) = la fuente no la documenta; no es "inaccesible".
  - Sectores y alcaldías no se suman entre sí.
  - El soporte analítico es el área usada para el cálculo; no es cobertura del transporte.
"""
import html
from pathlib import Path

import folium
import geopandas as gpd
import streamlit as st
from branca.colormap import linear
from folium.plugins import FastMarkerCluster

import entrega as en

TRAZOS = Path(__file__).parent / "data" / "seguridad_y_transporte" / "capas" / "trazos_gtfs.geojson"
SIMPLIFICAR_M = en.CONFIG["presentacion"]["simplificacion_trazos_m"]
CRS_METRICO = en.CONFIG["presentacion"]["crs_metrico_para_simplificar"]

# opción -> (partición, campo, divisor, etiqueta, formato)
COROPLETAS = {
    "Paradas de transporte por sector": ("sectors", "n_records", 1, "Paradas registradas", "{:,.0f}"),
    "Paradas de transporte por alcaldía": ("boroughs", "n_records", 1, "Paradas registradas", "{:,.0f}"),
    "Km de calles por sector": ("sectors", "road_inventory_m", 1000, "Km de calles", "{:,.1f}"),
    "Km de calles por alcaldía": ("boroughs", "road_inventory_m", 1000, "Km de calles", "{:,.1f}"),
    "Km de rutas de transporte por sector": ("sectors", "trace_inventory_m", 1000, "Km de rutas de transporte", "{:,.1f}"),
    "Km de rutas de transporte por alcaldía": ("boroughs", "trace_inventory_m", 1000, "Km de rutas de transporte", "{:,.1f}"),
}
CATEGORIA = {"unknown": "no se sabe (código 0): la fuente no lo dice; no quiere decir que no sea accesible",
             "boarding_possible": "la fuente dice que sí es accesible (código 1)",
             "boarding_not_possible": "la fuente dice que no es accesible (código 2)"}
COLOR_DENTRO, COLOR_FUERA, COLOR_TRAZO, COLOR_SOPORTE = "#0284c7", "#6b7280", "#db2777", "#0f766e"


def _cifras():
    a = lambda i: en.afirmacion("transporte", i)
    return a("records"), a("sectors_assigned"), a("sectors_unassigned")


def panel():
    if not en.disponible():
        st.info("Faltan los datos de esta sección en la carpeta data/ (revisa config_visor.json).")
        return {"coropleta": None, "paradas": False, "trazos": False, "soporte": False}
    total, dentro, fuera = _cifras()
    st.caption("Dónde hay paradas y rutas de transporte público, y cuántos kilómetros de calles hay en cada zona.")
    opcion = st.selectbox("Mapa de colores", ["Ninguno"] + list(COROPLETAS),
                          help="Pinta cada sector o alcaldía según el dato que elijas. Solo uno a la vez.")
    paradas = st.checkbox("Paradas de transporte", False,
                          help=f"Las {en.fmt_n(total)} paradas del catálogo oficial de transporte (GTFS). Al alejar el "
                               f"mapa se agrupan en círculos con el número de paradas. Las grises ({en.fmt_n(fuera)}) "
                               "quedan fuera de la zona que se usó para los cálculos; se muestran pero no se cuentan.")
    trazos = st.checkbox("Trazos de las rutas", False,
                         help="El camino que recorre cada ruta según el catálogo. Una línea no siempre es una ruta "
                              "distinta, y que aparezca no prueba que hoy siga funcionando.")
    soporte = st.checkbox("Área que se usó para los cálculos", False,
                          help="La parte de la ciudad que entró en las cuentas y los análisis. Sirve para entender por "
                               "qué algunos puntos no se cuentan. No es la zona a donde llega el transporte.")
    return {"coropleta": None if opcion == "Ninguno" else opcion, "paradas": paradas,
            "trazos": trazos, "soporte": soporte}


def _en_area(g, area):
    if area is None:
        return g
    if g.geom_type.isin(["Point", "MultiPoint"]).all():
        return g[g.within(area)]
    return g[g.intersects(area)]


def coropleta(m, sel, area=None):
    """Mapa de colores. Escala con toda la ciudad para que no cambie al filtrar; 0 y null se distinguen."""
    if not sel["coropleta"]:
        return
    part, campo, div, etiqueta, fmt = COROPLETAS[sel["coropleta"]]
    g = en.capa(f"i22:transporte:{part}:geojson")[["feature_id", "unit_name", campo, "geometry"]].copy()
    g["valor"] = g[campo] / div
    escala = linear.YlOrRd_09.scale(0, float(g["valor"].max()))
    escala.caption = f"{sel['coropleta']} (0 a {fmt.format(g['valor'].max())})"
    g = en.filtrar(g, part, area)
    if g.empty:
        return
    g["valor_txt"] = g["valor"].map(lambda v: "sin dato (null)" if v != v else fmt.format(v))

    def color(v):
        if v is None:
            return en.COLOR_NULO
        return en.COLOR_CERO if v == 0 else escala(v)
    folium.GeoJson(
        g[["unit_name", "valor", "valor_txt", "geometry"]], name=sel["coropleta"],
        style_function=lambda f: {"fillColor": color(f["properties"]["valor"]), "fillOpacity": 0.65,
                                  "color": "#444", "weight": 0.6},
        highlight_function=lambda f: {"weight": 2.5, "color": "#111"},
        tooltip=folium.GeoJsonTooltip(["unit_name", "valor_txt"], aliases=["Zona", etiqueta]),
    ).add_to(m)
    escala.add_to(m)
    en.leyenda_estados(m)


def soporte(m, sel, area=None):
    if not sel.get("soporte"):
        return
    g = en.filtrar(en.capa("i22:transporte:support_sectors:geojson"), "sectors", area)
    if g.empty:
        return
    folium.GeoJson(
        g, name="Área usada para los cálculos",
        style_function=lambda f: {"color": COLOR_SOPORTE, "weight": 1.5, "dashArray": "4 3",
                                  "fillColor": COLOR_SOPORTE, "fillOpacity": 0.12},
        tooltip="Área usada para los cálculos (soporte analítico). No es cobertura del transporte.",
    ).add_to(m)


@st.cache_data(show_spinner=False)
def _trazos_para_dibujar(metros):
    """Simplificación SOLO para dibujar, en metros (CRS métrico) y de vuelta a lat/lon. El archivo no cambia."""
    t = gpd.read_file(TRAZOS)
    t = t[["shape_id", "input_m", "sectores_assigned_m", "coincident_record", "geometry"]].copy()
    t["km_total"] = (t["input_m"] / 1000).map("{:,.1f}".format)
    t["km_sectores"] = (t["sectores_assigned_m"] / 1000).map("{:,.1f}".format)
    t["repetido"] = t["coincident_record"].map({True: "Sí", False: "No"})
    metrico = t.to_crs(CRS_METRICO)
    metrico["geometry"] = metrico.geometry.simplify(metros, preserve_topology=True)
    t = metrico.to_crs(t.crs)
    return t[["shape_id", "km_total", "km_sectores", "repetido", "geometry"]]


def trazos(m, sel, area=None):
    if not sel["trazos"] or not TRAZOS.exists():
        return
    t = _en_area(_trazos_para_dibujar(SIMPLIFICAR_M), area)
    if t.empty:
        return
    folium.GeoJson(
        t, name=f"Trazos GTFS ({len(t):,})",
        style_function=lambda f: {"color": COLOR_TRAZO, "weight": 1.5, "opacity": 0.55},
        highlight_function=lambda f: {"weight": 4, "opacity": 1},
        tooltip=folium.GeoJsonTooltip(["shape_id", "km_total", "km_sectores", "repetido"],
                                      aliases=["Trazo (shape_id)", "Km del trazo completo",
                                               "Km dentro de sectores SSC", "Geometría repetida en otro trazo"]),
    ).add_to(m)


@st.cache_data(show_spinner=False)
def _paradas(ident):
    p = en.capa("i22:transporte:stops:geojson")
    estado = en.tabla("i22:transporte:sectors_assignments").set_index("feature_id")["status"]
    return p.assign(status=p["feature_id"].map(estado))  # unión por el ID tal cual


def paradas(m, sel, area=None):
    if not sel["paradas"]:
        return
    g = _en_area(_paradas(en.identidad()), area)
    if g.empty:
        return
    datos = []
    for nombre, cat, estado, grupo, geom in zip(g["record_label"], g["category"], g["status"],
                                                g["coordinate_group_size"], g.geometry):
        texto = (f"<b>{html.escape(str(nombre))}</b><br>Accesibilidad declarada en GTFS: "
                 f"{CATEGORIA.get(cat, cat)}<br><i>(etiqueta del catálogo, no verificada en campo)</i>")
        if grupo and grupo > 1:
            texto += f"<br>Comparte coordenadas con otros {grupo - 1} registro(s); no se eliminan"
        fuera = estado != "assigned"
        if fuera:
            texto += "<br><i>Fuera del área usada para los cálculos</i>"
        datos.append([geom.y, geom.x, texto, COLOR_FUERA if fuera else COLOR_DENTRO])
    js = """function (row) {
        var mk = L.circleMarker(new L.LatLng(row[0], row[1]),
            {radius: 5, color: '#fff', weight: 1, fillColor: row[3], fillOpacity: 0.9});
        mk.bindTooltip(row[2]);
        return mk;
    }"""
    FastMarkerCluster(datos, callback=js, name=f"Paradas GTFS ({len(datos):,})").add_to(m)


def notas(sel):
    c = sel["coropleta"] or ""
    if "Paradas" in c or sel["paradas"]:
        total, dentro, fuera = _cifras()
        st.caption(f"**Paradas:** {en.fmt_n(total)} en el catálogo de transporte; {en.fmt_n(dentro)} dentro de la "
                   f"zona de cálculo y {en.fmt_n(fuera)} fuera (en gris). Ojo: cuentan paradas registradas, no "
                   "pasajeros ni viajes, y no garantizan que el servicio funcione hoy.")
    if "Km" in c:
        st.caption("**Kilómetros:** cuánta calle o cuánta ruta hay dentro de la zona de cálculo. Si dos rutas pasan "
                   "por la misma calle, esa calle se cuenta dos veces; no mide qué tan seguido pasa el transporte ni "
                   "cuánta gente lo usa. No sumes sectores con alcaldías.")
    if sel.get("trazos"):
        st.caption("**Trazos:** el camino de cada ruta según el catálogo. Una línea no siempre es una ruta distinta "
                   f"y no prueba que hoy funcione. Se dibujan un poco simplificados ({SIMPLIFICAR_M} m).")
    if sel.get("soporte"):
        st.caption("**Área de cálculo:** la parte de cada sector que entró en las cuentas; puede ser más chica que "
                   "el sector. No es la zona a donde llega el transporte.")
    if c or sel["paradas"] or sel.get("trazos") or sel.get("soporte"):
        st.caption(f"Fuente: catálogo de transporte (GTFS) procesado por el equipo · entrega {en.version()} · uso "
                   "interno, no publicable · la fecha es la del procesamiento, no la de vigencia del servicio.")
