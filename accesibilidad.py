"""
Opciones de accesibilidad del Carto-Visor (criterios de la clase "Accesibilidad web para el diseño
de cartovisores", 20-nov-2026): tamaño de letra, interlineado, letra más legible, alto contraste y
enlaces resaltados. Solo cambian la presentación (CSS); los datos no se tocan.

El modo oscuro ya viene en Streamlit: menú ⋮ (arriba a la derecha) → Settings → Theme.
"""
import streamlit as st

TAMANOS = {"Normal": 16, "Grande": 19, "Muy grande": 22}


def panel():
    with st.expander("Accesibilidad", expanded=False):
        tam = st.select_slider("Tamaño de letra", list(TAMANOS), value="Normal", key="acc_tam")
        espacio = st.checkbox("Más espacio entre líneas y letras", key="acc_esp")
        legible = st.checkbox("Letra más fácil de leer", key="acc_letra",
                              help="Usa Atkinson Hyperlegible, diseñada para personas con baja visión.")
        contraste = st.checkbox("Alto contraste", key="acc_contraste")
        enlaces = st.checkbox("Resaltar enlaces", key="acc_enlaces")
        st.caption("Modo oscuro: menú ⋮ arriba a la derecha → Settings → Theme.")
    _aplicar(TAMANOS[tam], espacio, legible, contraste, enlaces)


def _aplicar(tam, espacio, legible, contraste, enlaces):
    css = [f"html {{ font-size: {tam}px; }}"]
    if espacio:
        css.append("p, li, label, [data-testid='stCaptionContainer'] "
                   "{ line-height: 1.9 !important; letter-spacing: 0.03em !important; word-spacing: 0.12em; }")
    if legible:
        css.insert(0, "@import url('https://fonts.googleapis.com/css2?family=Atkinson+Hyperlegible:wght@400;700&display=swap');")
        css.append("html, body, p, li, label, h1, h2, h3, button, input, "
                   "[data-testid='stMarkdownContainer'] { font-family: 'Atkinson Hyperlegible', Verdana, sans-serif !important; }")
    if contraste:
        css.append("[data-testid='stAppViewContainer'], [data-testid='stSidebar'], [data-testid='stHeader'] "
                   "{ background: #000 !important; }")
        css.append("[data-testid='stAppViewContainer'] *, [data-testid='stSidebar'] * "
                   "{ color: #fff !important; border-color: #fff !important; }")
        css.append("h1 { color: #ffd400 !important; } [data-testid='stCaptionContainer'] * { color: #fff !important; }")
    if enlaces or contraste:
        color = "#ffd400" if contraste else "#0b3d91"
        css.append(f"a {{ color: {color} !important; text-decoration: underline !important; "
                   f"font-weight: 700; outline: 2px dashed {color}; outline-offset: 2px; }}")
    st.markdown("<style>" + "\n".join(css) + "</style>", unsafe_allow_html=True)
