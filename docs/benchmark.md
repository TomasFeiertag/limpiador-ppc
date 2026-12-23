# Benchmark design

**Status: design. Nothing here has been measured yet.** The README gets a results table only when the numbers come from real model runs.

## Question

For a word that spends money without converting, which strategy decides best whether to block it, and what does each decision cost?

The reason to ask: the rules do not know what the business sells. In [`examples/search_terms.csv`](../examples/search_terms.csv), a company that sells GPS trackers for fleets gets `tracking` labelled as an automatic negative. The current hybrid cannot recover from that, because words caught by a rule never reach the LLM.

## Strategies

| # | Strategy | Who decides | What it tells us |
|---|---|---|---|
| 1 | Rules | Regex only | The free baseline |
| 2 | Rules + catalog check | Regex, unless the word appears in the business catalog | Whether a free lookup is enough and the agent is unnecessary |
| 3 | LLM | One call with the one-line business description, no rules | What the model adds by itself |
| 4 | Hybrid | Regex first, LLM for the rest (the app today) | Whether rules save money without losing quality |
| 5 | Agent | Rules + catalog check first; the agent decides conflicts and ambiguous words using tools | Whether business context is worth its cost |

Strategies 3 to 5 use the same model, so the comparison is about the design and not about the model.

## Labelled set

- About 180 words across 4 fictional businesses, for example fleet GPS, a dental clinic, a language school and an accounting SaaS. Words in Spanish and English.
- Each business has a catalog of 15 to 30 products or services.
- One row per word and business: `business_id, word, search_terms, label, case_type, note`.
- `label` is `junk` or `relevant`, assigned by a person **before** seeing any model output. A model may suggest candidate words, never labels.
- `case_type` groups the errors: `easy`, `rule_trap` (a rule fires but the business sells it), `ambiguous` and `injection` (the search term contains instructions for the model).
- Two businesses are used to tune prompts. The other two are held out and scored once the prompts are frozen.

`course` is junk for the GPS company and relevant for the language school. The same word with different labels is what makes business context measurable.

## Metrics

| Metric | Definition | Why |
|---|---|---|
| **Junk precision** | Of the words blocked, how many were junk | Main metric: a wrong block hides the ad from real buyers |
| Junk recall | Of the junk words, how many were blocked | Money still being wasted |
| Coverage | Words decided, not left for review | Stops a strategy from looking precise by deciding nothing |
| Cost per 1,000 words | Token usage reported by the API × price, with the price date | Compares strategies on money |
| Latency p50 / p95 | Per word, live runs only | What the user waits for |

- A word left for review counts as not blocked.
- Every live strategy runs 3 times. Report the mean and the range.
- Precision and recall carry a 95% Wilson interval. With about 180 words, small differences are not conclusive.
- Results are broken down by `case_type`, and every wrong block is listed.

**Decision rule, fixed in advance:** the agent becomes the default only if, on the held-out businesses, its junk precision is higher than both strategy 2 and strategy 4 and its recall is not lower than strategy 4. Otherwise the README says so and the simpler strategy stays.

## Business context agent

```mermaid
flowchart LR
    W[Word] --> R[Rules + catalog check]
    R -- agree --> D[Decision]
    R -- conflict or ambiguous --> A[LLM agent]
    A <-- tool --> C[search_catalog]
    A <-- tool --> T[get_search_terms]
    A --> V[Validation]
    V -- valid --> D
    V -- invalid or no evidence --> P[Left for review]
```

| Tool | Input | Output |
|---|---|---|
| `search_catalog` | query | Up to 5 catalog items with their id |
| `get_search_terms` | word | The search terms that contain it, with cost and conversions |

- **Output:** label, short reason and the ids that support it, validated with Pydantic.
- **Evidence is checked in code.** An id the tools did not return makes the answer invalid. `relevant` needs at least one catalog item.
- **Limits:** 3 tool calls per word and a maximum spend per run. Reaching either one leaves the word for review.
- **Search terms are untrusted input.** Anyone can type them into Google. They are passed as data, and the tools are read-only.
- **No write access to Google Ads.** A person approves and uploads the negatives.
- **Retrieval starts simple:** full-text search in DuckDB. Embeddings are added only if the right item is missing from the top 5 too often.

## Continuous integration

- Pull requests replay recorded model responses, so they need no API key and cost nothing. Each recording is keyed by model, prompt and input: changing a prompt without recording again fails the build.
- The build also fails if junk precision drops below the committed baseline.
- Live runs are started by hand on a local machine. Their date, model and raw results are committed.
- Replay proves that the code did not regress. It does not prove that the provider's model still behaves the same.

## Build order

1. Businesses, catalogs and labelled set.
2. Scorer, plus strategies 1 and 2. No API key needed.
3. Recording and replay, plus strategies 3 and 4.
4. Agent and strategy 5.
5. Results table and error analysis in the README.
6. FastAPI endpoint and Docker image.
