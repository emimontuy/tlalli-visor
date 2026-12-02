"""
Conteos registrados por unidad: aperturas de seguridad, reportes de encharcamiento y establecimientos DENUE
(familias I44/I46 dentro del consumo consolidado I54 r01; límites I53; corte I58 r01).

Solo VISUALIZACIÓN (front). No recalcula ni repara datos: lee CONTEOS_POR_UNIDAD.csv y BALANCES_PARA_FRONTEND.csv
tal cual y une con las geometrías por clave exacta (support, unit_id ↔ properties.cvegeo), como texto.
Antes de mostrar verifica el MANIFIESTO de I54 y el SHA-256 y tamaño de cada archivo que usa esta sección.

Reglas del contrato que se respetan:
  - Tres soportes separados (AGEB 2020, alcaldía 2020 y alcaldía de referencia 2025); nunca se mezclan ni se suman.
  - SIN_ASIGNACION no se dibuja: se muestra al lado del mapa con el total registrado y la parte cartografiada.
  - Fila ausente = desconocido (gris), nunca cero. Cero = cero registros seleccionados, no cero eventos.
  - Agua: reportes únicos (id_reporte) de la categoría Encharcamiento; folios distintos solo como sensibilidad y
    no aditivos. Aviso de abril 2023 visible también en el anual 2023.
  - Seguridad: aperturas de ROBO A TRANSEÚNTE EN VÍA PÚBLICA CON Y SIN VIOLENCIA por fecha_inicio; 488 sin
    coordenada que no se reasignan por nombre de alcaldía.
  - DENUE: tres ediciones (mayo 2022, nov 2022, nov 2023) de establecimientos; no es serie mensual.
  - No hay denominador ni tasas: no es riesgo, incidencia ni exposición. Datum de agua/seguridad sin confirmar.
  - Escala de color: lineal de 0 al percentil 95 de la vista elegida; arriba solo satura el color. Es una elección de presentación del visor (el
    contrato no fija escala); no clasifica ni marca umbrales.
  - Dibujo: geometría AGEB simplificada solo para dibujar (≈20 m, coordenadas a 5 decimales); la consulta usa la geometría original.
Uso interno: ui_verified=false, scientific_eligible=false, sin publicación.
"""
import csv
import hashlib
import json
from pathlib import Path

import folium
import streamlit as st

AQUI = Path(__file__).parent
CONFIG = json.loads((AQUI / "config_visor.json").read_text(encoding="utf-8"))
RAIZ = AQUI / CONFIG["entrega_i54"]["carpeta"]
R46 = "familias/I46/resultados/"
ARCHIVOS = {"conteos": R46 + "CONTEOS_POR_UNIDAD.csv", "balances": "BALANCES_PARA_FRONTEND.csv",
            "asignacion": R46 + "ASIGNACION_RESUMEN.csv", "contrato46": "familias/I46/CONTRATO_CONSUMO.json",
            "leyendas46": "familias/I46/LEYENDAS.json", "contrato44": "familias/I44/CONTRATO_CONSUMO.json",
            "uniones": "UNIONES_AUTORIZADAS.json", "nombres": "familias/I44/ALCALDIAS_REFERENCIA.geojson",
            "calendario_agua": "familias/I53/AGUA_CALENDARIO_MENSUAL.csv",
            "ageb2020": R46 + "AGEB_2020.geojson", "mun2020": R46 + "ALCALDIAS_2020.geojson",
            "mun2025ref": R46 + "ALCALDIAS_REFERENCIA_2025.geojson"}
DATOS = {"seguridad": "Robos a peatones en la calle (carpetas abiertas)",
         "agua": "Reportes de encharcamiento",
         "denue": "Negocios registrados (DENUE)"}
EDICIONES = {"denue_0522": "Edición mayo 2022", "denue_1122": "Edición noviembre 2022",
             "denue_1123": "Edición noviembre 2023"}
