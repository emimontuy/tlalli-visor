"""Cruce exploratorio de puntos del usuario (CSV o clic) con cuadrantes y sectores SSC.
Es un cálculo del visor, sin sello del pipeline: no sigue el contrato de asignación del pipeline.
Las fronteras se reportan como ambiguas; nunca se toma la primera coincidencia."""
import geopandas as gpd
import pandas as pd


def asignar_cuadrante(df, sec, cua):
    """Cruce EXPLORATORIO del visor (sin sello del pipeline): a cada punto le asigna los cuadrantes que lo
    contienen o tocan. Si cae en una frontera se listan todos y se marca como ambiguo; no se toma la
    primera coincidencia. Si no cae en ningún cuadrante, se informa el sector o 'fuera'."""
    pts = gpd.GeoDataFrame(df.reset_index(drop=True).copy(),
                           geometry=gpd.points_from_xy(df["lon"], df["lat"]), crs=4326)
    hits = gpd.sjoin(pts[["geometry"]], cua[["nomenclatura", "sector", "zona", "alcaldia", "geometry"]],
                     how="left", predicate="intersects")
    filas = []
    for i in pts.index:
        g = hits.loc[[i]].dropna(subset=["nomenclatura"])
        if len(g) == 1:
            r = g.iloc[0]
            filas.append({"nomenclatura": r["nomenclatura"], "sector": r["sector"], "zona": r["zona"],
                          "alcaldia": r["alcaldia"], "cruce": "dentro de un cuadrante"})
        elif len(g) > 1:
            filas.append({"nomenclatura": " / ".join(g["nomenclatura"]), "sector": " / ".join(g["sector"].unique()),
                          "zona": g.iloc[0]["zona"], "alcaldia": " / ".join(g["alcaldia"].unique()),
                          "cruce": f"ambiguo: frontera entre {len(g)} cuadrantes"})
        else:
            s_hit = gpd.sjoin(pts.loc[[i], ["geometry"]], sec[["sector", "zona", "alcaldia", "geometry"]],
                              how="left", predicate="intersects").dropna(subset=["sector"])
            if len(s_hit) == 0:
                filas.append({"nomenclatura": None, "sector": None, "zona": None, "alcaldia": None,
                              "cruce": "fuera de los sectores SSC"})
            else:
                filas.append({"nomenclatura": None, "sector": " / ".join(s_hit["sector"]),
                              "zona": s_hit.iloc[0]["zona"], "alcaldia": " / ".join(s_hit["alcaldia"].unique()),
                              "cruce": ("en un sector, sin cuadrante declarado" if len(s_hit) == 1 else
                                        f"ambiguo: frontera entre {len(s_hit)} sectores")})
    return pd.concat([pts.drop(columns="geometry"), pd.DataFrame(filas, index=pts.index)], axis=1)
