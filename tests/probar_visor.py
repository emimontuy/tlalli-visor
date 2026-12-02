"""
Pruebas repetibles del Carto-Visor (front). Uso, desde la carpeta Cartovisor:

    python tests/probar_visor.py

Escribe el resultado en tests/registro_pruebas.txt. Necesita las mismas librerías del visor.
Comprueba: (1) la entrega se verifica con el lector oficial; (2) cada unión que dibuja el visor es 1:1 por
ID tal cual; (3) cifras mostradas = afirmaciones del reporte; (4) el cruce de puntos marca fronteras; (4b) aire I32, sismo I33 y superficie I34: filtros por mes, null,
CRS de los TIFF, reproyeccion sin valores nuevos y consulta de celda;
(5) la app corre sin errores en todas las combinaciones de mapas, filtros y opciones (Streamlit AppTest).
No es una prueba visual ni de rendimiento en navegador.
"""
import io
import os
import sys
import time
import traceback
from contextlib import redirect_stderr
from datetime import datetime
from pathlib import Path

AQUI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AQUI))
os.chdir(AQUI)

LOG = []
FALLAS = 0


def prueba(nombre, fn):
    global FALLAS
    t = time.time()
    try:
        detalle = fn() or ""
        LOG.append(f"OK    {nombre} ({time.time() - t:.1f}s) {detalle}")
    except Exception as e:
        FALLAS += 1
        LOG.append(f"FALLA {nombre}: {e!r}\n{traceback.format_exc(limit=3)}")


with redirect_stderr(io.StringIO()):
    import geopandas as gpd
    import pandas as pd
    import entrega as en
    import modelos as M
    import revisiones as R
    import transporte as T
    import ambiente as AMB
    from cruce import asignar_cuadrante


def t_entrega():
    d = en.entrega()
    assert d.index["release"] == en.CONFIG["entrega_pipeline"]["release_esperado"]
    assert en.identidad() == en.CONFIG["entrega_pipeline"]["manifiesto_sha256"]
    assert d.index["public_release_authorized"] is False and d.index["ui_verified"] is False
    return f"release={d.index['release']} activos={len(d.assets)}"


def t_uniones():
    n = 0
    capa = {f: set(en.capa(f"i22:{c}:{p}:geojson")["feature_id"]) for f, c, p in
            [("ts", "transporte", "sectors"), ("tb", "transporte", "boroughs"),
             ("ss", "scall", "sectors"), ("sb", "scall", "boroughs")]}
    for p, k in [("sectors", "ts"), ("boroughs", "tb")]:
        for a in en.valores(f"i22:transporte:{p}_actions", "proposed_action"):
            t = en.para_mapa(f"i22:transporte:{p}_actions", {"proposed_action": a})
            assert set(t["unit_id"]) == capa[k] and t["unit_id"].is_unique; n += 1
    for ident in ["log_road_km_association", "log_trace_km_association", "log_support_km2_association",
                  "fit_ols", "fit_gwr"]:
        t, _ = M._datos({"mapa": next(k for k, v in M.MAPAS.items() if v == ident)}); n += 1
        assert set(t["unit_id"]) == capa["ts"] and t["unit_id"].is_unique
    for c in M.CONFIGURACIONES:
        for mo in M.MODELOS:
            t, _ = M._datos({"mapa": "Prueba con sectores escondidos: reales vs. predicción",
                             "configuracion": c, "modelo": mo}); n += 1
            assert set(t["unit_id"]) == capa["ts"] and t["unit_id"].is_unique
        s = en.para_mapa("i24:transporte:support_units", {"configuration": c, "support_set": M.SOPORTE}); n += 1
        assert set(s["unit_id"]) == capa["ts"]
    return f"{n} uniones 1:1 por ID sin transformar"


def t_cifras():
    a = lambda c, i: en.afirmacion(c, i)
    st = en.capa("i22:transporte:sectors:geojson")
    assert int(st["n_records"].sum()) == a("transporte", "sectors_assigned")
    assert a("transporte", "records") == a("transporte", "sectors_assigned") + a("transporte", "sectors_unassigned")
    p = T._paradas(en.identidad())
    assert len(p) == a("transporte", "records")
    assert int((p["status"] != "assigned").sum()) == a("transporte", "sectors_unassigned")
    sc = en.capa("i22:scall:sectors:geojson")
    assert int(sc["n_records"].sum()) == a("scall", "records")
    assert int((sc["n_records"] == 0).sum()) == a("scall", "empty_sectors")
    return "registros, asignados, exteriores y SCALL coinciden con el reporte"


def t_estados():
    t = en.para_mapa("i22:scall:sectors_actions", {"proposed_action": en.valores("i22:scall:sectors_actions",
                                                                                   "proposed_action")[0]})
    nulos = t["share_candidates"].isna().sum()
    assert nulos > 0, "se esperaban cocientes null (sin denominador)"
    assert (t.loc[t["share_candidates"].isna(), "share_state"] == "not_applicable").all()
    return f"{nulos} cocientes null con estado not_applicable (no se convierten a 0)"


def t_cruce():
    base = AQUI / "data" / "seguridad_y_transporte" / "capas"
    c = gpd.read_file(base / "cuadrantes_diagnostico.geojson")
    sraw = gpd.read_file(base / "sectores_diagnostico.geojson")
    cua = gpd.GeoDataFrame({"nomenclatura": c["feature_id"], "sector": c["declared_sector_id"], "zona": "—",
                            "alcaldia": "—"}, geometry=c.geometry, crs=c.crs)
    sec = gpd.GeoDataFrame({"sector": sraw["feature_id"], "zona": "—", "alcaldia": "—"},
                           geometry=sraw.geometry, crs=sraw.crs)
    a, b = cua.iloc[0], cua[cua.touches(cua.iloc[0].geometry)].iloc[0]
    frontera = a.geometry.intersection(b.geometry).representative_point()
    dentro = a.geometry.representative_point()
    df = pd.DataFrame({"nombre": ["dentro", "frontera", "fuera"], "lat": [dentro.y, frontera.y, 19.0],
                       "lon": [dentro.x, frontera.x, -97.0]})
    r = asignar_cuadrante(df, sec, cua)
    assert r.loc[0, "cruce"] == "dentro de un cuadrante"
    assert r.loc[1, "cruce"].startswith("ambiguo"), r.loc[1, "cruce"]
    assert r.loc[2, "cruce"] == "fuera de los sectores SSC"
    return "dentro / frontera ambigua / fuera"


