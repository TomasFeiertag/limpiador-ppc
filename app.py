"""Interfaz Streamlit de Negative Keyword Finder."""

import hashlib
import os

import duckdb
import pandas as pd
import streamlit as st

from keyword_finder.llm import AI_ERRORS, AI_PROVIDERS, analizar_con_ia, mensaje_error_ia, palabras_dudosas
from keyword_finder.rules import (
    LABEL_NEGATIVE,
    MIN_COST,
    REQUIRED_COLUMNS,
    analyze_terms,
    aplicar_regex,
    filtrar_stopwords,
)

AI_STATE_KEY = "ai_result"


def _analizar_dudosos(df: pd.DataFrame, contexto: str, api_key: str, proveedor: str) -> pd.DataFrame:
    if not api_key or not contexto.strip():
        key_label = AI_PROVIDERS[proveedor].key_label
        st.warning(f"Ingresá tu {key_label} en la barra lateral y el contexto de tu negocio.")
        return df
    if not palabras_dudosas(df):
        st.info("No hay palabras 'A Revisar' para analizar.")
        return df
    result = analizar_con_ia(df, contexto, api_key, proveedor)
    if sin_respuesta := len(palabras_dudosas(result)):
        st.warning(f"La IA no devolvió una clasificación válida para {sin_respuesta} palabra(s); siguen 'A Revisar'.")
    return result


def _render_results(result: pd.DataFrame) -> None:
    negatives = int((result["Clasificacion"] == LABEL_NEGATIVE).sum())
    col_total, col_neg, col_cost = st.columns(3)
    col_total.metric("Total Palabras Encontradas", len(result))
    col_neg.metric("Negativas Automáticas Detectadas", negatives)
    col_cost.metric("Gasto desperdiciado (suma por palabra)", f"${result['total_cost'].sum():,.2f}")
    st.dataframe(result, hide_index=True)
    st.download_button(
        "Descargar CSV limpio",
        data=result.to_csv(index=False).encode("utf-8-sig"),
        file_name="palabras_clasificadas.csv",
        mime="text/csv",
    )


def main() -> None:
    st.set_page_config(page_title="Negative Keyword Finder", page_icon="🔎", layout="wide")
    st.title("🔎 Negative Keyword Finder")
    st.caption(f"Palabras con 0 conversiones y costo mayor a ${MIN_COST:.0f}")
    proveedor = st.sidebar.selectbox("Proveedor de IA", list(AI_PROVIDERS))
    cfg = AI_PROVIDERS[proveedor]
    # Un widget por proveedor: cambiar de proveedor no reutiliza la key del otro.
    api_key = st.sidebar.text_input(
        cfg.key_label, type="password", placeholder=cfg.placeholder, help=cfg.help, key=f"key_{cfg.env_var}"
    ) or os.environ.get(cfg.env_var, "")

    uploaded = st.file_uploader("Subí el CSV de términos de búsqueda", type="csv")
    if uploaded is None:
        st.info("Columnas esperadas: " + ", ".join(sorted(REQUIRED_COLUMNS)))
        return

    try:
        result = aplicar_regex(filtrar_stopwords(analyze_terms(uploaded.getvalue())))
    except (ValueError, duckdb.Error) as exc:
        st.error(f"No se pudo procesar el archivo: {exc}")
        return

    if result.empty:
        st.success("No hay palabras que cumplan el filtro.")
        return

    # El resultado de la IA se guarda en session_state para sobrevivir los reruns (ej: download).
    file_key = hashlib.sha256(uploaded.getvalue()).hexdigest()
    contexto = st.text_input("Contexto de tu negocio (¿Qué vendés o qué servicio ofrecés?)")
    if st.button("Analizar Dudosos con IA"):
        try:
            with st.spinner(f"Consultando a {proveedor}..."):
                st.session_state[AI_STATE_KEY] = (file_key, _analizar_dudosos(result, contexto, api_key, proveedor))
        except AI_ERRORS as exc:
            st.error(mensaje_error_ia(exc))

    cached = st.session_state.get(AI_STATE_KEY)
    _render_results(cached[1] if cached and cached[0] == file_key else result)


if __name__ == "__main__":
    main()
