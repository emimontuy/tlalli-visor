"""
Asociaciones con la distribución del inventario de paradas (OLS y GWR) — entrega vigente (I27).

Solo VISUALIZACIÓN (front). Usa las "view_bindings" del contrato analítico (activo
i22:transporte:analytical_contract) y las tablas por su ID, con los filtros que exige su contrato de
unión (lector oficial, for_map=True). No reajusta modelos ni calcula porcentajes propios.

Reglas:
  - Porcentajes: contraste para el cambio declarado de X (hoy +10 %), escala geométrica; no efecto causal.
  - Dos ideas de "soporte" que NO se mezclan:
      · rango marginal (I11): cada variable por separado, en los mapas de relación;
      · soporte conjunto I24 (casco de las variables juntas en el entrenamiento), en la validación.
  - Signo canónico: observado − estimado. Nunca "déficit" ni "exceso" de servicio.
  - Inferencia local bloqueada (blocked_calibration): sin p-valores locales ni efectos.
  - Validación: una configuración y un modelo a la vez; no se promedian.
  - Escala divergente centrada en 0 con límites numéricos; null ≠ 0.
  - Cifras (cuántos fuera de rango, quién gana) se calculan de las tablas entregadas, no se escriben a mano.
"""
import folium
import pandas as pd
import streamlit as st
from branca.colormap import LinearColormap

import entrega as en

T = "i22:transporte:"
MAPAS = {
    "Relación con los km de calles (si hubiera 10 % más)": "log_road_km_association",
    "Relación con los km de rutas de transporte (si hubiera 10 % más)": "log_trace_km_association",
    "Relación con el tamaño del área analizada (si fuera 10 % mayor)": "log_support_km2_association",
    "Paradas reales vs. cálculo · modelo general": "fit_ols",
    "Paradas reales vs. cálculo · modelo local": "fit_gwr",
    "Prueba con sectores escondidos: reales vs. predicción": "spatial_validation",
    "Grupos usados en la prueba": None,
}
TECNICO = {
    "log_road_km_association": "Asociación GWR con longitud inventariada de vialidades, contraste declarado",
    "log_trace_km_association": "Asociación GWR con longitud acumulada de trazos GTFS, contraste declarado",
    "log_support_km2_association": "Asociación GWR con área del soporte elegible, contraste declarado",
    "fit_ols": "Observado menos ajustado OLS (escala log)",
    "fit_gwr": "Observado menos ajustado GWR (escala log)",
    "spatial_validation": "Observado menos predicho en validación espacial (escala log) + soporte conjunto I24",
    None: "fold_id de la validación espacial",
}
CONFIGURACIONES = {
    "x_none": "Grupos de oeste a este (prueba base)",
    "y_none": "Grupos de sur a norte (prueba base)",
    "x_spatial_buffer": "Oeste a este, dejando espacio entre grupos",
    "y_spatial_buffer": "Sur a norte, dejando espacio entre grupos",
    "x_cook_once": "Oeste a este, revisando sectores que pesan demasiado",
    "y_cook_once": "Sur a norte, revisando sectores que pesan demasiado",
}
MODELOS = {"ols": "Modelo general (OLS): una fórmula para toda la ciudad",
           "gwr": "Modelo local (GWR): da más peso a los sectores cercanos",
           "baseline": "Promedio simple (referencia)"}
RANGO_MARGINAL = {"within_observed_marginal_range": "sí",
                  "outside_observed_marginal_range": "no (tomar con cuidado)",
                  "not_applicable_global_coefficient": "no aplica"}
COLORES = ["#5e3c99", "#f7f7f7", "#e66101"]  # morado = negativo · naranja = positivo (sin juicio de valor)
COLORES_GRUPO = ["#1b9e77", "#d95f02", "#7570b3", "#e7298a", "#66a61e"]
SOPORTE = en.CONFIG["presentacion"]["soporte_validacion_por_defecto"]


def _contrato():
    return en.documento(T + "analytical_contract")


