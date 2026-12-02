"""
Tareas de revisión de paradas y registros de donación SCALL — entrega vigente (I27).

Solo VISUALIZACIÓN (front). Lee por ID de activo con el lector oficial; no recalcula conteos ni fracciones.

Reglas (CONTRATO_I27 y enmiendas I26):
  - Las tareas son colas de revisión PROPUESTAS: no ranking, prioridad ni recomendación de obra.
  - Las acciones se enumeran desde la tabla entregada (no se escriben a mano); la tabla se filtra por una
    acción ANTES de unirla al mapa (for_map=True).
  - Sectores y alcaldías son particiones distintas: no se suman.
  - Cero (0 registros), null/no aplica y sin cobertura se muestran distintos.
  - SCALL: registros de donación recibidos. QUETZAL y TEOTONGO son sectores del cruce, no cohortes.
    La fecha es la declarada; no acredita instalación ni funcionamiento. Sin puntos ni domicilios.
"""
import folium
import pandas as pd
import streamlit as st
from branca.colormap import linear

import entrega as en

SCALL = "Sistemas donados para captar agua de lluvia (SCALL)"
# Explicación en lenguaje sencillo de cada acción conocida; si llega una nueva, se muestra su nombre tal cual
LECTURA = {
    "revisar_declaracion_y_jerarquia_GTFS": ("Tarea: revisar los datos de la parada",
        "Paradas donde el catálogo no dice si son accesibles para sillas de ruedas (código 0). Lo que toca es "
        "revisar sus datos. Que no se sepa no quiere decir que no sean accesibles."),
    "verificar_condicion_declarada_en_campo": ("Tarea: verificar en campo que sea accesible",
        "Paradas que el catálogo dice que son accesibles (código 1). Lo que toca es ir a confirmarlo en la calle."),
    "inspeccionar_barreras_reportadas": ("Tarea: inspeccionar barreras reportadas",
        "Paradas que el catálogo dice que no son accesibles (código 2). Lo que toca es ir a ver qué lo impide."),
}


def _acciones():
    return en.valores("i22:transporte:sectors_actions", "proposed_action")


def _opciones():
    return {LECTURA.get(a, (a,))[0]: ("transporte", a) for a in _acciones()} | {SCALL: ("scall", None)}


def panel():
    if not en.disponible():
        st.info("Faltan los datos de esta sección en la carpeta data/ (revisa config_visor.json).")
        return {"mapa": None, "particion": "sectors"}
    ops = _opciones()
    st.caption("Paradas que conviene revisar en la calle y sistemas donados para captar agua de lluvia.")
    mapa = st.selectbox("Mapa ", ["Ninguno"] + list(ops), key="rv_mapa",
                        help="Son sugerencias de qué revisar, no una lista de prioridades ni de obras a hacer.")
    particion = st.radio("Ver por", ["sectors", "boroughs"], horizontal=True, key="rv_part",
                         format_func={"sectors": "Sector", "boroughs": "Alcaldía"}.get,
                         help="Son dos formas de dividir la ciudad. Sus números no se suman entre sí.")
    return {"mapa": None if mapa == "Ninguno" else mapa, "particion": particion,
            "origen": ops.get(mapa)}