SOPORTES = {"ageb2020": "Zonas pequeñas del censo (AGEB 2020)", "mun2020": "Alcaldías (límites del censo 2020)",
            "mun2025ref": "Alcaldías (límites de referencia 2025)"}
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]
PALETA = ["#eff3ff", "#bdd7e7", "#6baed6", "#3182bd", "#08519c"]  # elección del visor (contrato sin escala)
SATURA = 95  # percentil de la vista que toma el color más oscuro; arriba solo satura el color (el clic da el valor)


def disponible():
    return (RAIZ / "MANIFIESTO.json").exists()


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def identidad():
    return _sha(RAIZ / "MANIFIESTO.json")


@st.cache_resource(show_spinner="Verificando conteos I44/I46 (huellas del consumo I54)…")
def _verificado(ident):
    if ident != CONFIG["entrega_i54"]["manifiesto_sha256"]:
        raise ValueError("El MANIFIESTO de I54 no coincide con config_visor.json")
    m = {f["path"]: f for f in json.loads((RAIZ / "MANIFIESTO.json").read_text(encoding="utf-8"))["files"]}
    for ruta in ARCHIVOS.values():
        f, p = m.get(ruta), RAIZ / ruta
        if f is None or not p.is_file() or p.stat().st_size != f["bytes"] or _sha(p) != f["sha256"]:
            raise ValueError("Archivo alterado o ausente en I54: " + ruta)
    lee = lambda k: json.loads((RAIZ / ARCHIVOS[k]).read_text(encoding="utf-8"))
    c46, c44, uni = lee("contrato46"), lee("contrato44"), lee("uniones")
    for fuente in (c46, c44, uni):
        for b in ("scientific_eligible", "ui_verified", "public_release_authorized"):
            if fuente.get(b) is not False:
                raise ValueError(f"I54/I44/I46: {b} debería ser false")
    if uni["count_table"]["keys"] != ["dataset", "period", "support", "unit_id"] or \
            uni["count_table"]["geometry_key"] != "properties.cvegeo":
        raise ValueError("Uniones autorizadas distintas a las integradas; revisar contrato")
    conteos = {}  # (dataset, period, support) -> {unit_id: (records, folios)}
    with open(RAIZ / ARCHIVOS["conteos"], encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["scientific_eligible"] != "False":
                raise ValueError("Fila de conteos con scientific_eligible distinto de False")
            clave = (r["dataset"], r["period"], r["support"])
            if r["unit_id"] in conteos.setdefault(clave, {}):
                raise ValueError("Clave duplicada en CONTEOS_POR_UNIDAD: " + str(clave + (r["unit_id"],)))
            conteos[clave][r["unit_id"]] = (None if r["records"] == "" else int(r["records"]),
                                            None if r["distinct_folios"] == "" else int(r["distinct_folios"]),
                                            r["coordinate_reference"])
    if sum(len(v) for v in conteos.values()) != c46["table"]["rows"]:
        raise ValueError("Número de filas distinto al contrato I46")
    with open(RAIZ / ARCHIVOS["balances"], encoding="utf-8") as fh:
        balances = {(r["dataset"], r["period"], r["support"]): r for r in csv.DictReader(fh)}
    with open(RAIZ / ARCHIVOS["asignacion"], encoding="utf-8") as fh:
        asignacion = list(csv.DictReader(fh))
    with open(RAIZ / ARCHIVOS["calendario_agua"], encoding="utf-8") as fh:
        calendario = {r["month"]: r for r in csv.DictReader(fh)}
    nombres = {f["properties"]["unit_id"]: f["properties"]["unit_name"] for f in lee("nombres")["features"]}
    return {"conteos": conteos, "balances": balances, "asignacion": asignacion, "calendario": calendario,
            "nombres": nombres, "leyendas": lee("leyendas46"), "contrato": c46}


def _d():
    return _verificado(identidad())


def version():
    return "I54_r01 (familias I44/I46/I53)"


def aviso_version():
    if disponible() and identidad() != CONFIG["entrega_i54"]["manifiesto_sha256"]:
        st.warning("El consumo I54 en data/ no coincide con config_visor.json. Revisa su versión y contrato.")


@st.cache_resource(show_spinner="Cargando geometrías…")
def _geometrias(ident, soporte):
    """Geometría original (para la consulta) y una copia simplificada solo para dibujar."""
    from shapely.geometry import shape, mapping
    from shapely.strtree import STRtree
    _verificado(ident)
    gj = json.loads((RAIZ / ARCHIVOS[soporte]).read_text(encoding="utf-8"))
    ids = [f["properties"]["cvegeo"] for f in gj["features"]]
    if len(set(ids)) != len(ids) or not all(isinstance(i, str) for i in ids):
        raise ValueError(f"Claves cvegeo duplicadas o no texto en {soporte}")
    geoms = [shape(f["geometry"]) for f in gj["features"]]
    import shapely
    tol = 0.0002 if soporte == "ageb2020" else 0.00005  # ≈20 m / 5 m, solo para dibujar
    dibujo = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"unit_id": i},
         "geometry": mapping(shapely.set_precision(g.simplify(tol, preserve_topology=True), 1e-5))}
        for i, g in zip(ids, geoms)]}
    return ids, geoms, STRtree(geoms), dibujo


