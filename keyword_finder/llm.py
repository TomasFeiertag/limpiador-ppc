"""Capa 3: un LLM clasifica las palabras que las reglas no resuelven."""

import json
from dataclasses import dataclass

import httpx2
import pandas as pd
from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types
from openai import OpenAI, OpenAIError

from keyword_finder.rules import LABEL_REVIEW

OPENAI_MODEL = "gpt-4o-mini"
# Activo y sin fecha de baja según ai.google.dev/gemini-api/docs/deprecations (2026-10).
GEMINI_MODEL = "gemini-2.5-flash"
AI_TIMEOUT_S = 60
AI_LABELS = frozenset({"Basura", "Relevante"})


@dataclass(frozen=True)
class AIProvider:
    key_label: str
    env_var: str
    placeholder: str
    help: str


PROVIDER_OPENAI = "OpenAI (GPT-4o-mini)"
PROVIDER_GEMINI = "Google Gemini (Gemini Flash)"
AI_PROVIDERS = {
    PROVIDER_OPENAI: AIProvider(
        "OpenAI API Key", "OPENAI_API_KEY", "sk-...",
        "Creala en https://platform.openai.com/api-keys (requiere crédito prepago).",
    ),
    PROVIDER_GEMINI: AIProvider(
        "Google AI Studio API Key", "GEMINI_API_KEY", "AIza...",
        "Gratis en https://aistudio.google.com/apikey (nivel gratuito con límite por minuto).",
    ),
}
# google-genai no envuelve los errores de red: llegan como excepciones de httpx2.
AI_ERRORS = (
    OpenAIError, genai_errors.APIError, genai_errors.UnknownApiResponseError, httpx2.HTTPError, json.JSONDecodeError,
)
PROMPT_TEMPLATE = (
    "Sos un experto en Google Ads. El cliente vende: {contexto}. "
    "Evaluá esta lista de palabras de búsqueda que gastaron dinero sin generar ventas. "
    "Clasificá cada una indicando si es 'Relevante' (tiene intención de compra alineada "
    "al negocio) o 'Basura' (fuera de contexto o mala calidad). "
    'Respondé ESTRICTAMENTE con este JSON: {{"resultados": [{{"palabra": "...", '
    '"clasificacion": "Basura o Relevante", "motivo": "breve justificación"}}]}}. '
    "Palabras a analizar: {lista_palabras}"
)


def _validar_resultados(payload: object, esperadas: set[str]) -> dict[str, tuple[str, str]]:
    """Descarta items malformados, palabras no pedidas y etiquetas fuera de AI_LABELS."""
    items = payload.get("resultados", []) if isinstance(payload, dict) else []
    validos: dict[str, tuple[str, str]] = {}
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        palabra = str(item.get("palabra", "")).strip().lower()
        clasificacion = str(item.get("clasificacion", "")).strip()
        if palabra in esperadas and clasificacion in AI_LABELS:
            validos[palabra] = (clasificacion, str(item.get("motivo", "")).strip())
    return validos


def _pedir_json_openai(prompt: str, api_key: str) -> str:
    client = OpenAI(api_key=api_key, timeout=AI_TIMEOUT_S)
    response = client.chat.completions.create(
        model=OPENAI_MODEL,
        response_format={"type": "json_object"},
        temperature=0,
        messages=[{"role": "user", "content": prompt}],
    )
    return response.choices[0].message.content or "{}"


def _pedir_json_gemini(prompt: str, api_key: str) -> str:
    client = genai.Client(api_key=api_key, http_options=genai_types.HttpOptions(timeout=AI_TIMEOUT_S * 1000))
    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt,
        config=genai_types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0,
            automatic_function_calling=genai_types.AutomaticFunctionCallingConfig(disable=True),
        ),
    )
    return response.text or "{}"


JSON_REQUESTERS = {PROVIDER_OPENAI: _pedir_json_openai, PROVIDER_GEMINI: _pedir_json_gemini}


def _consultar_ia(palabras: list[str], contexto: str, api_key: str, proveedor: str) -> dict[str, tuple[str, str]]:
    prompt = PROMPT_TEMPLATE.format(contexto=contexto, lista_palabras=", ".join(palabras))
    payload = json.loads(JSON_REQUESTERS[proveedor](prompt, api_key))
    return _validar_resultados(payload, set(palabras))


def mensaje_error_ia(exc: Exception) -> str:
    """Traduce errores del proveedor a un mensaje útil sin exponer la key ni el detalle crudo."""
    if isinstance(exc, json.JSONDecodeError):
        return "La IA devolvió una respuesta que no es JSON válido. Reintentá."
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if status in (400, 401, 403):
        return "API Key inválida o sin permisos para este proveedor. Revisala en la barra lateral."
    if status == 429:
        return "Límite de uso alcanzado (cuota o nivel gratuito). Esperá un minuto y reintentá."
    return f"Falló el análisis con IA ({type(exc).__name__}). Reintentá en unos segundos."


def palabras_dudosas(df: pd.DataFrame) -> list[str]:
    return df.loc[df["Clasificacion"] == LABEL_REVIEW, "word"].tolist()


def analizar_con_ia(
    df: pd.DataFrame, contexto: str, api_key: str, proveedor: str = PROVIDER_OPENAI
) -> pd.DataFrame:
    """Reclasifica las palabras 'A Revisar' (devuelve un DataFrame nuevo).

    Las que la IA no responde de forma válida siguen 'A Revisar'.
    """
    resultados = _consultar_ia(palabras_dudosas(df), contexto.strip(), api_key, proveedor)
    filas = [
        resultados.get(palabra, (actual, ""))
        for palabra, actual in zip(df["word"], df["Clasificacion"], strict=True)
    ]
    return df.assign(
        Clasificacion=[etiqueta for etiqueta, _ in filas],
        **{"Motivo IA": [motivo for _, motivo in filas]},
    )