def t_i32_i33():
    import numpy as np
    import rasterio
    import raster_web as RW
    d = AMB._verificado(AMB.identidad())
    for k in ("entrega_i32", "entrega_i33"):
        assert AMB._sha(AQUI / AMB.CONFIG[k]["carpeta"] / "MANIFIESTO.json") == AMB.CONFIG[k]["manifiesto_sha256"], k
    assert d["aire"]["release"] == "I32_v1" and d["sismo"]["release"] == "I33_v1"
    q = d["aire"]["qa"]
    meses = d["aire"]["catalogo"]["layers"][0]["allowed_months"]
    total, nulos = 0, 0
    for mes in meses:  # filtro por mes ANTES del mapa: 22 estaciones por mes, no 264
        filas, _ = AMB._filas_aire(AMB.identidad(), mes)
        assert len(filas) == q["stations"] and all(f["properties"]["month"] == mes for f in filas), mes
        assert sorted(f["properties"]["station_code"] for f in filas if f["geometry"] is None) == ["FAR", "SAC"]
        for f in filas:
            p = f["properties"]
            if p["n_observed"] == 0:
                assert p["mean_observed_ug_m3"] is None and p["value_state"] == "no_observations"
                nulos += 1
        total += len(filas)
    assert total == q["station_months"] and nulos == q["months_without_observations"], (total, nulos)
    assert len(AMB._no2(AMB.identidad())["features"]) == 4200
    for b in AMB.BANDAS:
        ruta = AMB.SISMO / d["sismo"]["catalogo"][b]["path"]
        with rasterio.open(ruta) as r:
            a = r.read(1); g = AMB._leer(AMB.SISMO, "grid.json")
            assert str(r.crs) == g["crs"] and list(a.shape) == g["shape"]
            fila, col = 300, 400  # consulta de un punto = celda original exacta
            lon, lat = r.xy(fila, col)
        v, celda = RW.valor_en(ruta, lat, lon)
        assert celda == (fila, col) and abs(v - float(a[fila, col])) < 1e-6
        web, lim, info = RW.a_web(ruta)
        orig = set(np.unique(a[a != -9999]).astype("float64"))
        assert set(np.unique(web[np.isfinite(web)])) <= orig, "la reproyeccion invento valores"
        rgba, _, _ = AMB._imagen(AMB.identidad(), b)
        assert rgba.shape[2] == 4 and lim[0][0] < lim[1][0]
    return (f"{len(meses)} meses x 22 estaciones = {total} filas; {nulos} meses sin lectura quedan null; "
            "FAR/SAC sin ubicacion en tabla; NO2 4,200 cuadros; MMI/PGA/PGV EPSG:4326 sin valores nuevos al reproyectar")


def t_i34():
    import json as J
    import numpy as np
    import rasterio
    import raster_web as RW
    import superficie as SUP
    d = SUP._verificado(SUP.identidad())
    assert SUP.identidad() == SUP.CONFIG["entrega_i34"]["manifiesto_sha256"] and d["release"] == "I34_rc2"
    q, g = d["qa"], d["rejilla"]
    with rasterio.open(SUP.RAIZ / "lst_day_c_mean.tif") as r:
        assert str(r.crs) == g["crs"] == "EPSG:32614" and list(r.transform)[:6] == g["transform"]
        lst = r.read(1)
    validas = int((lst != -9999).sum())
    assert validas == q["states"]["observed"] == 5875, validas
    with rasterio.open(SUP.RAIZ / "paired_image_count.tif") as r:
        cuenta = r.read(1)
    assert int((cuenta == 0).sum()) == q["states"]["no_valid_pair"] and (cuenta != -9999).all(), "el conteo 0 es valido"
    with rasterio.open(SUP.RAIZ / "ndvi_mean.tif") as r:
        nd = r.read(1)
    assert int(((nd != -9999) & (nd < 0)).sum()) == q["negative_ndvi_cells"], "NDVI negativo conservado"
    web, lim, info = RW.a_web(SUP.RAIZ / "lst_day_c_mean.tif", sobremuestreo=3)
    assert set(np.unique(web[np.isfinite(web)])) <= set(np.unique(lst[lst != -9999]).astype("float64"))
    rgba, _, _ = SUP._imagen(SUP.identidad(), "lst_day_c_mean")
    gris = (rgba[..., 0] == 156) & (rgba[..., 1] == 163) & (rgba[..., 2] == 175)
    assert gris.sum() > 0, "las celdas sin dato deben verse en gris"
    pts = J.loads((SUP.RAIZ / "observed_cell_centers.geojson").read_text())["features"]
    assert len(pts) == 5875
    for f in pts[::997]:  # la consulta por función en el centro de un punto devuelve el mismo cuadro y valor
        lon, lat = f["geometry"]["coordinates"]
        res = SUP.consulta(lat, lon, {"capa": "lst_day_c_mean"})
        assert res["cuadro"] == f["properties"]["cell_id"], (res["cuadro"], f["id"])
        assert abs(float(res["filas"][1][1]) - f["properties"]["lst_day_c_mean"]) < 0.01
    assert SUP.consulta(19.0, -98.0, {"capa": "ndvi_mean"})["fuera"]
    return (f"EPSG:32614 leido del TIFF = grid.json; {validas:,} cuadros con dato, {q['states']['no_valid_pair']:,} "
            "sin par (gris, no cero); conteo 0 valido; NDVI negativo conservado; consulta por función = cuadro original")