def _binding(ident):
    return next(b for b in _contrato()["view_bindings"] if b["id"] == ident)


def _cambio():
    return float(_contrato()["relative_change_x"])


def panel():
    st.caption("Dos cálculos del equipo que buscan qué cosas van de la mano con tener más o menos paradas: más "
               "calles, más rutas o más espacio. Muestran relaciones, no causas. (Nombre técnico: modelos OLS y GWR.)")
    if not en.disponible():
        st.info("Faltan los datos de esta sección en la carpeta data/ (revisa config_visor.json).")
        return {"mapa": None}
    mapa = st.selectbox("Mapa", ["Ninguno"] + list(MAPAS), key="mo_mapa",
                        help="Dos modelos del equipo buscan qué datos van de la mano con el número de paradas. "
                             "Muestran relaciones, no causas ni faltantes de servicio. Uso interno."
                             + (f" Dato técnico: {TECNICO[MAPAS[st.session_state['mo_mapa']]]}."
                                if st.session_state.get("mo_mapa") in MAPAS else ""))
    sel = {"mapa": None if mapa == "Ninguno" else mapa, "configuracion": "x_none", "modelo": "gwr"}
    if mapa in ("Prueba con sectores escondidos: reales vs. predicción", "Grupos usados en la prueba"):
        sel["configuracion"] = st.selectbox("Cómo se armó la prueba", list(CONFIGURACIONES),
                                            format_func=CONFIGURACIONES.get,
                                            help="Seis formas de esconder grupos de sectores para probar los "
                                                 "modelos. Son los mismos sectores: no se promedian ni suman.")
        if mapa.startswith("Prueba"):
            sel["modelo"] = st.radio("Modelo", list(MODELOS), index=1, format_func=MODELOS.get)
    return sel


def _datos(sel):
    """(tabla filtrada para el mapa, valores de toda la familia para fijar la escala)."""
    ident = MAPAS[sel["mapa"]]
    if ident is None:
        t = en.para_mapa(T + "validation_residuals", {"configuration": sel["configuracion"], "model": "ols"})
        return t.assign(valor=t["fold_id"].astype(float)), None
    b = _binding(ident)
    filtros = dict(b.get("filters", {}))
    if "required_single_value_filters" in b:
        filtros.update({"configuration": sel["configuracion"], "model": sel["modelo"]})
    t = en.para_mapa(T + b["table_id"], filtros)
    # escala común: toda la tabla del mismo modelo/predictor (todas las configuraciones)
    todo = en.tabla(T + b["table_id"])
    for k, v in filtros.items():
        if k != "configuration":
            todo = todo[todo[k] == v]
    return t.assign(valor=t[b["value_field"]]), todo[b["value_field"]].dropna()


