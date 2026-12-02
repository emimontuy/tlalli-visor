"""
Pestañas "Infórmate" y "Solicita y opina" del Carto-Visor.

Siguen la clase de accesibilidad (20-nov-2026):
  - Arquitectura por intención del usuario: Consulta (mapa) · Infórmate · Solicita y opina.
    ("Tramita" no aplica: el visor no ofrece trámites.)
  - Respuesta corta + respuesta detallada (como Support de Google).
  - Retroalimentación: las opiniones se guardan en opiniones/opiniones.csv, solo en esta computadora.
  - Lenguaje humano y sencillo.
"""
import csv
from datetime import datetime
from pathlib import Path

import streamlit as st

OPINIONES = Path(__file__).parent / "opiniones" / "opiniones.csv"

PREGUNTAS = [
    ("¿Qué es el Carto-Visor?",
     "Un mapa de la Ciudad de México que junta en un solo lugar datos de seguridad, transporte, contaminación, "
     "calor, áreas verdes, lluvia y terreno.",
     "Es un proyecto académico del Tec de Monterrey (Diseño e implementación de innovaciones públicas, Gpo 501) "
     "para el reto de la ADIP. Los datos los prepara el equipo con su propio procesamiento y este visor solo los "
     "muestra: no los cambia ni los recalcula. Es de uso interno; los datos todavía no están autorizados para "
     "publicarse."),
    ("¿Cómo lo uso? (visita guiada)",
     "1) Elige una zona a la izquierda. 2) Abre un tema y prende un mapa. 3) Haz clic en el mapa para ver los "
     "datos de ese punto.",
     "**Paso 1 · Elige tu zona.** En “1 · ¿Qué zona quieres ver?” escoge una alcaldía y, si quieres, un sector de "
     "la policía. El mapa se acerca solo.\n\n"
     "**Paso 2 · Elige un tema.** El panel está ordenado por temas: ciudad (robos, encharcamientos, negocios, "
     "transporte), ambiente (aire, calor, áreas verdes, lluvia) y terreno (altura y cerros). Abre uno y prende su "
     "casilla. Solo cabe un mapa de colores a la vez: si prendes dos, se muestra el último.\n\n"
     "**Paso 3 · Haz clic.** Al hacer clic en el mapa, a la derecha (“¿Qué hay en este punto?”) aparece en qué "
     "sector y cuadrante cae el punto y los datos de los mapas prendidos.\n\n"
     "**Paso 4 · Lee la explicación.** Debajo del mapa siempre aparece “Cómo leerlo”: qué significa el mapa y, "
     "con “Ojo”, lo que no significa.\n\n"
     "**Paso 5 · Usa tus datos.** En “5 · Tus datos” puedes subir una lista de lugares con latitud y longitud "
     "para saber en qué cuadrante cae cada uno."),
    ("¿Qué significan los colores?",
     "Cada mapa trae su propia leyenda arriba. En general: color más intenso = valor más alto. Gris = no hay dato "
     "(no es cero).",
     "Los sectores de la policía se pintan por zona (Centro, Norte, Oriente, Sur y Poniente). En los mapas de "
     "diferencias se usa una escala de dos colores con blanco en medio: blanco es cero y los colores marcan más o "
     "menos; no significan “bueno” o “malo”. Los colores nunca marcan peligro ni riesgo, y un color más fuerte no "
     "prueba que una diferencia sea importante."),
    ("¿De dónde vienen los datos y de qué fecha son?",
     "De fuentes públicas (policía, transporte, INEGI, satélites, estaciones), preparadas por el equipo.",
     "{fuentes}"
     "Cada sección dice al pie de qué fuente y de qué fecha son sus datos. La fecha del procesamiento no "
     "garantiza que un servicio siga funcionando hoy."),
    ("¿Qué NO me dice este mapa?",
     "No dice dónde hay más peligro, no dice dónde falta o sobra servicio y no recomienda dónde construir.",
     "• Los conteos de robos o encharcamientos son registros: no son todos los delitos ni todas las "
     "inundaciones, y no son riesgo.\n\n"
     "• Las relaciones de los análisis no son causas.\n\n"
     "• “Cuadrante a revisar” es un detalle del dibujo del mapa, no de seguridad.\n\n"
     "• Las tareas de revisión de paradas son sugerencias, no una lista de prioridades.\n\n"
     "• Que una zona salga en gris no quiere decir que ahí no haya nada.\n\n"
     "• La temperatura que se muestra es la del suelo vista por satélite, no la del aire que sentimos."),
]
GLOSARIO = {
    "Alcaldía": "Cada una de las 16 divisiones de gobierno de la Ciudad de México.",
    "AGEB": "Zona pequeña en que el INEGI divide las ciudades para el censo (unas cuantas manzanas).",
    "Sector y cuadrante": "La policía (SSC) divide la ciudad en sectores, y cada sector en cuadrantes más chicos.",
    "Registro": "Una fila en la base de datos de la fuente (por ejemplo, una carpeta abierta o un reporte). No es "
                "lo mismo que un evento confirmado.",
    "GTFS": "Formato estándar con el catálogo de paradas y rutas del transporte público.",
    "PM2.5": "Partículas muy finas que flotan en el aire y que miden las estaciones de contaminación.",
    "NDVI": "Número de -1 a 1 que calcula el satélite: entre más alto, más plantas vivas suele haber.",
    "Temperatura del suelo": "Lo caliente que está la superficie (techos, calles, tierra) vista por satélite; no "
                             "es la temperatura del aire.",
    "DSM": "Mapa de altura que incluye edificios y árboles (no solo el terreno).",
    "Pendiente": "Qué tan inclinado está el terreno.",
    "Satélite Sentinel / Landsat": "Satélites que toman fotos de la Tierra; de ahí salen los mapas de calor, verde "
                                   "y tipo de suelo.",
    "Escenario o filtro": "Una forma de preparar los datos. Cuando hay varios, ninguno es el “correcto”: se "
                          "muestran para ver qué tanto cambia el resultado.",
    "Área usada para los cálculos": "La parte de la ciudad que entró en las cuentas; puede ser más chica que el "
                                    "sector. (Nombre técnico: soporte analítico.)",
    "Modelo general (OLS) y local (GWR)": "Dos formas de calcular relaciones: una sola fórmula para toda la "
                                          "ciudad, o una que da más peso a las zonas cercanas.",
    "SCALL": "Sistemas para captar agua de lluvia en casa.",
    "Sin dato": "No hay información para ese lugar o periodo. No quiere decir cero.",
}


