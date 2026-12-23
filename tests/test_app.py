import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from keyword_finder import llm

ROOT = Path(__file__).parents[1]


@pytest.fixture
def app(monkeypatch):
    for provider in llm.AI_PROVIDERS.values():
        monkeypatch.delenv(provider.env_var, raising=False)
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    content = (ROOT / "examples" / "search_terms.csv").read_bytes()
    at.file_uploader[0].set_value(("search_terms.csv", content, "text/csv")).run()
    assert not at.exception
    return at


def test_works_without_api_key(app):
    assert "jobs" in app.dataframe[0].value["word"].tolist()
    app.button[0].click().run()
    assert "OpenAI API Key" in app.warning[0].value


def test_shows_model_labels_and_warns_about_missing_ones(app, monkeypatch):
    answer = {"resultados": [{"palabra": "telematics", "clasificacion": "Relevante", "motivo": "core"}]}
    monkeypatch.setitem(llm.JSON_REQUESTERS, llm.PROVIDER_OPENAI, lambda prompt, key: json.dumps(answer))
    app.sidebar.text_input[0].set_value("test-key")
    app.text_input[0].set_value("Fleet GPS")
    app.button[0].click().run()
    assert not app.exception
    labels = app.dataframe[0].value.set_index("word")["Clasificacion"]
    assert labels["telematics"] == "Relevante"
    assert "siguen 'A Revisar'" in app.warning[0].value