def t_i36():
    import json as J
    import numpy as np
    import rasterio
    import raster_web as RW
    import sensibilidad as SEN
    import superficie as SUP
    d = SEN._verificado(SEN.identidad())
    cierre = J.loads(SEN.CIERRE.read_text())
    assert SEN._sha(SEN.ZIP) == cierre["packages"][SEN.ZIP.name]["sha256"] == SEN.CONFIG["entrega_i36"]["zip_sha256"]
    real = SEN.ZIP  # si falta el ZIP original, la verificación debe bloquear (no saltarse)
    try:
        SEN.ZIP = real.with_name("no_existe.zip")
        assert not SEN.disponible(), "sin ZIP no debe estar disponible"
        try:
            SEN._verificado.__wrapped__("prueba_sin_zip") if hasattr(SEN._verificado, "__wrapped__") else SEN._verificado.func("x")
            raise AssertionError("sin ZIP debió bloquear")
        except ValueError:
            pass
    finally:
        SEN.ZIP = real
    assert SEN.identidad() == SEN.CONFIG["entrega_i36"]["manifiesto_sha256"] and d["release"] == "I36_rc2"
    g = d["rejilla"]
    capas = d["capas"]
    assert len(capas) == 32, len(capas)
    for cid, c in capas.items():  # 32 TIFF: CRS, afín y forma iguales a grid.json
        with rasterio.open(SEN.RAIZ / c["path"]) as r:
            assert str(r.crs) == g["crs"] == "EPSG:32614" and list(r.transform)[:6] == g["transform"], cid
            assert (r.width, r.height) == (g["width"], g["height"]) == (220, 270), cid
    leer = lambda cid: rasterio.open(SEN.RAIZ / capas[cid]["path"]).read(1)
    for k, esc in d["escenarios"].items():  # cobertura por escenario = resumen
        lst, pares = leer(f"k{k}_lst_mean"), leer(f"k{k}_pair_count")
        assert int((lst != -9999).sum()) == esc["observed_cells"], k
        assert (pares != -9999).all() and int((pares == 0).sum()) == 59400 - esc["observed_cells"], "ceros válidos"
    with rasterio.open(SUP.RAIZ / "lst_day_c_mean.tif") as r:
        assert np.array_equal(r.read(1), leer("k2_lst_mean")), "2 K = I34"
    ref = leer("k2_lst_mean") != -9999
    for cid in [c for c in capas if "delta" in c]:  # deltas solo en las 5,875 celdas de referencia
        dv = leer(cid)
        assert int((dv != -9999).sum()) <= 5875 and not ((dv != -9999) & ~ref).any(), cid
        lo, hi = capas[cid]["range"]
        assert lo == -hi, "leyenda delta simétrica"
    for c in capas.values():
        if c["role"] == "descriptive_layer" and c["unit"] == "images":
            assert c["range"] == [0, 24], "escala común 0-24 en comparación"
    ofrecidas = {SEN.capa_id(k, v, s) for k in (2, 3, 4) for v in SEN.VARIABLES for s in SEN.SOPORTES} - {None}
    assert ofrecidas <= set(capas) and not any("nesting" in x for x in ofrecidas), "anidamiento no es mapa"
    assert len(ofrecidas) == 30
    with rasterio.open(SEN.RAIZ / capas["k3_lst_mean"]["path"]) as r:  # consulta por función = celda original
        lon, lat = rasterio.warp.transform(r.crs, "EPSG:4326", *[[x] for x in r.xy(100, 150)])
        res = SEN.consulta(lat[0], lon[0], {"capa": "k3_lst_mean", "k": 3, "var": "lst_mean", "soporte": "propio"})
        assert res["cuadro"] == "r100_c150"
        v = r.read(1)[100, 150]
        assert (res["filas"][1][1] == "sin dato (no es cero)") if v == -9999 else abs(float(res["filas"][1][1]) - v) < 0.01
    rgba, _, _ = SEN._imagen(SEN.identidad(), "k2_pair_count")
    assert (rgba[..., 3] > 0).sum() > 0 and not ((rgba[..., 0] == 156) & (rgba[..., 1] == 163)).any(), "cuentas sin máscara gris"
    s = SUP._verificado(SUP.identidad())
    assert s["leyendas_version"] == "I34_legends_v1.1" and s["leyendas"]["paired_image_count"]["range"] == [0, 9]
    assert s["leyendas"]["eligible_coverage_image_count"]["range"] == [0, 24]
    return (f"cierre y ZIP OK; 32 TIFF EPSG:32614 220x270; cobertura 2/3/4 K = "
            f"{'/'.join(str(e['observed_cells']) for e in d['escenarios'].values())}; 2 K = I34; ceros válidos; "
            "deltas solo en 5,875 celdas y leyenda simétrica; anidamiento no ofrecido; consulta por función = celda original; "
            "leyendas I34 v1.1 (0-9 solo par válido)")