def coropleta(m, sel, area=None):
    if not sel["mapa"]:
        return
    t, todo = _datos(sel)
    g = en.capa(T + "sectors:geojson")[["feature_id", "unit_name", "geometry"]]
    g = g.merge(t, left_on="feature_id", right_on="unit_id", how="left")  # unión por ID tal cual
    ident = MAPAS[sel["mapa"]]
    if ident == "spatial_validation":
        s = en.para_mapa("i24:transporte:support_units", {"configuration": sel["configuracion"],
                                                          "support_set": SOPORTE})
        s = s[["unit_id", "hull_state", "joint_only_extrapolation", "marginal_outside_count"]]
        g = g.merge(s, on="unit_id", how="left")
    g = en.filtrar(g, "sectors", area)
    if g.empty:
        return
    if ident is None:
        g["grupo"] = g["fold_id"]
        campos, alias = ["unit_name", "grupo"], ["Sector", "Grupo escondido en la prueba"]
        color = lambda v: en.COLOR_NULO if v is None else COLORES_GRUPO[int(v) % 5]
    else:
        b = _binding(ident)
        a = float(todo.abs().max())
        escala = LinearColormap(COLORES, vmin=-a, vmax=a)
        if b["unit"] == "percent":
            ols = en.tabla(T + "associations", {"model": "ols", "predictor": b["filters"]["predictor"]}).iloc[0]
            g["valor_txt"] = g["valor"].map(lambda v: "sin dato (null)" if pd.isna(v) else f"{v:+.2f} %")
            g["ols_txt"] = f"{ols['association_pct_at_declared_change']:+.2f} %"
            g["coef_txt"] = g["coefficient_standardized"].map(lambda v: "—" if pd.isna(v) else f"{v:+.3f}")
            g["rango"] = g["scenario_support_state"].map(RANGO_MARGINAL).fillna("—")
            campos = ["unit_name", "valor_txt", "ols_txt", "rango", "coef_txt"]
            alias = ["Sector", "Cambio en el cálculo de paradas (modelo local)",
                     "Mismo cálculo para toda la ciudad (modelo general)",
                     "¿Dentro del rango observado de esta variable? (criterio marginal I11)",
                     "Dato técnico: coeficiente por una SD de ln(X)"]
            escala.caption = f"Cambio del cálculo: {-a:.2f} % a +{a:.2f} %"
        else:
            g["valor_txt"] = g["valor"].map(lambda v: "sin dato (null)" if pd.isna(v) else (
                f"más paradas de las calculadas ({v:+.3f})" if v > 0 else
                f"menos paradas de las calculadas ({v:+.3f})" if v < 0 else "igual al cálculo (0)"))
            g["obs"] = g["observed_count"].map(lambda v: "—" if pd.isna(v) else f"{v:,.0f}")
            campos, alias = ["unit_name", "obs", "valor_txt"], \
                ["Sector", "Paradas registradas", "Diferencia (escala logarítmica)"]
            if ident == "spatial_validation":
                g["grupo"] = g["fold_id"].fillna("—")
                g["soporte_txt"] = [
                    "—" if pd.isna(h) else ("dentro" if h == "inside" else
                                            "fuera, solo al revisar las variables juntas" if j else "fuera")
                    for h, j in zip(g["hull_state"], g["joint_only_extrapolation"])]
                campos += ["grupo", "soporte_txt"]
                alias += ["Grupo escondido en la prueba",
                          "¿Dentro de lo que el modelo vio al entrenar? (soporte conjunto I24)"]
            escala.caption = f"Real − calculado (log): −{a:.2f} a +{a:.2f}"
        color = lambda v: en.COLOR_NULO if v is None else escala(v)
    folium.GeoJson(
        g[campos + ["valor", "geometry"]], name=sel["mapa"],
        style_function=lambda f: {"fillColor": color(f["properties"]["valor"]), "fillOpacity": 0.7,
                                  "color": "#444", "weight": 0.6},
        highlight_function=lambda f: {"weight": 2.5, "color": "#111"},
        tooltip=folium.GeoJsonTooltip(campos, aliases=alias),
    ).add_to(m)
    if ident is not None:
        escala.add_to(m)
    en.leyenda_estados(m)