def _fuentes():
    """Texto de fuentes armado con los metadatos de la entrega vigente (no cifras escritas a mano)."""
    import entrega as en
    try:
        n_tr, n_sc = en.afirmacion("transporte", "records"), en.afirmacion("scall", "records")
        f0, f1 = en.afirmacion("scall", "date_min"), en.afirmacion("scall", "date_max")
        ver = en.version()
    except Exception:
        return "• Faltan los datos de la entrega principal en la carpeta data/ (revisa config_visor.json).\n\n"
    return ("• **Sectores y cuadrantes:** Secretaría de Seguridad Ciudadana (SSC), 2026.\n\n"
            "• **Robos a transeúnte:** carpetas abiertas de la Fiscalía (FGJ CDMX), 2022–2023.\n\n"
            "• **Encharcamientos:** reportes de SACMEX, 2022–2023.\n\n"
            "• **Negocios:** Directorio de unidades económicas del INEGI (DENUE), ediciones 2022 y 2023.\n\n"
            f"• **Transporte:** catálogo oficial GTFS ({en.fmt_n(n_tr)} paradas registradas); entrega {ver}.\n\n"
            "• **Calles:** inventario de vialidades de la CDMX.\n\n"
            f"• **Captación de lluvia (SCALL):** {en.fmt_n(n_sc)} donaciones registradas ({f0} a {f1}).\n\n"
            "• **Aire:** red de monitoreo de la CDMX (PM2.5, 2025) y satélite Sentinel-5P (NO₂, enero 2025).\n\n"
            "• **Sismo de 2017:** modelo ShakeMap del Servicio Geológico de EE. UU. (USGS).\n\n"
            "• **Calor del suelo y verde:** satélites Landsat y Sentinel-2; tipo de suelo: Dynamic World (Google).\n\n"
            "• **Lluvia:** CHIRPS (Universidad de California en Santa Bárbara), 2022–2023.\n\n"
            "• **Altura y cerros:** Copernicus WorldDEM-30 (Agencia Espacial Europea).\n\n"
            "• **Zonas del censo (AGEB) y alcaldías:** INEGI, Marco Geoestadístico 2020.\n\n")


def informate():
    st.subheader("Infórmate")
    st.write("Respuestas rápidas a lo más común. Abre “Ver respuesta completa” si quieres el detalle.")
    for pregunta, corta, detallada in PREGUNTAS:
        st.markdown(f"#### {pregunta}")
        st.write(corta)
        with st.expander("Ver respuesta completa"):
            st.markdown(detallada.replace("{fuentes}", _fuentes()))
    st.markdown("#### Glosario")
    for termino, definicion in GLOSARIO.items():
        st.markdown(f"**{termino}:** {definicion}")


def _guardar(fila):
    OPINIONES.parent.mkdir(exist_ok=True)
    nuevo = not OPINIONES.exists()
    with open(OPINIONES, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["fecha", "tipo", "mensaje", "contacto"])
        if nuevo:
            w.writeheader()
        w.writerow(fila)


def opina():
    st.subheader("Solicita y opina")
    st.write("¿No encontraste un dato, viste un error o tienes una idea? Cuéntanos; leemos todo.")
    with st.form("opinion", clear_on_submit=True):
        tipo = st.radio("¿Qué quieres hacer?", ["Pedir un dato que no encontré", "Reportar un error",
                                                "Dar una sugerencia"])
        mensaje = st.text_area("Escribe tu mensaje", max_chars=1000)
        contacto = st.text_input("Tu nombre o correo (opcional, solo si quieres respuesta)")
        if st.form_submit_button("Enviar") and mensaje.strip():
            _guardar({"fecha": datetime.now().isoformat(timespec="minutes"), "tipo": tipo,
                      "mensaje": mensaje.strip(), "contacto": contacto.strip()})
            st.success("¡Gracias! Tu mensaje quedó guardado para el equipo.")
    st.caption("Los mensajes se guardan solo en la computadora donde corre el visor. No compartas datos "
               "sensibles.")
    st.markdown("#### Contacto")
    st.write("Equipo Carto-Visor · Diseño e implementación de innovaciones públicas (Gpo 501) · Tec de Monterrey, "
             "campus Ciudad de México.")


def te_sirvio():
    """Pregunta corta al final del mapa (retroalimentación rápida)."""
    st.markdown("**¿Encontraste lo que buscabas?**")
    voto = st.radio("¿Encontraste lo que buscabas?", ["Sí", "No"], index=None, horizontal=True,
                    key="te_sirvio", label_visibility="collapsed")
    if voto is not None and not st.session_state.get("voto_guardado"):
        _guardar({"fecha": datetime.now().isoformat(timespec="minutes"), "tipo": "¿Te sirvió?",
                  "mensaje": voto.lower(), "contacto": ""})
        st.session_state["voto_guardado"] = True
        st.caption("¡Gracias! Si algo faltó, cuéntanos en la pestaña “Solicita y opina”.")