def _periodos(dataset):
    if dataset == "denue":
        return list(EDICIONES)
    return sorted({p for (d, p, _) in _d()["conteos"] if d == dataset})


def _etq_periodo(p):
    if p in EDICIONES:
        return EDICIONES[p]
    if len(p) == 4:
        return f"Año {p} (completo)"
    return f"{MESES[int(p[5:]) - 1]} {p[:4]}"


def panel():
    vacio = {"capa": None}
    if not disponible():
        st.info("Faltan los datos de esta sección en la carpeta data/ (revisa config_visor.json).")
        return vacio
    st.caption("Cuántos robos a peatones se denunciaron, cuántos encharcamientos se reportaron o cuántos negocios hay "
               "en cada zona. Son registros oficiales: no miden el riesgo ni todo lo que pasó.")
    if not st.checkbox("Ver conteos por zona", False, key="cnt_ver"):
        return vacio
    datos = st.radio("Qué contar", list(DATOS), index=None, format_func=DATOS.get, key="cnt_datos")
    if datos is None:
        st.caption("Elige qué contar para ver el mapa.")
        return vacio
    periodos = _periodos(datos)
    periodo = st.selectbox("Edición" if datos == "denue" else "Periodo", periodos, format_func=_etq_periodo,
                           key=f"cnt_periodo_{datos}")
    soporte = st.radio("Tamaño de las zonas", list(SOPORTES), format_func=SOPORTES.get, key="cnt_soporte",
                       help="Son tres formas de dividir la ciudad; no se mezclan ni se suman. Las zonas del censo "
                            "(AGEB) son pequeñas, de unas cuantas manzanas, y no cubren las partes rurales.")
    medida = "records"
    if datos == "agua":
        medida = st.radio("Medida", ["records", "distinct_folios"], key="cnt_medida",
                          format_func={"records": "Reportes (cada reporte cuenta una vez) · principal",
                                       "distinct_folios": "Folios distintos · comparación, no se suman"}.get)
    contorno = st.checkbox("Mostrar el borde de las alcaldías", soporte == "ageb2020", key="cnt_contorno")
    dataset = periodo if datos == "denue" else datos
    return {"capa": (dataset, periodo, soporte), "datos": datos, "medida": medida, "contorno": contorno}


def nombre_mapa(sel):
    if not sel.get("capa"):
        return None
    _, periodo, soporte = sel["capa"]
    return f"{DATOS[sel['datos']]} · {_etq_periodo(periodo)} · {SOPORTES[soporte]}"


