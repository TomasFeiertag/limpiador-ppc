# Negative Keyword Finder

[![CI](https://github.com/TomasFeiertag/limpiador-ppc/actions/workflows/ci.yml/badge.svg)](https://github.com/TomasFeiertag/limpiador-ppc/actions/workflows/ci.yml)

Finds the words in a Google Ads search terms report that spend money without converting, and uses an LLM to decide only the cases that rules can't.

**Stack:** Python · DuckDB · pandas · OpenAI / Google Gemini · Streamlit

## How it works

```mermaid
flowchart LR
    A[Search terms CSV] --> B[Layer 1: DuckDB<br/>cost and conversions per word]
    B --> C[Layer 2: Regex<br/>known junk, ES + EN]
    C -- matched --> D[Automatic negative]
    C -- ambiguous --> E[Layer 3: LLM<br/>classifies using business context]
    E --> F[Junk or relevant, with a reason]
    D --> G[Classified CSV]
    F --> G
```

1. **DuckDB** splits each search term into words and keeps those with zero conversions and a cost above USD 5.
2. **Regex** flags known junk in Spanish and English: jobs, free downloads, support, logins.
3. **The LLM** gets only the remaining words plus a one-line description of the business, and labels each one with a short reason.

## Design decisions

- **Rules before the LLM.** Layers 1 and 2 are deterministic and free to run. Tokens are spent only on ambiguous words, and only when the user asks for it.
- **The model output is not trusted.** Both providers run in JSON mode at temperature 0. The response is then validated: malformed items, words that were not in the request and unknown labels are dropped, and those words stay marked for review.
- **Two interchangeable providers.** OpenAI (`gpt-4o-mini`) and Gemini (`gemini-2.5-flash`) share the same prompt, validation and error handling.
- **Bring your own key.** The app does not write the API key to disk, and provider errors are shown without the raw detail.

## Run it

```bash
git clone https://github.com/TomasFeiertag/limpiador-ppc.git
cd limpiador-ppc
uv run streamlit run app.py
```

This needs [uv](https://docs.astral.sh/uv/), which installs the dependencies on the first run. Then upload [`examples/search_terms.csv`](examples/search_terms.csv), an invented report from a company that sells GPS trackers for fleets.

Paste your API key in the sidebar, or set `OPENAI_API_KEY` or `GEMINI_API_KEY`. Layers 1 and 2 work without a key.

### Input

A CSV with these columns:

| Campaign | search_term | cost | conversions |
|---|---|---|---|
| Brand | crm software free | 12.40 | 0 |
| Brand | crm for small business | 31.10 | 2 |

## Tests

```bash
uv run pytest
uv run ruff check .
```

The tests replace the LLM with a fake one, so they need no API key. They cover the cost aggregation, the rules, the validation of the model output and the app itself.

## Limitations

- The rules ignore what the business sells. In the example file, `tracking` is marked as an automatic negative for a company that sells tracking.
- The full cost of a search term is attributed to every word in it, so the total "wasted spend" counts some cost more than once.
- Words are evaluated one at a time. Multi-word intents such as "near me" are caught by a distinctive word.
- There is no labelled evaluation set yet, so classification quality has not been measured. The [benchmark design](docs/benchmark.md) explains how it will be, and how an agent with access to the business catalog should fix the rules problem.
- The interface is in Spanish.