def t_i37_i39():
    import numpy as np
    import rasterio
    import raster_web as RW
    import optico as OPT
    import lluvia as LLU
    d = OPT._verificado(OPT.identidad())
    assert OPT.identidad() == OPT.CONFIG["entrega_i37"]["manifiesto_sha256"]
    capas = d["capas"]
    assert len(capas) == 38 and sum(c["role"] == "map_and_query" for c in capas.values()) == 18
    ofrecidas = {OPT.capa_id(a, e, v) for a in OPT.ANIOS for e in OPT.ESCENARIOS for v in OPT.VARIABLES}
    assert ofrecidas == {k for k, c in capas.items() if c["role"] == "map_and_query"}, "solo map_and_query como mapa"
    for cid, c in capas.items():  # 38 TIFF: CRS, afín y forma del catálogo; escalas fijas
        with rasterio.open(OPT.RAIZ / c["path"]) as r:
            assert str(r.crs) == "EPSG:32614" and list(r.transform)[:6] == c["transform"] and r.shape == (202, 150), cid
        assert c["legend"]["range_fixed_across_years_and_scenarios"]
        if "ndvi" in cid:
            assert [c["legend"]["min"], c["legend"]["max"]] == [-1, 1]
    c = capas["I37_r06_2023_ndvi_60"]  # consulta por función = celda original con la regla del contrato
    with rasterio.open(OPT.RAIZ / c["path"]) as r:
        a = r.read(1)
        lon, lat = rasterio.warp.transform(r.crs, "EPSG:4326", *[[x] for x in r.xy(120, 70)])
    res = OPT.consulta(lat[0], lon[0], {"capa": "I37_r06_2023_ndvi_60", "anio": 2023, "esc": 60})
    assert res["cuadro"] == "r120_c70" and len(res["filas"]) == 9, res
    assert abs(float(res["filas"][[n for n, *_ in res["filas"]].index("NDVI medio de píxeles-día válidos")][1]) - a[120, 70]) < 0.001
    web, _, _ = RW.a_web(OPT.RAIZ / c["path"], sobremuestreo=3)
    assert set(np.unique(web[np.isfinite(web)])) <= set(np.unique(a[a != -9999]).astype("float64"))
    L = LLU._verificado(LLU.identidad())
    assert LLU.identidad() == LLU.CONFIG["entrega_i39"]["manifiesto_sha256"] and len(L["capas"]) == 52
    for (anio, per, var), c in L["capas"].items():
        with rasterio.open(LLU.RAIZ / "capas" / c["file"]) as r:
            assert str(r.crs) == "EPSG:4326" and r.shape == (13, 10), c["file"]
            v = r.read(1)
        if var == "valid_days":
            assert (v == c["expected_days"]).all(), c["file"]
    with rasterio.open(LLU.RAIZ / "capas" / "2023_year_precipitation_sum_mm.tif") as r:
        lon, lat = r.xy(6, 4); v = r.read(1)[6, 4]
    res = LLU.consulta(lat, lon, {"capa": (2023, "year", "precipitation_sum_mm"), "anio": 2023, "periodo": "year"})
    assert res["cuadro"] == "r6_c4" and abs(float(res["filas"][0][1]) - v) < 0.06 and res["filas"][1][1] == "365"
    anual = sum(rasterio.open(LLU.RAIZ / "capas" / f"2022_{m:02d}_precipitation_sum_mm.tif").read(1).astype("float64")
                for m in range(1, 13))
    assert np.allclose(anual, rasterio.open(LLU.RAIZ / "capas" / "2022_year_precipitation_sum_mm.tif").read(1), atol=0.05)
    assert LLU.consulta(19.9, -99.0, {"capa": (2022, "year", "precipitation_sum_mm"), "anio": 2022, "periodo": "year"})["fuera"]
    return ("I37: 38 TIFF EPSG:32614 150x202, 18 mapas (solo map_and_query), sin escenario por defecto, consulta por función = celda "
            "original r120_c70 con 9 valores; I39: 52 TIFF EPSG:4326 10x13, días válidos completos, suma de meses = "
            "anual, consulta por función = celda original, fuera de extensión detectado")


def t_i40():
    import numpy as np
    import rasterio
    import raster_web as RW
    import cobertura_dw as DW
    d = DW._verificado(DW.identidad())
    assert DW.identidad() == DW.CONFIG["entrega_i40"]["manifiesto_sha256"] and len(d["capas"]) == 150
    assert d["entrada"] == "I40_r02_2022_03_valid_equiv_days"
    for (per, var), c in d["capas"].items():  # 150 TIFF: CRS, afín y forma del contrato
        with rasterio.open(DW.RAIZ / c["file"]) as r:
            assert str(r.crs) == "EPSG:32614" and list(r.transform)[:6] == c["transform"] and r.shape == (202, 150), c["file"]
            if var == "invalid_equiv_days":
                assert (r.read(1) == 0).all(), "invalid_equiv_days debe ser 0"
    ofrecidas = {(p, v) for p in DW.PERIODOS for v in DW.SOPORTES + DW.AMBIG + [f"{f}_{c}" for f in "pf" for c in DW.CLASES]}
    tematicas = {k for k, c in d["capas"].items() if c["show_as_thematic"]}
    assert ofrecidas == tematicas and not any(v == "invalid_equiv_days" for _, v in ofrecidas), "auditoría no es mapa"
    for c in d["capas"].values():
        ley = d["leyendas"][c["legend_id"]]
        assert ley["fixed_across_periods"] and [ley["min"], ley["max"]] in ([0, 1], [0, 31])
    sop = rasterio.open(DW.RAIZ / d["capas"][("2023_05", "valid_equiv_days")]["file"]).read(1)
    pt = rasterio.open(DW.RAIZ / d["capas"][("2023_05", "p_trees")]["file"]).read(1)
    assert ((sop == 0) == (pt == -9999)).all(), "sin soporte = sin dato temático; con soporte hay valor"
    c = d["capas"][("2022_03", "f_built")]
    with rasterio.open(DW.RAIZ / c["file"]) as r:
        a = r.read(1)
        lon, lat = rasterio.warp.transform(r.crs, "EPSG:4326", *[[x] for x in r.xy(100, 75)])
    res = DW.consulta(lat[0], lon[0], {"capa": ("2022_03", "f_built"), "periodo": "2022_03", "var": "f_built"})
    assert res["cuadro"] == "r100_c75" and len(res["filas"]) == 9 + 5 + 2, len(res["filas"])
    assert res["filas"][0][1] == ("sin dato (no es cero)" if a[100, 75] == -9999 else f"{a[100, 75]:.2f}")
    web, _, _ = RW.a_web(DW.RAIZ / c["file"], sobremuestreo=3)
    assert set(np.unique(web[np.isfinite(web)])) <= set(np.unique(a[a != -9999]).astype("float64"))
    return ("150 TIFF EPSG:32614 150x202; 6 periodos; entrada = soporte mar 2022; 144 mapas (auditoría solo en la consulta, "
            "todo en 0); escalas fijas 0-1 y 0-31; sin soporte = sin dato; consulta por función = celda original r100_c75 con 16 valores")