def _valores(sel):
    tabla = _d()["conteos"].get(sel["capa"], {})
    k = 0 if sel["medida"] == "records" else 1
    return {u: v[k] for u, v in tabla.items() if u != "SIN_ASIGNACION"}


def dibujar(m, sel):
    if not sel.get("capa"):
        return
    from branca.colormap import LinearColormap
    _, _, soporte = sel["capa"]
    ids, _, _, dibujo = _geometrias(identidad(), soporte)
    val = _valores(sel)
    import numpy as np
    vals = [v for v in val.values() if v is not None]
    maximo = max(vals + [1])
    tope = max(1, int(np.ceil(np.percentile(vals, SATURA)))) if vals else 1
    cm = LinearColormap(PALETA, vmin=0, vmax=tope)
    nodata = _d()["leyendas"]["nodata"]
    medida = "reportes" if sel["medida"] == "records" and sel["datos"] == "agua" else \
        "folios distintos" if sel["medida"] == "distinct_folios" else \
        "negocios" if sel["datos"] == "denue" else "robos denunciados"
    cm.caption = f"{medida} por unidad · {tope:,} o más = más oscuro (máx. {maximo:,})"
    nombres = _d()["nombres"]
    dibujo = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": f["geometry"], "properties": dict(f["properties"])} for f in dibujo["features"]]}
    for f in dibujo["features"]:
        u = f["properties"]["unit_id"]
        v = val.get(u)
        f["properties"]["valor"] = "sin fila (desconocido, no cero)" if v is None else f"{v:,}"
        f["properties"]["nombre"] = nombres.get(u, nombres.get(u[:5], "")) if soporte != "ageb2020" else \
            f"AGEB en {nombres.get(u[:5], u[:5])}"
    folium.GeoJson(
        dibujo, name=nombre_mapa(sel),
        style_function=lambda f: {"fillColor": nodata if val.get(f["properties"]["unit_id"]) is None
                                  else cm(min(val[f["properties"]["unit_id"]], tope)),
                                  "color": _d()["leyendas"]["geometry_outline"], "weight": 0.3 if soporte == "ageb2020" else 1,
                                  "fillOpacity": 0.8},
        tooltip=folium.GeoJsonTooltip(["unit_id", "nombre", "valor"], aliases=["Clave", "Unidad", medida.capitalize()]),
    ).add_to(m)
    cm.add_to(m)
    if sel.get("contorno") and soporte == "ageb2020":
        _, _, _, mun = _geometrias(identidad(), "mun2020")
        folium.GeoJson(mun, name="Alcaldías 2020 (referencia)",
                       style_function=lambda f: {"color": "#111", "weight": 1.2, "dashArray": "4 3", "fillOpacity": 0}).add_to(m)


def consulta(lat, lon, sel):
    """Unidad que contiene el punto, en la geometría original del soporte elegido."""
    if not sel.get("capa"):
        return None
    from shapely.geometry import Point
    dataset, periodo, soporte = sel["capa"]
    ids, geoms, arbol, _ = _geometrias(identidad(), soporte)
    p = Point(lon, lat)
    dentro = [i for i in arbol.query(p) if geoms[i].covers(p)]
    if len(dentro) != 1:
        return {"fuera": True} if not dentro else {
            "fuera": False, "cuadro": "frontera entre unidades",
            "filas": [("Unidad", "el punto cae en el borde de dos unidades; acércate y vuelve a hacer clic", "")]}
    u = ids[dentro[0]]
    fila = _d()["conteos"].get(sel["capa"], {}).get(u)
    nombres = _d()["nombres"]
    filas = [("Clave de la zona", u, ""),
             ("Alcaldía", nombres.get(u[:5], "—"), ""),
             ("Tipo de zona", SOPORTES[soporte], ""), ("Periodo", _etq_periodo(periodo), "")]
    if fila is None:
        filas.append(("Registros", "no hay dato para esta zona (no es cero)", ""))
    else:
        etq = "Negocios registrados" if sel["datos"] == "denue" else \
            "Reportes de encharcamiento" if sel["datos"] == "agua" else "Robos a peatones denunciados"
        filas.append((etq, f"{fila[0]:,}" if fila[0] is not None else "sin dato", ""))
        if sel["datos"] == "agua":
            filas.append(("Folios distintos (solo comparación; no se suman)",
                          f"{fila[1]:,}" if fila[1] is not None else "sin dato", ""))
        filas.append(("Coordenadas de la fuente", {"WGS84_declared": "WGS84 declarado por la fuente",
                                                     "WGS84_assumed_unconfirmed": "WGS84 supuesto, sin confirmar"}
                      .get(fila[2], fila[2]), ""))
    return {"fuera": False, "cuadro": u, "filas": filas}


