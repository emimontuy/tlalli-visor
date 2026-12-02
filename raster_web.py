"""
Ayudante para dibujar GeoTIFF de las entregas en el mapa web (Folium/Leaflet) sin cambiar sus valores.

Qué hace y qué NO hace:
  - Lee el GeoTIFF con su CRS y su transformación afín (rasterio). No usa los PNG de presentación,
    porque las entregas advierten que no son un cuadrilátero Web Mercator.
  - Reproyecta a EPSG:3857 (Web Mercator, el del mapa base) con vecino más cercano: cada píxel de
    salida toma el valor de UNA celda original; no se promedia ni se interpola entre celdas.
  - NoData sigue siendo NoData (transparente o gris), nunca se vuelve cero.
  - Los colores salen de la leyenda de la entrega (paleta y rango); fuera del rango solo se satura el
    color, el número del TIFF no cambia.
  - La consulta de un punto lee la celda ORIGINAL (sin reproyectar) que contiene ese punto.
"""
import numpy as np
import rasterio
from branca.colormap import LinearColormap
from rasterio.io import MemoryFile
from rasterio.warp import Resampling, calculate_default_transform, reproject, transform, transform_bounds

WEB = "EPSG:3857"


def abrir(origen):
    """origen: ruta o bytes del GeoTIFF."""
    return MemoryFile(origen).open() if isinstance(origen, (bytes, bytearray)) else rasterio.open(origen)


def a_web(origen, banda=1, sobremuestreo=1):
    """Devuelve (valores en EPSG:3857 con NaN donde no hay dato, límites [[sur, oeste], [norte, este]], info)."""
    with abrir(origen) as r:
        a = r.read(banda).astype("float64")
        nodata = r.nodata
        if nodata is not None:
            a[a == nodata] = np.nan
        t, w, h = calculate_default_transform(r.crs, WEB, r.width, r.height, *r.bounds)
        if sobremuestreo != 1:  # >1: bordes nítidos; <1: imagen más ligera solo para dibujar (sigue siendo vecino más cercano)
            w, h = max(1, int(w * sobremuestreo)), max(1, int(h * sobremuestreo))
            t = rasterio.Affine(t.a / sobremuestreo, 0, t.c, 0, t.e / sobremuestreo, t.f)
        destino = np.full((h, w), np.nan)
        reproject(a, destino, src_transform=r.transform, src_crs=r.crs, src_nodata=np.nan,
                  dst_transform=t, dst_crs=WEB, dst_nodata=np.nan, resampling=Resampling.nearest)
        izq, abajo = t * (0, h)
        der, arriba = t * (w, 0)
        oeste, sur, este, norte = transform_bounds(WEB, "EPSG:4326", izq, abajo, der, arriba)
        info = {"crs": str(r.crs), "forma": r.shape, "nodata": nodata, "descripcion": r.descriptions[banda - 1],
                "validas": int(np.isfinite(a).sum()), "total": int(a.size)}
    return destino, [[sur, oeste], [norte, este]], info


def colorear(v, paleta_rgb, rango, opacidad=0.75, gris_sin_dato=None, posiciones=None, color_gris=(156, 163, 175)):
    """RGBA uint8. Paleta de la entrega en partes iguales dentro de `rango`, o en las `posiciones` que fije la
    entrega (saturación solo visual)."""
    lo, hi = rango
    pal = np.asarray(paleta_rgb, dtype=float)
    x = np.linspace(0, 1, len(pal)) if posiciones is None else (np.asarray(posiciones, float) - lo) / ((hi - lo) or 1)
    t = np.clip((v - lo) / ((hi - lo) or 1), 0, 1)
    rgba = np.zeros(v.shape + (4,), dtype=np.uint8)
    ok = np.isfinite(v)
    for c in range(3):
        rgba[..., c] = np.where(ok, np.interp(np.nan_to_num(t), x, pal[:, c]), 0).astype(np.uint8)
    rgba[..., 3] = np.where(ok, int(255 * opacidad), 0)
    if gris_sin_dato is not None:  # celdas dentro de la rejilla pero sin dato: gris, nunca color de cero
        sin = ~ok & gris_sin_dato
        rgba[sin] = tuple(color_gris) + (int(255 * 0.45),)
    return rgba


def escala(paleta_rgb, rango, titulo, posiciones=None, marcas=None):
    lo, hi = rango
    colores = ["#%02x%02x%02x" % tuple(int(c) for c in p) for p in paleta_rgb]
    indice = list(np.linspace(lo, hi, len(colores))) if posiciones is None else list(posiciones)
    cm = LinearColormap(colores, index=indice, vmin=lo, vmax=hi, tick_labels=marcas)
    cm.caption = titulo
    return cm


def valor_en(origen, lat, lon, banda=1):
    """Valor de la celda original que contiene (lat, lon); None si cae fuera o si es NoData."""
    with abrir(origen) as r:
        xs, ys = transform("EPSG:4326", r.crs, [lon], [lat])
        fila, col = r.index(xs[0], ys[0])
        if not (0 <= fila < r.height and 0 <= col < r.width):
            return None, None
        v = float(r.read(banda, window=((fila, fila + 1), (col, col + 1)))[0, 0])
        return (None if r.nodata is not None and v == r.nodata else v), (fila, col)


def hex_rgb(colores):
    """['#f7fbff', ...] → [[247, 251, 255], ...] para usar paletas en hexadecimal de las entregas."""
    return [[int(c.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)] for c in colores]