def t_i42():
    import numpy as np
    import rasterio
    import raster_web as RW
    import relieve as DSM
    d = DSM._verificado(DSM.identidad())
    assert DSM.identidad() == DSM.CONFIG["entrega_i42"]["manifiesto_sha256"] and d["release"] == "I42_r01"
    capas = d["capas"]
    assert len(capas) == 7 and [b for b, c in capas.items() if c["role"] == "map_and_query"] == ["DEM"]
    for b, c in capas.items():
        with rasterio.open(DSM.RAIZ / c["file"]) as r:
            assert str(r.crs) == "EPSG:4326" and r.shape == (1977, 1552) and list(r.transform)[:6] == c["transform"], b
    dem = rasterio.open(DSM.RAIZ / capas["DEM"]["file"])
    a = dem.read(1)
    assert (a != -9999).all() and 2200 <= a.min() and a.max() <= 4000
    ley = d["leyenda"]["DEM"]
    assert ley["fixed"] and ley["domain"] == [2200, 4000] and ley["color_positions"][0] == 2200
    assert 2400 in ley["ticks"], "la leyenda I42 debe traer la marca de 2400 m"
    import inspect
    assert 'marcas=ley["ticks"]' in inspect.getsource(DSM.dibujar), "las marcas del DSM deben venir de LEYENDAS.json"
    fila, col = 1000, 800  # consulta por función = celda original a resolución completa
    lon, lat = dem.xy(fila, col)
    res = DSM.consulta(lat, lon, {"capa": "DEM"})
    assert res["cuadro"] == f"fila {fila}, columna {col}" and res["filas"][0][1] == f"{a[fila, col]:.1f}"
    assert len(res["filas"]) == 7
    hd = rasterio.open(DSM.RAIZ / capas["HEM_AVAILABLE"]["file"])
    h = hd.read(1)
    assert int((h == 0).sum()) == 93194
    r0, c0 = [x[0] for x in np.where(h == 0)]
    lon, lat = hd.xy(r0, c0)
    res = DSM.consulta(lat, lon, {"capa": "DEM"})
    assert res["filas"][3][1] == d["contrato"]["HEM_missing_text"], "HEM ausente no es error cero"
    assert "(código" in res["filas"][1][1], "categorías traducidas con el catálogo"
    assert DSM.consulta(19.9, -99.0, {"capa": "DEM"})["fuera"]
    web, _, _ = RW.a_web(DSM.RAIZ / capas["DEM"]["file"], sobremuestreo=DSM.REDUCCION)
    assert set(np.unique(web[np.isfinite(web)])) <= set(np.unique(a).astype("float64")), "vecino más cercano"
    return ("7 TIFF EPSG:4326 1552x1977; solo DEM como mapa; escala fija 2200-4000 con posiciones; consulta por función = celda "
            "original; 93,194 celdas sin HEM rotuladas 'no equivale a error cero'; categorías traducidas; sin valores nuevos")


def t_i43_override_i40():
    import numpy as np
    import rasterio
    import raster_web as RW
    import topografia as TOP
    import cobertura_dw as DW
    d = TOP._verificado(TOP.identidad())
    assert TOP.identidad() == TOP.CONFIG["entrega_i43"]["manifiesto_sha256"] and d["release"] == "I43_r01"
    capas = d["capas"]
    assert len(capas) == 24 and sum(c["role"] == "map_and_query" for c in capas.values()) == 9
    ofrecidas = {(p, v) for p in TOP.PROCESOS for v in TOP.VARIABLES}
    assert ofrecidas == {k for k, c in capas.items() if c["role"] == "map_and_query"}, "solo 9 mapas"
    for k, c in capas.items():
        with rasterio.open(TOP.RAIZ / c["file"]) as r:
            assert str(r.crs) == "EPSG:32614" and r.shape == (202, 150) and list(r.transform)[:6] == c["transform"], k
    for v in TOP.VARIABLES:
        ley = d["leyendas"]["delta_" + v]
        assert ley["symmetric"] and ley["min"] == -ley["max"], "diferencias simétricas"
        assert d["leyendas"][v]["fixed_across_scenarios"]
    with rasterio.open(TOP.RAIZ / capas[("nearest", "slope_mean")]["file"]) as r:
        a = r.read(1)
        lon, lat = rasterio.warp.transform(r.crs, "EPSG:4326", *[[x] for x in r.xy(90, 60)])
    res = TOP.consulta(lat[0], lon[0], {"capa": ("nearest", "slope_mean"), "proc": "nearest"})
    assert res["cuadro"] == "r90_c60" and len(res["filas"]) == 11 and res["filas"][2][1] == f"{a[90, 60]:.2f}"
    res = TOP.consulta(lat[0], lon[0], {"capa": ("delta", "slope_mean"), "proc": "delta"})
    assert len(res["filas"]) == 4
    n = rasterio.open(TOP.RAIZ / capas[("nearest", "elevation_mean")]["file"]).read(1)
    b = rasterio.open(TOP.RAIZ / capas[("bilinear", "elevation_mean")]["file"]).read(1)
    de = rasterio.open(TOP.RAIZ / capas[("delta", "elevation_mean")]["file"]).read(1)
    ok = (n != -9999) & (b != -9999)
    assert np.allclose(de[ok], (b[ok].astype("float64") - n[ok]).astype("float32"), atol=1e-4), "delta = bilinear - nearest"
    web, _, _ = RW.a_web(TOP.RAIZ / capas[("nearest", "slope_mean")]["file"], sobremuestreo=3)
    assert set(np.unique(web[np.isfinite(web)])) <= set(np.unique(a[a != -9999]).astype("float64"))
    det = DW._verificado(DW.identidad())["detalle"]
    assert det["ok"] and det["variable"] == "valid_equiv_days" and [det["leyenda"]["min"], det["leyenda"]["max"]] == [0, 6]
    real = DW.ZIP
    try:  # si el ZIP no es el del override, el detalle se bloquea
        DW.ZIP = real.with_name("no_existe.zip")
        assert not DW._override(DW._verificado(DW.identidad())["capas"])["ok"]
    finally:
        DW.ZIP = real
    return ("I43: 24 TIFF EPSG:32614 150x202, 9 mapas sin procesamiento por defecto, diferencias simétricas = "
            "bilinear - nearest, consulta por función r90_c60 con 11 valores (4 en diferencia); override I40 0-6 atado a hashes")