def notas(sel):
    if not sel.get("capa"):
        return
    dataset, periodo, soporte = sel["capa"]
    b = _d()["balances"].get((dataset, periodo, soporte))
    if sel["datos"] == "seguridad":
        st.warning("**Son denuncias registradas (carpetas abiertas), no todos los robos que pasaron ni qué tan peligrosa "
                   "es una zona.** Mucha gente no denuncia. Tipo de delito exacto: ROBO A TRANSEÚNTE EN VÍA PÚBLICA "
                   "CON Y SIN VIOLENCIA, contado por la fecha en que se abrió la carpeta. 488 denuncias de 2022–2023 "
                   "no traen ubicación y no se asignaron a ninguna zona.")
    elif sel["datos"] == "agua":
        st.warning("**Son reportes de encharcamiento que recibió SACMEX, no todas las inundaciones ni el riesgo de una "
                   "zona.** Cada reporte cuenta una vez. Los «folios distintos» son solo para comparar y no se suman "
                   "entre meses ni zonas.")
        if periodo in ("2023", "2023-04"):
            a = _d()["calendario"]["2023-04"]
            st.info(f"**Abril 2023 está incompleto:** ese mes la fuente casi no tiene registros de nada "
                    f"({int(a['all_category_raw_rows']):,} filas de todos los tipos), hay {a['days_without_any_rows']} "
                    "días sin ningún registro y cero encharcamientos. No sabemos si fue una falla al capturar los "
                    "datos, así que no quiere decir que no hubo encharcamientos. El total de 2023 incluye ese mes.")
    else:
        st.warning("**Son los negocios registrados en el directorio del INEGI (DENUE) en esa fecha, no empleos.** Si "
                   "comparas dos ediciones, la diferencia no son negocios que abrieron o cerraron.")
    if b:
        no_cart = int(b["unassigned_total"])
        st.markdown(f"**En esta vista:** {int(b['recorded_total']):,} registros en total · "
                    f"{int(b['mapped_total']):,} en el mapa · **{no_cart:,} sin ubicación en ninguna zona** "
                    f"(no se dibujan, pero existen).")
    st.caption("**Cómo leerlo:** cada zona muestra cuántos registros caen dentro de ella en el periodo elegido. "
               "Ojo: no son tasas. Una zona con más gente o más negocios suele tener más registros, así que más "
               "color no quiere decir más peligro. Gris = no hay dato para esa zona (no es cero). La ubicación de "
               "robos y encharcamientos es aproximada: un punto cerca del borde puede caer en la zona de al lado. "
               "El color más oscuro empieza en el 5 % de zonas con más registros; haz clic para ver el número "
               "exacto. Los colores cambian con cada selección, así que no compares colores entre vistas. Los "
               "bordes se dibujan simplificados (unos 20 m); el clic usa el borde original.")
    st.caption(f"Fuente: Fiscalía de la CDMX (denuncias), SACMEX (reportes), INEGI (DENUE y Marco Geoestadístico "
               f"2020), procesados por el equipo · entrega {version()} · uso interno, no publicable.")
