"""
Acceso del Carto-Visor a la entrega del pipeline (hoy: Cartovisor_Frontend_Reportes_I27_v1).

Sigue CONTRATO_I27.md:
  - Usa el lector entregado (lector_i27.py, copia sin cambios): verifica todos los hashes al cargar,
    resuelve cada activo por su ID y comprueba que no cambie después.
  - Une tablas y capas SOLO con los IDs tal como vienen (unit_id == Feature.id). Nunca json.loads,
    normalización ni concatenación de IDs.
  - Para mapear una tabla usa for_map=True con todos (y solo) los filtros que exige asset.join.filters.
  - La caché lleva la huella del MANIFIESTO (cache_identity): si cambia la entrega, la caché se invalida.
  - Las cifras y textos se leen de los metadatos (afirmaciones del reporte, effective_display), no se
    escriben a mano.
  - La carpeta de la entrega es de solo lectura: nada se escribe ahí.

El filtro por alcaldía/sector del visor se aplica por geometría (punto representativo dentro del área
elegida), no reconstruyendo IDs.
"""
import hashlib
import json
from pathlib import Path

import geopandas as gpd
import pandas as pd
import streamlit as st

from lector_i27 import Delivery

AQUI = Path(__file__).parent
CONFIG = json.loads((AQUI / "config_visor.json").read_text(encoding="utf-8"))
RAIZ = AQUI / CONFIG["entrega_pipeline"]["carpeta"]

# Colores de estados que el contrato pide distinguir
COLOR_CERO = "#f1f5f9"        # 0 registros del inventario (dato observado)
COLOR_NULO = "#9ca3af"        # cociente sin denominador (not_applicable) o sin dato
ESTADOS = [
    (COLOR_CERO, "solid", "0: ningún registro de este inventario (no prueba ausencia del fenómeno)"),
    (COLOR_NULO, "dashed", "No aplica / sin dato (null; no es cero)"),
    ("transparent", "dotted", "Sin color: fuera del área analizada (sin cobertura de este análisis)"),
]


def disponible():
    return (RAIZ / "MANIFIESTO.json").exists() and (RAIZ / "indice_productos_i27.json").exists()


def identidad():
    """Huella del manifiesto: forma parte de todas las claves de caché."""
    return hashlib.sha256((RAIZ / "MANIFIESTO.json").read_bytes()).hexdigest()


@st.cache_resource(show_spinner="Verificando la entrega del pipeline (huellas SHA256)…")
def _entrega(ident):
    return Delivery(RAIZ)


def entrega():
    return _entrega(identidad())


def version():
    return entrega().index["release"]


def aviso_version():
    """Avisa si la entrega en disco no es la que dice config_visor.json."""
    if identidad() != CONFIG["entrega_pipeline"]["manifiesto_sha256"]:
        st.warning("La entrega del pipeline en data/ no coincide con config_visor.json. Revisa su versión y "
                   "su contrato antes de interpretar.")


@st.cache_data(show_spinner=False)
def _capa(ident, asset_id):
    datos = entrega().layer(asset_id)
    return gpd.GeoDataFrame.from_features(datos["features"], crs="EPSG:4326")


def capa(asset_id):
    return _capa(identidad(), asset_id)


@st.cache_data(show_spinner=False)
def _tabla(ident, asset_id, filtros, for_map):
    filas = entrega().table(asset_id, dict(filtros) if filtros else None, for_map=for_map)
    return pd.DataFrame(filas)


def tabla(asset_id, filtros=None, for_map=False):
    clave = tuple(sorted((filtros or {}).items()))
    return _tabla(identidad(), asset_id, clave, for_map)


def para_mapa(asset_id, filtros):
    """Tabla con los filtros que exige su contrato de unión (una fila por unidad)."""
    return tabla(asset_id, filtros, for_map=True)


def valores(asset_id, columna):
    """Valores efectivos de una columna (para enumerar acciones, términos, etc. sin escribirlos a mano)."""
    return sorted(set(tabla(asset_id)[columna]))


@st.cache_data(show_spinner=False)
def _documento(ident, asset_id):
    return json.loads(entrega().asset_path(asset_id).read_text(encoding="utf-8-sig"))


def documento(asset_id):
    return _documento(identidad(), asset_id)


def activo(asset_id):
    return entrega().assets[asset_id]


def alcance(asset_id):
    """Texto vigente (effective_display) del activo."""
    d = activo(asset_id).get("effective_display") or {}
    return d.get("scope", "")


@st.cache_data(show_spinner=False)
def _reporte(ident, caso):
    return entrega().report(caso)


def reporte(caso):
    return _reporte(identidad(), caso)


def afirmacion(caso, ident, campo="value"):
    """Valor de una afirmación rastreable del reporte técnico (no se escribe a mano)."""
    return next(c[campo] for c in reporte(caso)["claims"] if c["id"] == ident)


def fmt_n(v):
    return f"{v:,.0f}" if isinstance(v, (int, float)) else str(v)


def filtrar(g, particion, area):
    """Unidades del área elegida en el visor, por geometría (sin tocar IDs).
    Sectores: su punto representativo cae dentro del área. Alcaldías: la que contiene el área elegida."""
    if area is None or g.empty:
        return g
    if particion == "sectors":
        return g[g.geometry.representative_point().within(area)]
    return g[g.geometry.contains(area.representative_point())]


def leyenda_estados(m, titulo="Estados"):
    import folium
    filas = "".join(f"<div><span style='display:inline-block;width:12px;height:12px;background:{c};"
                    f"border:1.5px {b} #374151;margin-right:6px;vertical-align:middle'></span>{t}</div>"
                    for c, b, t in ESTADOS)
    m.get_root().html.add_child(folium.Element(
        f"<div style='position:fixed;bottom:30px;left:20px;z-index:9999;background:#fff;color:#111;"
        f"padding:8px 10px;border-radius:8px;font-size:12px;max-width:280px;"
        f"box-shadow:0 1px 6px rgba(0,0,0,.2)'><b>{titulo}</b>{filas}</div>"))