def t_i58_bloque_a():
    """Bloque A del corte I58: integridad de I58 e I54–I57, igualdad byte a byte de I37–I43 con I54 y casos nativos."""
    import hashlib
    import json
    import rasterio
    import relieve as DSM
    import topografia as TOP
    cfg = json.loads((AQUI / "config_visor.json").read_text())
    sha = lambda f: hashlib.sha256(f.read_bytes()).hexdigest()
    total = 0
    for k in ["entrega_i58", "entrega_i54", "entrega_i55", "entrega_i56", "entrega_i57"]:
        c = cfg[k]; raiz = AQUI / c["carpeta"]
        man = raiz / "MANIFIESTO.json"
        assert sha(man) == c["manifiesto_sha256"], k
        m = json.loads(man.read_text())
        assert m["release"] == c["release_esperado"], k
        for f in m["files"]:
            q = raiz / f["path"]
            assert q.stat().st_size == f["bytes"] and sha(q) == f["sha256"], (k, f["path"])
        total += len(m["files"])
        zipf = AQUI / "data/originales" / c["zip_origen"] if k == "entrega_i58" else AQUI / c["zip_ruta"]
        assert sha(zipf) == c["zip_sha256"], k
    iguales = 0
    for fam in ["I37", "I39", "I40", "I42", "I43"]:
        a = AQUI / "data" / f"entrega_{fam.lower()}"; b = AQUI / "data/entrega_i54/familias" / fam
        for f in a.rglob("*"):
            if f.is_file():
                g = b / f.relative_to(a)
                assert g.is_file() and sha(f) == sha(g), f"{fam}: {f.relative_to(a)} difiere de I54"
                iguales += 1
    casos = json.loads((AQUI / "data/entrega_i58/revision_v11/CASOS_NATIVOS_DSM.json").read_text())
    cat = DSM._verificado(DSM.identidad())
    for cs in casos:
        res = DSM.consulta(cs["latitude"], cs["longitude"], {"capa": "DEM"})
        ev = cs["expected_native_values"]
        assert res["cuadro"] == f"fila {cs['row']}, columna {cs['col']}", cs["id"]
        assert res["filas"][0][1] == f"{ev['DEM']:.1f}", cs["id"]
        if ev["HEM_AVAILABLE"] == 0:
            assert res["filas"][3][1] == cat["contrato"]["HEM_missing_text"], "HEM ausente no es error cero"
        assert f"(código {int(ev['WBM'])})" in res["filas"][4][1], (cs["id"], res["filas"][4])
    c43 = json.loads((AQUI / "data/entrega_i58/revision_v11/CASOS_NATIVOS_I43.json").read_text())
    d43 = TOP._verificado(TOP.identidad())["capas"]
    for cs in c43:
        with rasterio.open(TOP.RAIZ / d43[("bilinear", "elevation_mean")]["file"]) as r:
            lon, lat = rasterio.warp.transform(r.crs, "EPSG:4326", *[[x] for x in r.xy(cs["row"], cs["col"])])
        res = TOP.consulta(lat[0], lon[0], {"capa": ("bilinear", "elevation_mean"), "proc": "bilinear"})
        assert res["cuadro"] == f"r{cs['row']}_c{cs['col']}" and len(res["filas"]) == 11
        assert res["filas"][0][1] == f"{cs['native_bilinear_values']['elevation_mean']:.1f}"
        assert res["filas"][1][1] == f"{cs['native_bilinear_values']['local_relief']:.2f}"
    return (f"I58 e I54–I57: {total} archivos con SHA-256 y bytes del manifiesto, ZIP con hash de config; "
            f"{iguales} archivos de I37/I39/I40/I42/I43 iguales byte a byte a I54; consulta por función de "
            f"{len(casos)} casos nativos DSM (HEM ausente = texto, WBM con código) y {len(c43)} casos I43 de 11 valores")


def t_i46_conteos():
    import conteos as CNT
    d = CNT._verificado(CNT.identidad())
    assert CNT.identidad() == CNT.CONFIG["entrega_i54"]["manifiesto_sha256"]
    n = 0
    for k, b in d["balances"].items():  # balance: mapa + sin asignar = registrado, por dataset/periodo/soporte
        t = d["conteos"][k]
        mapa = sum(v[0] for u, v in t.items() if u != "SIN_ASIGNACION")
        sin = t.get("SIN_ASIGNACION", (0,))[0]
        assert mapa == int(b["mapped_total"]) and sin == int(b["unassigned_total"]) and \
            mapa + sin == int(b["recorded_total"]), k
        n += 1
    sin_coord = {r["support"]: int(r["count"]) for r in d["asignacion"]
                 if r["dataset"] == "seguridad" and r["status"] == "SIN_COORDENADA"}
    assert set(sin_coord.values()) == {488}, "488 aperturas sin coordenada en los tres soportes"
    for sop in CNT.SOPORTES:
        ids, geoms, _, dib = CNT._geometrias(CNT.identidad(), sop)
        assert all(isinstance(i, str) for i in ids) and len(ids) == len(set(ids))
        assert "SIN_ASIGNACION" not in ids, "SIN_ASIGNACION nunca se dibuja"
    assert len(CNT._geometrias(CNT.identidad(), "ageb2020")[0]) == 2431
    sel = {"capa": ("seguridad", "2022", "ageb2020"), "datos": "seguridad", "medida": "records", "contorno": True}
    val = CNT._valores(sel)
    assert "SIN_ASIGNACION" not in val and all(isinstance(u, str) and len(u) == 13 for u in val)
    res = CNT.consulta(19.4326, -99.1332, sel)  # consulta por función en la geometría original
    u = res["cuadro"]
    assert res["filas"][4][1] == f"{d['conteos'][sel['capa']][u][0]:,}"
    assert CNT.consulta(19.9, -99.1, sel)["fuera"]
    a = CNT.consulta(19.4326, -99.1332, {**sel, "capa": ("agua", "2023-04", "mun2020"), "datos": "agua"})
    assert a["filas"][4][1] == "0" and len(a["filas"]) == 7, "abril 2023: cero seleccionados, con folios aparte"
    assert d["calendario"]["2023-04"]["days_without_any_rows"] == "12"
    return (f"{n} balances (mapa + sin asignar = registrado) por dataset/periodo/soporte; 488 sin coordenada; "
            "SIN_ASIGNACION no se dibuja; claves texto; consulta por función en geometría original; abril 2023 = 0 "
            "seleccionados con aviso")


