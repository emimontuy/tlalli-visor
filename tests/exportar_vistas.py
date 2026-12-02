"""Exporta vistas del visor como HTML estático (Folium) para revisión, sin abrir Streamlit.
Uso: python tests/exportar_vistas.py  → tests/exportaciones/*.html
Son exportaciones de las mismas funciones que usa el visor; no sustituyen la prueba visual de la app."""
import io
import sys
from contextlib import redirect_stderr
from pathlib import Path

AQUI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AQUI))
with redirect_stderr(io.StringIO()):
    import folium
    import entrega as en
    import modelos as M
    import revisiones as R
    import transporte as T
    import ambiente as AMB
    import superficie as SUP
    import sensibilidad as SEN
    import optico as OPT
    import lluvia as LLU
    import cobertura_dw as DW
    import relieve as DSM
    import topografia as TOP

OUT = AQUI / "tests" / "exportaciones"
OUT.mkdir(exist_ok=True)
alc = en.capa("i22:transporte:boroughs:geojson")
IZT = alc[alc["unit_name"] == "Iztapalapa"].geometry.iloc[0]


def mapa(nombre, area, *capas, titulo="", limites=None, origen=None):
    m = folium.Map(tiles="CartoDB positron", control_scale=True, prefer_canvas=True)
    for f in capas:
        f(m, area)
    b = (area.bounds if area is not None else (-99.37, 19.04, -98.94, 19.6))
    m.fit_bounds(limites or [[b[1], b[0]], [b[3], b[2]]])
    m.get_root().html.add_child(folium.Element(
        f"<div style='position:fixed;top:10px;left:50px;z-index:9999;background:#fff;color:#111;padding:6px 10px;"
        f"border-radius:6px;font:13px sans-serif;box-shadow:0 1px 4px rgba(0,0,0,.3)'><b>{titulo}</b><br>"
        f"{origen or 'Entrega ' + en.version()} · uso interno, no publicable</div>"))
    m.save(str(OUT / f"{nombre}.html"))
    print(nombre)


