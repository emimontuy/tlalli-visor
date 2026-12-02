"""
Vialidades de la CDMX para el Carto-Visor (entrega "Vialidades ligeras v1" del pipeline).

Solo VISUALIZACIÓN (front). El pipeline entregó un GeoJSON por alcaldía
(data/vialidades/datos/capas/09002.geojson … 09017.geojson).
Para no mandar 175,540 líneas al navegador, la capa solo se activa cuando hay
una alcaldía elegida en el filtro, y se carga ÚNICAMENTE el archivo de esa alcaldía.

Reglas de la entrega que se respetan (ver LEER_PRIMERO.md de la entrega):
  - La alcaldía de cada línea es la declarada por su código de origen (CVEGEO);
    una línea que cruza un límite aparece completa en un solo archivo.
  - Las líneas no están recortadas ni simplificadas; input_m es la longitud del segmento completo.
  - El color usa el TIPOVIAL declarado; no se infiere una "red primaria" por el nombre.
  - SENTIDO es el texto de la fuente, no una restricción de circulación vigente.
"""
from pathlib import Path

import folium
import geopandas as gpd
import streamlit as st

CAPAS = Path(__file__).parent / "data" / "vialidades" / "datos" / "capas"

# Alcaldía como la nombra la capa SSC -> código de 5 caracteres del archivo (texto, con cero inicial)
CODIGO = {
    "AZCAPOTZALCO": "09002", "COYOACAN": "09003", "CUAJIMALPA": "09004",
    "GUSTAVO A MADERO": "09005", "IZTACALCO": "09006", "IZTAPALAPA": "09007",
    "MAGDALENA CONTRERAS": "09008", "MILPA ALTA": "09009", "ALVARO OBREGON": "09010",
    "TLAHUAC": "09011", "TLALPAN": "09012", "XOCHIMILCO": "09013", "BENITO JUAREZ": "09014",
    "CUAUHTEMOC": "09015", "MIGUEL HIDALGO": "09016", "VENUSTIANO CARRANZA": "09017",
}

# Tipos declarados que se dibujan más gruesos y oscuros (solo estilo visual)
TIPOS_DESTACADOS = {"Eje Vial", "Periférico", "Calzada", "Circuito", "Viaducto", "Avenida"}
COLOR_DESTACADO, COLOR_OTRO = "#1f2937", "#9ca3af"


def disponible():
    return CAPAS.exists() and any(CAPAS.glob("09*.geojson"))


def panel(alcaldia):
    """Casilla en el panel lateral. Solo se puede activar con una alcaldía elegida."""
    if not disponible():
        return False
    sin_alcaldia = alcaldia == "Todas"
    activa = st.checkbox(
        "Calles de la alcaldía", False, disabled=sin_alcaldia,
        help="Dibuja las calles de la alcaldía elegida. Para toda la ciudad serían 175,540 tramos, demasiados "
             "para el mapa.")
    if sin_alcaldia:
        st.caption("Para ver las calles, primero elige una alcaldía arriba.")
    return activa and not sin_alcaldia


@st.cache_data(show_spinner="Leyendo vialidades de la alcaldía…")
def cargar(codigo):
    g = gpd.read_file(CAPAS / f"{codigo}.geojson")
    g["km"] = (g["input_m"] / 1000).map("{:,.2f}".format)  # solo formato; input_m no cambia
    g["destacada"] = g["TIPOVIAL"].isin(TIPOS_DESTACADOS)
    for c in ("NOMVIAL", "TIPOVIAL", "SENTIDO"):
        g[c] = g[c].astype("string").fillna("—")
    return g[["NOMVIAL", "TIPOVIAL", "SENTIDO", "km", "destacada", "geometry"]]


def dibujar(m, activa, alcaldia, area_sector=None):
    """Dibuja las vialidades de la alcaldía. Si hay un sector elegido, solo las que pasan por él."""
    if not activa:
        return 0
    g = cargar(CODIGO[alcaldia])
    if area_sector is not None:
        g = g[g.intersects(area_sector)]
    if g.empty:
        return 0
    # Primero las calles comunes y encima las destacadas, para que se lean mejor
    for destacada in (False, True):
        parte = g[g["destacada"] == destacada]
        if parte.empty:
            continue
        folium.GeoJson(
            parte.drop(columns="destacada"),
            name="Vialidades principales (tipo declarado)" if destacada else "Otras vialidades",
            style_function=(lambda f: {"color": COLOR_DESTACADO, "weight": 2.2, "opacity": 0.9}) if destacada
            else (lambda f: {"color": COLOR_OTRO, "weight": 0.8, "opacity": 0.8}),
            highlight_function=lambda f: {"color": "#f59e0b", "weight": 4},
            tooltip=folium.GeoJsonTooltip(["NOMVIAL", "TIPOVIAL", "SENTIDO", "km"],
                                          aliases=["Vialidad", "Tipo (declarado)", "Sentido (fuente)",
                                                   "Km del segmento completo"]),
            smooth_factor=1.5,
        ).add_to(m)
    return len(g)


def nota(n):
    if n:
        st.caption(f"**Calles:** {n:,} tramos de esta alcaldía. Una calle larga puede estar partida en varios "
                   "tramos. El tipo (avenida, eje…) y el sentido son los que trae la fuente, no una clasificación "
                   "oficial actual.")