def t_app():
    from streamlit.testing.v1 import AppTest
    app = str(AQUI / "carto_visor.py")
    corridas = 0

    def nuevo(alc):
        at = AppTest.from_file(app, default_timeout=180); at.run()
        at.sidebar.selectbox[0].select(alc).run(); return at

    def sb(at, l):
        return [s for s in at.sidebar.selectbox if s.label == l][0]

    def ok(at, msg):
        nonlocal corridas
        corridas += 1
        assert not at.exception, f"{msg}: {at.exception[0].message[:300]}"
        textos = " ".join(str(c.value) for c in at.caption) + " ".join(str(m.value) for m in at.markdown)
        assert "cohorte" not in textos.lower(), f"{msg}: aparece 'cohorte'"
    alcaldias = os.environ.get("PROBAR_ALCALDIAS", "Todas,IZTAPALAPA,MILPA ALTA").split(",")
    for alc in [a for a in alcaldias if a]:
        for op in T.COROPLETAS:
            at = nuevo(alc); sb(at, "Mapa de colores").select(op).run(); ok(at, (alc, op))
        at = nuevo(alc)
        for c in at.sidebar.checkbox:
            if c.label.startswith(("Paradas", "Trazos", "Área")):
                c.check()
        at.run(); ok(at, (alc, "capas"))
        for mp in M.MAPAS:
            at = nuevo(alc); sb(at, "Mapa").select(mp).run(); ok(at, (alc, mp))
        for mp in R._opciones():
            for part in ["sectors", "boroughs"]:
                at = nuevo(alc); sb(at, "Mapa ").select(mp).run()
                [r for r in at.sidebar.radio if r.label == "Ver por"][0].set_value(part).run(); ok(at, (alc, mp, part))
    if os.environ.get("PROBAR_SIN_EXTRAS"):
        return f"{corridas} ejecuciones de la app sin errores ({', '.join(alcaldias)})"
    at = nuevo("Todas"); sb(at, "Mapa").select("Prueba con sectores escondidos: reales vs. predicción").run()
    for c in M.CONFIGURACIONES:
        for mo in M.MODELOS:
            sb(at, "Cómo se armó la prueba").select(c).run()
            [r for r in at.sidebar.radio if r.label == "Modelo"][0].set_value(mo).run(); ok(at, (c, mo))
    def k(at, tipo, clave):
        return [w for w in getattr(at.sidebar, tipo) if w.key == clave][0]
    for mes in ["anual", "2025-01", "2025-06"]:
        for col in ["promedio", "completitud"]:
            at = nuevo("Todas"); k(at, "checkbox", "amb_aire").check().run()
            k(at, "selectbox", "amb_mes").select(mes).run(); k(at, "radio", "amb_color").set_value(col).run()
            ok(at, ("aire", mes, col))
            assert k(at, "checkbox", "amb_no2").disabled == (mes != "2025-01"), "NO2 solo con enero"
    at = nuevo("Todas"); k(at, "checkbox", "amb_aire").check().run(); k(at, "selectbox", "amb_mes").select("2025-01").run()
    k(at, "checkbox", "amb_no2").check().run(); ok(at, "aire enero + NO2")
    at = nuevo("Todas"); k(at, "checkbox", "amb_no2").check().run(); ok(at, "NO2 solo")
    for sis in AMB.BANDAS:
        at = nuevo("Todas"); k(at, "selectbox", "amb_sismo").select(sis).run()
        k(at, "checkbox", "amb_encuadre").check().run(); ok(at, ("sismo", sis))
    import superficie as SUP
    for capa, _, _ in SUP.CAPAS:
        at = nuevo("Todas"); k(at, "selectbox", "sup_capa").select(capa).run()
        k(at, "checkbox", "sup_encuadre").check().run(); ok(at, ("superficie", capa))
        assert any("Cobertura limitada" in str(w.value) for w in at.warning), "falta el aviso de cobertura"
    at = nuevo("Todas"); k(at, "checkbox", "sup_puntos").check().run(); ok(at, "superficie puntos")
    for capa in ["lst_day_c_mean", "ndvi_mean", "paired_image_count"]:
        at = nuevo("Todas"); k(at, "checkbox", "sup_puntos").check().run()
        k(at, "selectbox", "sup_capa").select(capa).run(); ok(at, ("puntos con color", capa))
    import sensibilidad as SEN
    for kk in (2, 3, 4):
        at = nuevo("Todas"); k(at, "checkbox", "sen_ver").check().run()
        k(at, "radio", "sen_k").set_value(kk).run(); ok(at, ("sensibilidad", kk))
        assert any("Escenarios exploratorios" in str(w.value) for w in at.warning)
        vals = [v for v in SEN.VARIABLES if kk > 2 or not v.endswith("delta")]
        assert len(k(at, "selectbox", "sen_var").options) == len(vals)
        for v in vals:
            k(at, "selectbox", "sen_var").set_value(v).run(); ok(at, ("sensibilidad", kk, v))
        if kk > 2:
            k(at, "selectbox", "sen_var").set_value("lst_mean").run()
            k(at, "radio", "sen_soporte").set_value("comun").run(); ok(at, ("sensibilidad comun", kk))
    import optico as OPT
    at = nuevo("Todas"); k(at, "checkbox", "opt_ver").check().run(); ok(at, "optico sin escenario")
    for anio in OPT.ANIOS:
        for esc in OPT.ESCENARIOS:
            k(at, "radio", "opt_anio").set_value(anio).run(); k(at, "radio", "opt_esc").set_value(esc).run()
            for v in OPT.VARIABLES:
                k(at, "selectbox", "opt_var").set_value(v).run(); ok(at, ("optico", anio, esc, v))
            assert any("sin escenario recomendado" in str(w.value) for w in at.warning)
    at = nuevo("Todas"); k(at, "checkbox", "llu_ver").check().run(); ok(at, "lluvia por defecto")
    for anio in (2022, 2023):
        for per in ("year", "01", "07"):
            for v in ("precipitation_sum_mm", "valid_days"):
                k(at, "radio", "llu_anio").set_value(anio).run(); k(at, "selectbox", "llu_periodo").set_value(per).run()
                k(at, "radio", "llu_var").set_value(v).run(); ok(at, ("lluvia", anio, per, v))
    import cobertura_dw as DW
    at = nuevo("Todas"); k(at, "checkbox", "dw_ver").check().run(); ok(at, "dw por defecto")
    assert any("Soporte propio por mes" in str(w.value) for w in at.warning)
    for per in DW.PERIODOS:
        k(at, "selectbox", "dw_periodo").set_value(per).run()
        for tipo in DW.TIPOS:
            k(at, "radio", "dw_tipo").set_value(tipo).run(); ok(at, ("dw", per, tipo))
    for clase in DW.CLASES:
        k(at, "radio", "dw_tipo").set_value("p").run(); k(at, "selectbox", "dw_clase").set_value(clase).run(); ok(at, ("dw p", clase))
    at = nuevo("Todas"); k(at, "checkbox", "dsm_ver").check().run(); ok(at, "dsm")
    assert any("no es el terreno desnudo" in str(w.value) for w in at.warning)
    k(at, "checkbox", "dsm_encuadre").check().run(); ok(at, "dsm encuadre")
    k(at, "checkbox", "dsm_contorno").uncheck().run(); ok(at, "dsm sin contorno")
    import topografia as TOP
    at = nuevo("Todas"); k(at, "checkbox", "top_ver").check().run(); ok(at, "top sin procesamiento")
    for proc in TOP.PROCESOS:
        k(at, "radio", "top_proc").set_value(proc).run()
        for v in TOP.VARIABLES:
            k(at, "selectbox", "top_var").set_value(v).run(); ok(at, ("top", proc, v))
        assert any("Ningún procesamiento es el recomendado" in str(w.value) for w in at.warning)
    import conteos as CNT
    at = nuevo("Todas"); k(at, "checkbox", "cnt_ver").check().run(); ok(at, "cnt sin elegir")
    for datos in CNT.DATOS:
        k(at, "radio", "cnt_datos").set_value(datos).run()
        for sop in CNT.SOPORTES:
            k(at, "radio", "cnt_soporte").set_value(sop).run(); ok(at, ("cnt", datos, sop))
        assert any("no " in str(w.value) for w in at.warning)
    k(at, "radio", "cnt_datos").set_value("agua").run()
    k(at, "selectbox", "cnt_periodo_agua").set_value("2023-04").run()
    k(at, "radio", "cnt_medida").set_value("distinct_folios").run(); ok(at, "cnt agua abril 2023 folios")
    assert any("Abril 2023" in str(w.value) for w in at.info)
    at = nuevo("Todas"); k(at, "checkbox", "dw_ver").check().run()
    k(at, "checkbox", "dw_detalle").check().run(); ok(at, "dw detalle 0-6")
    assert any("Detalle individual 0–6" in str(w.value) for w in at.info)
    at = nuevo("Todas"); k(at, "selectbox", "amb_sismo").select("mmi").run()
    k(at, "selectbox", "sup_capa").select("ndvi_mean").run(); ok(at, "dos mapas de color")
    assert any("solo se muestra" in str(w.value) for w in at.warning)
    at = nuevo("IZTAPALAPA")
    for k in ["acc_esp", "acc_letra", "acc_contraste", "acc_enlaces"]:
        [c for c in at.sidebar.checkbox if c.key == k][0].check()
    at.sidebar.select_slider[0].set_value("Muy grande"); at.run(); ok(at, "accesibilidad")
    return f"{corridas} ejecuciones de la app sin errores"