with redirect_stderr(io.StringIO()):
    sel_tr = lambda **k: {"coropleta": None, "paradas": False, "trazos": False, "soporte": False} | k
    ops = R._opciones()
    tarea = next(k for k, v in ops.items() if v[1] == "verificar_condicion_declarada_en_campo")
    mapa("01_transporte_registros_por_sector", None,
         lambda m, a: T.coropleta(m, sel_tr(coropleta="Registros de parada por sector"), a),
         titulo="Transporte · registros de parada por sector (0 y null con colores propios)")
    mapa("02_transporte_paradas_y_soporte_iztapalapa", IZT,
         lambda m, a: T.soporte(m, sel_tr(soporte=True), a),
         lambda m, a: T.paradas(m, sel_tr(paradas=True), a),
         titulo="Paradas (gris = fuera del área de cálculo) y soporte analítico · Iztapalapa")
    mapa("03_tarea_verificar_en_campo_alcaldias", None,
         lambda m, a: R.coropleta(m, {"mapa": tarea, "particion": "boroughs", "origen": ops[tarea]}, a),
         titulo="Tarea de revisión filtrada por acción antes de unir · alcaldías")
    mapa("04_scall_sectores_cero_vs_registros", None,
         lambda m, a: R.coropleta(m, {"mapa": R.SCALL, "particion": "sectors", "origen": ops[R.SCALL]}, a),
         titulo="SCALL · registros de donación por sector (0 = sin registros de este inventario)")
    mapa("05_validacion_gwr_x_none_soporte_i24_iztapalapa", IZT,
         lambda m, a: M.coropleta(m, {"mapa": "Prueba con sectores escondidos: reales vs. predicción",
                                      "configuracion": "x_none", "modelo": "gwr"}, a),
         titulo="Validación espacial (observado − predicho) con soporte conjunto I24 · filtro Iztapalapa")
    mapa("06_relacion_calles_rango_marginal", None,
         lambda m, a: M.coropleta(m, {"mapa": "Relación con los km de calles (si hubiera 10 % más)"}, a),
         titulo="Relación con km de calles (+10 %) · rango marginal I11 · sin inferencia local")
    base = {"aire": False, "mes": None, "color_aire": None, "no2": False, "sismo": None, "encuadre": False}
    mapa("07_aire_pm25_junio_2025", None, lambda m, a: AMB.estaciones(m, base | {"aire": True, "mes": "2025-06",
                                                                                "color_aire": "promedio"}),
         titulo="Aire · PM2.5 junio 2025 por estación (gris = sin lecturas ese mes; FAR/SAC sin ubicación)",
         origen="Entrega I32 v1")
    mapa("08_sismo_19s_intensidad_region", None, lambda m, a: AMB.sismo(m, base | {"sismo": "mmi"}),
         titulo="Sismo 19-sep-2017 · intensidad estimada (MMI) · GeoTIFF I33 reproyectado sin interpolar",
         limites=AMB.encuadre(base | {"sismo": "mmi", "encuadre": True}), origen="Entrega I33 v1")
    mapa("09_no2_enero_2025", None, lambda m, a: AMB.no2(m, base | {"no2": True}),
         lambda m, a: AMB.estaciones(m, base | {"aire": True, "mes": "2025-01", "color_aire": "promedio"}),
         titulo="NO₂ satelital enero 2025 (mol/m²) con estaciones PM2.5 de enero (unidades distintas, no se comparan)",
         origen="Entrega I32 v1 (NO₂ de I31 rc2)")
    sup = {"capa": None, "puntos": False, "contorno": True, "encuadre": True}
    lim = SUP.encuadre(sup | {"capa": "paired_image_count"})
    mapa("10_superficie_imagenes_que_sirvieron", None, lambda m, a: SUP.dibujar(m, sup | {"capa": "paired_image_count"}),
         titulo="Superficie mar–may 2025 · imágenes con par válido por cuadro (leyenda I34 v1.1: 0–9)",
         limites=lim, origen="Entrega I34 rc2")
    mapa("11_superficie_temperatura_superficie", None, lambda m, a: SUP.dibujar(m, sup | {"capa": "lst_day_c_mean"}),
         titulo="Temperatura de la superficie de día (°C) · gris = sin dato, no cero · solo 9.89 % de cuadros con dato",
         limites=lim, origen="Entrega I34 rc2")
    mapa("12_superficie_verdor_ndvi", None, lambda m, a: SUP.dibujar(m, sup | {"capa": "ndvi_mean"}),
         titulo="Verdor de la vegetación (NDVI) · gris = sin dato · no es porcentaje de área verde",
         limites=lim, origen="Entrega I34 rc2")
    mapa("13_superficie_puntos_temperatura", None,
         lambda m, a: SUP.dibujar(m, sup | {"capa": "lst_day_c_mean", "puntos": True}),
         titulo="Puntos de cuadros con dato coloreados por temperatura de la superficie (°C)", limites=lim,
         origen="Entrega I34 rc2")
    sen = {"encuadre": True}
    lim6 = SEN.encuadre({"capa": "k3_pair_count", "encuadre": True})
    mapa("14_sensibilidad_3K_imagenes_par_valido", None,
         lambda m, a: SEN.dibujar(m, {"capa": "k3_pair_count", "k": 3, "var": "pair_count", "soporte": "propio"}),
         titulo="Sensibilidad ST_QA 3 K (exploratorio) · imágenes con par válido, escala común 0–24",
         limites=lim6, origen="Entrega I36 rc2")
    mapa("15_sensibilidad_4K_cambio_temperatura", None,
         lambda m, a: SEN.dibujar(m, {"capa": "k4_lst_delta_same_image_cells", "k": 4, "var": "lst_delta", "soporte": "comun"}),
         titulo="4 K − 2 K con las mismas imágenes-celda · temperatura de la superficie (°C, solo 5,875 cuadros)",
         limites=lim6, origen="Entrega I36 rc2")
    so = {"capa": "I37_r06_2023_ndvi_60", "anio": 2023, "esc": 60, "var": "ndvi", "contorno": True, "encuadre": True}
    mapa("16_sentinel2_2023_ndvi_060", None, lambda m, a: OPT.dibujar(m, so),
         titulo="Sentinel-2 mar–may 2023 · NDVI medio de píxeles-día válidos · cs_cdf ≥ 0.60 (exploratorio, sin recomendado)",
         limites=OPT.encuadre(so), origen="Entrega I37 r06")
    sl = {"capa": (2022, "year", "precipitation_sum_mm"), "anio": 2022, "periodo": "year", "var": "precipitation_sum_mm",
          "contorno": True, "encuadre": True}
    mapa("17_lluvia_chirps_2022_anual", None, lambda m, a: LLU.dibujar(m, sl),
         titulo="Lluvia estimada CHIRPS 2022, acumulado anual (mm) · 0.05° · no es riesgo de inundación",
         limites=LLU.encuadre(sl), origen="Entrega I39 n01")
    sd = {"capa": ("2022_03", "valid_equiv_days"), "periodo": "2022_03", "var": "valid_equiv_days", "contorno": True, "encuadre": True}
    mapa("18_dynamicworld_2022_03_soporte", None, lambda m, a: DW.dibujar(m, sd),
         titulo="Dynamic World marzo 2022 · días equivalentes válidos (soporte, 0–31) · entrada recomendada",
         limites=DW.encuadre(sd), origen="Entrega I40 r02")
    st_ = {"capa": ("2023_04", "p_trees"), "periodo": "2023_04", "var": "p_trees", "contorno": True, "encuadre": True}
    mapa("19_dynamicworld_2023_04_prob_arboles", None, lambda m, a: DW.dibujar(m, st_),
         titulo="Dynamic World abril 2023 · probabilidad media del modelo: árboles (0–1; no es % de copa)",
         limites=DW.encuadre(st_), origen="Entrega I40 r02")
    sm = {"capa": "DEM", "contorno": True, "encuadre": True}
    mapa("20_dsm_altura_superficie", None, lambda m, a: DSM.dibujar(m, sm),
         titulo="Altura de la superficie (DSM Copernicus; m EGM2008) · incluye edificios y vegetación · escala fija 2200–4000",
         limites=DSM.encuadre(sm), origen="Entrega I42 r01")
    tp = {"capa": ("bilinear", "slope_mean"), "proc": "bilinear", "var": "slope_mean", "contorno": True, "encuadre": True}
    mapa("21_topografia_pendiente_bilinear", None, lambda m, a: TOP.dibujar(m, tp),
         titulo="Pendiente media de la superficie (Horn a 30 m, resumida a 300 m) · procesamiento bilineal (no recomendado ni preferido)",
         limites=TOP.encuadre(tp), origen="Entrega I43 r01")
    td = {"capa": ("delta", "local_relief"), "proc": "delta", "var": "local_relief", "contorno": True, "encuadre": True}
    mapa("22_topografia_diferencia_relieve", None, lambda m, a: TOP.dibujar(m, td),
         titulo="Relieve local: bilineal − vecino más cercano (sensibilidad al procesamiento, no cambio en el tiempo)",
         limites=TOP.encuadre(td), origen="Entrega I43 r01")
