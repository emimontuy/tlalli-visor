"""Genera MANIFIESTO_CONSUMO.json: qué paquetes, activos, rutas y huellas SHA256 usa el visor.
Uso: python tests/generar_manifiesto.py  (desde la carpeta Cartovisor)."""
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

AQUI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AQUI))
import entrega as en  # noqa: E402

ACTIVOS = [
    "i22:transporte:sectors:geojson", "i22:transporte:boroughs:geojson", "i22:transporte:support_sectors:geojson",
    "i22:transporte:stops:geojson", "i22:transporte:sectors_actions", "i22:transporte:boroughs_actions",
    "i22:transporte:sectors_assignments", "i22:transporte:associations", "i22:transporte:fit_diagnostics",
    "i22:transporte:validation_residuals", "i22:transporte:validation_comparisons",
    "i22:transporte:analytical_contract", "i22:transporte:evidence_gwr", "i24:transporte:support_units",
    "i22:scall:sectors:geojson", "i22:scall:boroughs:geojson", "i22:scall:sectors_periods",
]


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


d = en.entrega()
ix = d.index
salida = {
    "generado": datetime.now().isoformat(timespec="seconds"),
    "visor": "Carto-Visor front (Emilio)",
    "comando_arranque": "streamlit run carto_visor.py",
    "configuracion": {"archivo": "config_visor.json", "sha256": sha(AQUI / "config_visor.json")},
    "entrega_pipeline": {
        "release": ix["release"], "carpeta": en.CONFIG["entrega_pipeline"]["carpeta"],
        "manifiesto_sha256": en.identidad(), "zip": en.CONFIG["entrega_pipeline"]["zip_origen"],
        "zip_sha256": en.CONFIG["entrega_pipeline"]["zip_sha256"], "package_lock": ix["package_lock"],
        "lector": {"archivo": "lector_i27.py", "sha256": sha(AQUI / "lector_i27.py"),
                   "igual_al_entregado": sha(AQUI / "lector_i27.py") == sha(en.RAIZ / "lector_i27.py")},
    },
    "activos_usados": [{"id": a, "resolved_path": d.assets[a]["resolved_path"], "sha256": d.assets[a]["sha256"],
                        "join": d.assets[a].get("join")} for a in ACTIVOS],
    "reportes_usados": {c: {"path": p["content"], "sha256": d.manifest[p["content"]]}
                        for c, p in ix["case_paths"].items()},
    "entregas_separadas": {},
    "codigo": {},
}
import ambiente as amb  # noqa: E402
import superficie as sup  # noqa: E402
usados = {"entrega_i32": ["monthly.geojson", "stations_reference.geojson", "no2_cells.geojson", "context.csv",
                          "monthly_qa.json", "catalog.json", "contract.json"],
          "entrega_i33": ["mmi.tif", "pga.tif", "pgv.tif", "legends.json", "grid.json", "epicenter.geojson",
                          "footprint.geojson", "qa.json", "catalog.json", "contract.json"],
          "entrega_i34": ["paired_image_count.tif", "lst_day_c_mean.tif", "ndvi_mean.tif",
                          "paired_valid_area_fraction_mean.tif", "eligible_coverage_image_count.tif",
                          "any_coverage_image_count.tif", "observed_cell_centers.geojson", "regional_footprint.geojson",
                          "cells.csv", "legends.json", "grid.json", "qa.json", "catalog.json", "contract.json"],
          "entrega_i36": ["catalog.json", "contract.json", "grid.json", "summary.json", "statistics.json",
                          "comparisons.csv"] + sorted(json.loads((AQUI / "data/entrega_i36/catalog.json").read_text())
                                                      and [l["path"] for l in json.loads((AQUI / "data/entrega_i36/catalog.json").read_text())["layers"]
                                                           if l["role"] != "qa"]),
          "leyendas_i34_v1_1": ["legends_I34_v1_1.json", "legend_override_contract.json"],
          "entrega_i37": ["CATALOGO_CAPAS.json", "CONTRATO_FRONTEND.md", "ESTADO_ACTUAL.json",
                          "referencia/cdmx_INEGI_diciembre_2025.geojson", "qa/COBERTURA_CDMX.json"]
                         + [l["path"] for l in json.loads((AQUI / "data/entrega_i37/CATALOGO_CAPAS.json").read_text())["layers"]],
          "entrega_i39": ["capas/CATALOGO.json", "LEYENDAS.json", "QA.json", "CONTRATO_CONSUMO.md",
                          "CDMX_referencia_diciembre2025.geojson"]
                         + ["capas/" + l["file"] for l in json.loads((AQUI / "data/entrega_i39/capas/CATALOGO.json").read_text())],
          "entrega_i40": ["CATALOGO_FRONTEND.json", "CONTRATO_FRONTEND.md", "LEYENDAS.json",
                          "referencia/CDMX_INEGI_diciembre2025.geojson"]
                         + [l["file"] for l in json.loads((AQUI / "data/entrega_i40/CATALOGO_FRONTEND.json").read_text())["layers"]],
          "entrega_i42": ["CATALOGO.json", "CONTRATO_FRONTEND.json", "LEYENDAS.json", "contexto/CDMX_solo_geometria.geojson",
                          "licencia/AVISOS.md"]
                         + [l["file"] for l in json.loads((AQUI / "data/entrega_i42/CATALOGO.json").read_text())["layers"]],
          "entrega_i43": ["CATALOGO_FRONTEND.json", "CONTRATO_FRONTEND.json", "LEYENDAS.json", "licencia/AVISOS.md"]
                         + [l["file"] for l in json.loads((AQUI / "data/entrega_i43/CATALOGO_FRONTEND.json").read_text())["layers"]],
          "leyendas_i40_v1_1": ["LEYENDAS_I40_v1_1_OVERRIDE.json", "QA_ESCALA_I40.json"]}
