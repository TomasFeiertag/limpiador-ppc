import json

import httpx2
import pandas as pd
import pytest

from keyword_finder import llm
from keyword_finder.rules import LABEL_NEGATIVE, LABEL_REVIEW


@pytest.fixture
def df():
    return pd.DataFrame({
        "word": ["jobs", "telematics", "dogs"],
        "Clasificacion": [LABEL_NEGATIVE, LABEL_REVIEW, LABEL_REVIEW],
    })


def fake_provider(monkeypatch, response: str) -> list[str]:
    prompts: list[str] = []

    def request(prompt: str, api_key: str) -> str:
        prompts.append(prompt)
        return response

    monkeypatch.setitem(llm.JSON_REQUESTERS, llm.PROVIDER_OPENAI, request)
    return prompts


def item(word, label, reason="r"):
    return {"palabra": word, "clasificacion": label, "motivo": reason}


def test_only_ambiguous_words_reach_the_model(monkeypatch, df):
    prompts = fake_provider(monkeypatch, json.dumps({"resultados": [
        item("Telematics", "Relevante", "core product"), item("dogs", "Basura"),
    ]}))
    out = llm.analizar_con_ia(df, "fleet GPS", "key")
    assert "telematics" in prompts[0] and "jobs" not in prompts[0]
    assert out["Clasificacion"].tolist() == [LABEL_NEGATIVE, "Relevante", "Basura"]
    assert out["Motivo IA"].tolist() == ["", "core product", "r"]
    assert df["Clasificacion"].tolist() == [LABEL_NEGATIVE, LABEL_REVIEW, LABEL_REVIEW]


@pytest.mark.parametrize("payload", [
    [], {}, {"resultados": "x"}, {"resultados": ["x", None]},
    {"resultados": [item("telematics", "Maybe"), item("jobs", "Relevante"), item("invented", "Basura")]},
])
def test_invalid_answers_stay_in_review(monkeypatch, df, payload):
    fake_provider(monkeypatch, json.dumps(payload))
    out = llm.analizar_con_ia(df, "fleet GPS", "key")
    assert out["Clasificacion"].tolist() == df["Clasificacion"].tolist()


def test_broken_json_is_a_handled_error(monkeypatch, df):
    fake_provider(monkeypatch, "not json")
    with pytest.raises(llm.AI_ERRORS) as exc:
        llm.analizar_con_ia(df, "fleet GPS", "key")
    assert "JSON" in llm.mensaje_error_ia(exc.value)


@pytest.mark.parametrize("attribute", ["status_code", "code"])  # OpenAI and Gemini
@pytest.mark.parametrize(("status", "text"), [(401, "API Key"), (429, "Límite"), (500, "Reintentá")])
def test_error_messages_never_include_the_raw_detail(attribute, status, text):
    error = Exception("sk-secret")
    setattr(error, attribute, status)
    message = llm.mensaje_error_ia(error)
    assert text in message and "sk-secret" not in message


@pytest.mark.parametrize("error", [httpx2.ConnectError("offline"), httpx2.ReadTimeout("slow")])
def test_gemini_network_errors_are_handled(monkeypatch, df, error):
    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(httpx2.Client, "send", fail)
    with pytest.raises(llm.AI_ERRORS):
        llm.analizar_con_ia(df, "fleet GPS", "key", llm.PROVIDER_GEMINI)