def coropleta(m, sel, area=None):
    if not sel["mapa"]:
        return
    caso, accion = sel["origen"]
    part = sel["particion"]
    g = en.capa(f"i22:{caso}:{part}:geojson")
    if caso == "transporte":
        t = en.para_mapa(f"i22:transporte:{part}_actions", {"proposed_action": accion})
        g = g[["feature_id", "unit_name", "geometry"]].merge(
            t[["unit_id", "n_candidates", "denominator_all", "share_candidates", "share_state"]],
            left_on="feature_id", right_on="unit_id", how="left")
        g["valor"] = g["share_candidates"]
        g["txt_n"] = g["n_candidates"].map(lambda v: "—" if pd.isna(v) else f"{v:,.0f}")
        g["txt_total"] = g["denominator_all"].map(lambda v: "—" if pd.isna(v) else f"{v:,.0f}")
        g["txt_pct"] = [("no aplica: sin registros en la zona (null, no es cero)" if pd.isna(v) else f"{v * 100:.1f} %")
                        for v in g["valor"]]
        campos, alias = ["unit_name", "txt_n", "txt_total", "txt_pct"], \
            ["Zona", "Paradas con esta tarea", "Paradas registradas en la zona", "Porcentaje"]
        escala = linear.YlOrRd_09.scale(0, 1)
        escala.caption = "% de las paradas de la zona con esta tarea (0 % a 100 %)"
    else:
        g = g[["feature_id", "unit_name", "n_records", "data_state", "geometry"]].copy()
        g["valor"] = g["n_records"].astype(float)
        g["txt_n"] = g["n_records"].map("{:,.0f}".format)
        g["txt_estado"] = g["data_state"].map({"no_records_in_inventory": "0: sin registros en este inventario",
                                               "observed_records": "con registros"}).fillna(g["data_state"])
        campos, alias = ["unit_name", "txt_n", "txt_estado"], ["Zona", "Registros de donación", "Estado"]
        maximo = float(en.capa(f"i22:scall:{part}:geojson")["n_records"].max())
        escala = linear.Blues_09.scale(0, maximo)
        escala.caption = f"Registros de donación SCALL (0 a {maximo:,.0f})"
    g = en.filtrar(g, part, area)
    if g.empty:
        return

    def color(v):
        if v is None:
            return en.COLOR_NULO
        return en.COLOR_CERO if v == 0 else escala(v)
    folium.GeoJson(
        g[campos + ["valor", "geometry"]], name=sel["mapa"],
        style_function=lambda f: {"fillColor": color(f["properties"]["valor"]), "fillOpacity": 0.7,
                                  "color": "#444", "weight": 0.6,
                                  "dashArray": "4 3" if f["properties"]["valor"] is None else None},
        highlight_function=lambda f: {"weight": 2.5, "color": "#111"},
        tooltip=folium.GeoJsonTooltip(campos, aliases=alias),
    ).add_to(m)
    escala.add_to(m)
    en.leyenda_estados(m)


def notas(sel):
    if not sel["mapa"]:
        return
    caso, accion = sel["origen"]
    if caso == "transporte":
        st.caption(f"**Cómo leerlo:** {LECTURA.get(accion, ('', accion))[1]} El color indica qué porcentaje de las "
                   f"paradas de cada zona tiene esta tarea. (Nombre técnico: `{accion}`.)")
        st.caption(f"{en.alcance('i22:transporte:sectors_actions')} Ojo: lo que dice el catálogo nadie lo ha "
                   "confirmado en la calle. No sumes sectores con alcaldías. Uso interno.")
    else:
        a = lambda i: en.afirmacion("scall", i)
        sec = en.capa("i22:scall:sectors:geojson")
        con = sec[sec["n_records"] > 0].sort_values("n_records", ascending=False)
        reparto = ", ".join(f"{n:,.0f} en el sector {u.title()}" for u, n in zip(con["unit_name"], con["n_records"]))
        st.caption(f"**Cómo leerlo:** SCALL son sistemas que captan agua de lluvia para usarla en casa. Hay "
                   f"{en.fmt_n(a('records'))} donaciones registradas ({reparto}). Ojo: que se hayan donado no "
                   "confirma que estén instalados ni funcionando.")
        st.caption(f"Fechas que trae la fuente: {a('date_min')} a {a('date_max')}. {en.fmt_n(a('empty_sectors'))} "
                   "sectores tienen 0 donaciones registradas; eso no quiere decir que ahí no haya sistemas ni que no "
                   "hagan falta. No se muestran domicilios. Uso interno.")
        p = en.tabla("i22:scall:sectors_periods")
        if len(p):
            nombres = dict(zip(sec["feature_id"], sec["unit_name"].str.title()))
            p = p.assign(Sector=p["unit_id"].map(nombres))  # nombre tomado de la capa, sin tocar el ID
            with st.expander("Donaciones por mes"):
                st.dataframe(p.pivot_table(index="period_month", columns="Sector", values="n_records",
                                           aggfunc="sum").rename_axis("Mes declarado"))
                st.caption("Es el mes que trae la fuente; no confirma que el sistema esté instalado o funcione.")