def notas(sel, n_visibles):
    if not sel["mapa"]:
        return
    ident = MAPAS[sel["mapa"]]
    reglas = _contrato()["display_rules"]
    n_total = len(en.capa(T + "sectors:geojson"))
    cambio = f"{_cambio() * 100:.0f} %"
    if ident and ident.endswith("_association"):
        b = _binding(ident)
        a = en.tabla(T + "associations", {"model": "gwr", "predictor": b["filters"]["predictor"]})
        fuera = int((a["scenario_support_state"] == "outside_observed_marginal_range").sum())
        st.caption(f"**Cómo leerlo:** imagina dos versiones del mismo sector iguales en todo, excepto que una tiene "
                   f"{cambio} más de la variable elegida. El mapa muestra cuánto cambia el número de paradas que "
                   "calcula el modelo entre esas dos versiones. Naranja = el cálculo sube; morado = baja.")
        st.caption(f"Ojo: es una relación, no una causa. En {fuera} sector(es) el valor de esta variable es más alto o "
                   "más bajo que en el resto de la ciudad, así que el cálculo ahí es menos confiable. "
                   f"(Detalle técnico: criterio marginal I11, distinto del soporte conjunto I24; {reglas['percent_legend']}.)")
    elif ident in ("fit_ols", "fit_gwr"):
        st.caption("**Cómo leerlo:** compara las paradas registradas con las que calcula el modelo para ese sector. "
                   "Naranja = hay más paradas de las calculadas; morado = hay menos. Blanco = casi igual.")
        st.caption("Ojo: no quiere decir que sobren o falten paradas; solo que ese sector no se parece al resto. "
                   "(Detalle técnico: observado menos ajustado, en escala logarítmica.)")
    elif ident == "spatial_validation":
        s = en.para_mapa("i24:transporte:support_units", {"configuration": sel["configuracion"],
                                                          "support_set": SOPORTE})
        fuera = int((s["hull_state"] == "outside").sum())
        conj = int(s["joint_only_extrapolation"].fillna(False).sum())
        st.caption("**Cómo leerlo:** para probar los modelos, se escondieron algunos sectores, se calculó el modelo "
                   "sin ellos y luego se le pidió adivinarlos. Naranja = hay más paradas de las que adivinó; "
                   "morado = menos.")
        st.caption(f"En esta prueba, {fuera} de {len(s)} sectores eran distintos a todo lo que el modelo había visto, "
                   f"así que ahí adivinó a ciegas ({conj} de ellos solo se notan al ver varias variables juntas). Eso no "
                   "quiere decir que les falten paradas. (Detalle técnico: soporte conjunto I24.)")
    else:
        st.caption("**Cómo leerlo:** para la prueba, los sectores se dividieron en grupos y se escondió uno a la "
                   "vez. Los colores solo distinguen grupos; no significan nada más.")
    if n_visibles < n_total:
        st.caption(f"Estás viendo {n_visibles} de {n_total} sectores. Los cálculos se hicieron con los {n_total}; "
                   "filtrar el mapa no los cambia.")
    estado = en.entrega().index["readiness"]["gwr_local_inference"]
    st.caption(f"Un color más fuerte no prueba que la diferencia sea importante. (Detalle técnico: inferencia "
               f"local {estado}, sin p-valores locales.) Entrega {en.version()} · uso interno, no publicable.")

    with st.expander("¿Qué modelo adivina mejor?"):
        c = en.tabla(T + "validation_comparisons")
        st.dataframe(pd.DataFrame({
            "Cómo se armó la prueba": c["configuration"].map(CONFIGURACIONES),
            "Modelo general (OLS)": c["rmse_ols_log"].round(4),
            "Modelo local (GWR)": c["rmse_gwr_log"].round(4),
            "Promedio simple": c["rmse_baseline_log"].round(4),
            "Se equivocó menos": c["descriptive_lower_rmse"].map({"ols": "General", "gwr": "Local",
                                                                  "baseline": "Promedio"}),
        }), hide_index=True)
        g = en.documento(T + "evidence_gwr")
        gana = c["descriptive_lower_rmse"].value_counts()
        st.caption("Los números son el error típico al adivinar sectores escondidos: menor es mejor. Están en escala "
                   "logarítmica, así que no son paradas ni porcentajes. Son las mismas zonas probadas de varias "
                   "formas: no se promedian. No mezclar con los modelos de conteo (otra escala). "
                   f"AICc del ajuste: OLS {g['global_aicc_same_response']:.3f} · GWR {g['aicc']:.3f}.")
        st.markdown(f"**En corto:** los dos modelos adivinan mucho mejor que el promedio simple, pero ninguno gana "
                    f"siempre: el local gana en {gana.get('gwr', 0)} de {len(c)} pruebas y el general en "
                    f"{gana.get('ols', 0)}, siempre por poco.")