salida["entregas_complemento"] = {}
for k, archivos in usados.items():
    c = amb.CONFIG[k]
    base = AQUI / c["carpeta"]
    salida["entregas_complemento"][k] = {
        "release": c["release_esperado"], "carpeta": c["carpeta"], "manifiesto_sha256": sha(base / "MANIFIESTO.json"),
        "zip": c["zip_origen"], "zip_sha256": c["zip_sha256"],
        "verificacion": "SHA-256 de cada archivo contra MANIFIESTO.json, catálogo = manifiesto, banderas en false",
        "archivos_usados": {a: sha(base / a) for a in archivos}}
salida["entregas_complemento"]["nota"] = "I30 ya no se dibuja: viaja como antecedente dentro de I32/I33 (inputs/)."
for nombre, carpeta, patron in [("handoff_v1", "data/seguridad_y_transporte", ["capas/sectores_diagnostico.geojson",
                                 "capas/cuadrantes_diagnostico.geojson", "capas/trazos_gtfs.geojson",
                                 "insumos/ssc_cross_summary.json", "insumos/ssc_cross_qa.json"]),
                                ("vialidades_ligeras_v1", "data/vialidades", None)]:
    base = AQUI / carpeta
    archivos = patron or sorted(str(p.relative_to(base)) for p in (base / "datos" / "capas").glob("09*.geojson"))
    salida["entregas_separadas"][nombre] = {f"{carpeta}/{a}": sha(base / a) for a in archivos if (base / a).exists()}
for p in sorted(AQUI.glob("*.py")) + sorted((AQUI / "tests").glob("*.py")) + [AQUI / "requirements.txt"]:
    salida["codigo"][str(p.relative_to(AQUI))] = sha(p)
destino = AQUI / "tests" / "MANIFIESTO_CONSUMO.json"
destino.write_text(json.dumps(salida, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"{destino.name}: {len(ACTIVOS)} activos, {sum(len(v) for v in salida['entregas_separadas'].values())} "
      f"archivos de entregas separadas, {len(salida['codigo'])} archivos de código")
