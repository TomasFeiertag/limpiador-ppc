"""Capas 1 y 2: palabras que gastan sin convertir y reglas de basura conocida."""

import os
import tempfile

import duckdb
import pandas as pd

REQUIRED_COLUMNS = {"Campaign", "search_term", "cost", "conversions"}
MIN_COST = 5.0
MIN_WORD_LENGTH = 3

STOPWORDS_ES = frozenset({
    "con", "para", "por", "las", "los", "del", "que", "una", "uno", "unos",
    "unas", "sin", "sobre", "entre", "como", "mas", "más", "muy", "este",
    "esta", "esto", "ese", "esa", "son", "hay", "cual", "donde", "cuando",
})
STOPWORDS_EN = frozenset({
    "the", "and", "for", "with", "from", "that", "this", "what", "which", "how",
    "are", "can", "you", "your", "into", "about",
})
STOPWORDS = STOPWORDS_ES | STOPWORDS_EN

# Patrones de basura B2B; se evalúan sobre la palabra completa (sin grupos de captura).
JUNK_PATTERNS_ES = (
    r"gratis", r"gratuit[oa]s?", r"empleos?", r"trabajos?", r"barat[oa]s?",
    r"usad[oa]s?", r"cursos?", r"pdf", r"descargar?", r"tutorial(?:es)?",
)
JUNK_PATTERNS_EN = (
    # Empleos / búsqueda de trabajo
    r"jobs?", r"careers?", r"hiring", r"salar(?:y|ies)", r"pay(?:ing)?", r"internships?",
    # Descargas / contenido gratuito
    r"free(?:bies?)?", r"download(?:s|ing|able)?", r"pdfs", r"templates?",
    r"tutorials?", r"courses?",
    # Intención irrelevante: clientes existentes, quejas, research de precio bajo.
    # "sign in" y "near me" se parten en palabras: se detectan por su token distintivo.
    r"log-?ins?", r"sign-?in", r"support", r"tracking", r"refund(?:s|ed|ing)?",
    r"scam(?:s|mers?)?", r"reviews?", r"near", r"cheap(?:er|est)?", r"used",
)
JUNK_PATTERNS = JUNK_PATTERNS_ES + JUNK_PATTERNS_EN
JUNK_REGEX = rf"^(?:{'|'.join(JUNK_PATTERNS)})$"
LABEL_NEGATIVE = "Negativa Automática"
LABEL_REVIEW = "A Revisar"

# El costo completo del término se atribuye a cada palabra que lo compone.
WORDS_QUERY = """
WITH words AS (
    SELECT
        lower(trim(unnest(string_split(search_term, ' ')))) AS word,
        cost,
        conversions
    FROM terms
)
SELECT
    word,
    round(sum(cost), 2)      AS total_cost,
    sum(conversions)         AS total_conversions,
    count(*)                 AS term_count
FROM words
WHERE word <> ''
GROUP BY word
HAVING sum(conversions) = 0 AND sum(cost) > ?
ORDER BY total_cost DESC
"""


def analyze_terms(file_bytes: bytes, min_cost: float = MIN_COST) -> pd.DataFrame:
    """Lee el CSV con DuckDB y devuelve palabras con 0 conversiones y costo > min_cost."""
    # DuckDB lee file-like solo con fsspec; un archivo temporal evita esa dependencia.
    with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as tmp:
        tmp.write(file_bytes)
    con = duckdb.connect()
    try:
        terms = con.read_csv(tmp.name, header=True)
        missing = REQUIRED_COLUMNS - set(terms.columns)
        if missing:
            raise ValueError(f"Faltan columnas en el CSV: {sorted(missing)}")
        con.register("terms", terms)
        return con.execute(WORDS_QUERY, [min_cost]).df()
    finally:
        con.close()
        os.unlink(tmp.name)


def filtrar_stopwords(df: pd.DataFrame) -> pd.DataFrame:
    """Excluye palabras cortas y stopwords en español e inglés (devuelve un DataFrame nuevo)."""
    keep = (df["word"].str.len() >= MIN_WORD_LENGTH) & ~df["word"].isin(STOPWORDS)
    return df.loc[keep].reset_index(drop=True)


def aplicar_regex(df: pd.DataFrame) -> pd.DataFrame:
    """Agrega 'Clasificacion' según si la palabra matchea algún patrón de basura."""
    is_junk = df["word"].str.contains(JUNK_REGEX, case=False, regex=True, na=False)
    return df.assign(Clasificacion=is_junk.map({True: LABEL_NEGATIVE, False: LABEL_REVIEW}))