if __name__ == "__main__":
    inicio = time.time()
    with redirect_stderr(io.StringIO()):
        todas = [("Entrega verificada con el lector oficial", t_entrega),
                 ("Uniones 1:1 por ID tal cual", t_uniones),
                 ("Cifras = afirmaciones del reporte", t_cifras),
                 ("Null no se convierte en cero", t_estados),
                 ("Cruce de puntos con fronteras", t_cruce),
                 ("Entregas I32 (aire) e I33 (sismo) verificadas", t_i32_i33),
                 ("Entrega I34 (superficie) verificada", t_i34),
                 ("Entrega I36 (sensibilidad) y leyendas I34 v1.1", t_i36),
                 ("Entregas I37 (Sentinel-2) e I39 (lluvia CHIRPS)", t_i37_i39),
                 ("Entrega I40 (Dynamic World)", t_i40),
                 ("Entrega I42 (altura de la superficie DSM)", t_i42),
                 ("Entrega I43 (relieve y pendiente) y leyenda I40 v1.1", t_i43_override_i40),
                 ("Corte I58: integridad I54–I57, igualdad con I54 y casos nativos", t_i58_bloque_a),
                 ("Conteos I44/I46 (seguridad, agua, DENUE) en I54", t_i46_conteos),
                 ("App completa (AppTest)", t_app)]
        solo = os.environ.get("PROBAR_SOLO")  # para correr por partes, p. ej. PROBAR_SOLO=app
        for nombre, fn in todas:
            if not solo or (solo == "app") == (fn is t_app):
                prueba(nombre, fn)
    import streamlit, folium, shapely
    cab = [f"Carto-Visor · pruebas del front · {datetime.now():%Y-%m-%d %H:%M}",
           f"Python {sys.version.split()[0]} · streamlit {streamlit.__version__} · geopandas {gpd.__version__} · "
           f"folium {folium.__version__} · shapely {shapely.__version__} · pandas {pd.__version__}",
           f"Entrega: {en.version()} · manifiesto {en.identidad()}",
           f"Complementos: {AMB.version()} · I34 rc2 (superficie) + leyendas v1.1 · I36 rc2 (sensibilidad) · I37 r06 (Sentinel-2) · I39 n01 (lluvia) · I40 r02 (Dynamic World) · I42 r01 (DSM) · I43 r01 (topografía) + leyenda I40 v1.1 · corte I58 r01 (I54–I57 verificados; bloque A)", ""]
    pie = ["", f"Resultado: {len(LOG) - FALLAS} OK, {FALLAS} fallas · {time.time() - inicio:.0f}s"]
    texto = "\n".join(cab + LOG + pie)
    destino = os.environ.get("PROBAR_LOG", "registro_pruebas.txt")
    (AQUI / "tests" / destino).write_text(texto + "\n", encoding="utf-8")
    print(texto)
    sys.exit(1 if FALLAS else 0)
