# Text-to-SQL Analytics Agent

A portfolio Text-to-SQL Analytics Agent built over the **Olist Brazilian E-commerce dataset** (~100K orders, 2016–2018). A user asks a business question in plain English; the agent decides whether to answer, clarify, or refuse, generates safe read-only SQL, validates it with `sqlglot`, executes it against a MySQL star schema, and returns the SQL, table, Plotly chart, and a grounded short explanation.

## Architecture

```mermaid
flowchart LR
    U["User (Streamlit UI)"] --> API["FastAPI (rate-limited)"]
    API --> R["1. Router (answer / clarify / refuse)"]
    R -->|clarify / refuse| API
    R -->|answer| RET["2. Retriever (tables, metrics, dev examples)"]
    RET --> GEN["3. LLM SQL Generator (swappable)"]
    GEN --> VAL["4. sqlglot Validator (1 SELECT, allowlist)"]
    VAL -->|invalid| REP["6. Repair Loop (max 2 retries)"]
    VAL -->|valid| DB["5. MySQL Read-Only (10s timeout, LIMIT 1000)"]
    DB -->|SQL error| REP
    REP --> VAL
    DB -->|rows| EXP["7. Grounded Explanation + Table + Chart"]
    EXP --> API
```

## Tech Stack
- **Database:** MySQL (star schema in `analytics`, staging in `raw`)
- **Agent & LLM:** Python, LangChain (swappable provider/model via `.env`)
- **Guardrails:** `sqlglot` (MySQL dialect) + least-privilege `analytics_ro` DB user
- **Backend & UI:** FastAPI (rate-limited), Streamlit, Plotly
- **Testing & Delivery:** pytest, Docker Compose (`mysql:8.4` + API + UI), GitHub Actions

## Star Schema (`analytics`)
- **Facts:** `fact_orders`, `fact_order_items`, `fact_payments`, `fact_reviews` (kept at natural grain to prevent fan-out)
- **Dimensions:** `dim_customer` (deduplicated on `customer_unique_id`), `dim_seller`, `dim_product` (English categories), `dim_date` (`is_complete_quarter` anchors "last quarter")

See [docs/schema_diagram.md](docs/schema_diagram.md), [docs/data_dictionary.md](docs/data_dictionary.md), and [docs/metrics.md](docs/metrics.md).

## Safety & Guardrails
- **Read-only DB user (`analytics_ro`)**: `SELECT` on `analytics.*` only; blocked from `raw` and all writes/DDL.
- **`sqlglot` validator**: enforces exactly one `SELECT` statement on approved tables only.
- **Blocked features**: `LOAD_FILE`, `SLEEP`, `BENCHMARK`, `INTO OUTFILE`, `INTO DUMPFILE`, `information_schema`.
- **Resource limits**: `SET SESSION MAX_EXECUTION_TIME = 10000` (10s) and `LIMIT 1000`.
- **Secrets & API protection**: credentials in `.env` (gitignored); FastAPI per-IP rate limiting (`20/min` default).

## Quickstart (Local)
```powershell
Copy-Item .env.example .env
# Edit .env with OLIST_CSV_DIR, MYSQL_ADMIN_PASSWORD, LLM_PROVIDER, LLM_MODEL, LLM_API_KEY

python data/rebuild_db.py
python eval/verify_benchmark.py
python -m pytest tests/test_guardrails.py tests/test_api_and_retriever.py -v

# Start API & UI (two terminals)
uvicorn api.main:app --reload --port 8000
streamlit run app/streamlit_app.py
```

## Evaluation Results

Benchmark: **100 questions** (30 easy, 40 medium, 20 hard, 10 ambiguous/unanswerable) split into **40 dev** and **60 held-out test** questions. Comparison is **result-based** (returned rows vs. reference SQL output), never SQL text matching.

### Dev Split (40 questions, `gemini-3.5-flash-lite`)
| Mode | Accuracy | Valid SQL | Refusals | Median (ms) | p95 (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `v1_baseline` | 50.0% (18/36) | 100.0% | 0.0% (0/4) | 5,810 | 10,023 |
| `v2_retrieval` | 63.9% (23/36) | 94.4% | 100.0% (4/4) | 6,329 | 11,249 |
| `v3_examples` | 91.7% (33/36) | 91.7% | 100.0% (4/4) | 6,654 | 14,562 |
| `v4_repair` | 100.0% (36/36) | 100.0% | 100.0% (4/4) | 6,057 | 12,607 |

> **Note:** `v3_examples` and `v4_repair` retrieve few-shot examples from the `dev` split, so `dev` accuracy is optimistic. Populate the held-out `test` split table below after running `python eval/compare_modes.py --split test`.

### Held-Out Test Split (60 questions)
| Mode | Accuracy | Valid SQL | Refusals | Median (ms) | p95 (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `v1_baseline` | 57.4% (31/54) | 96.3% | 0.0% (0/6) | 6,576 | 8,650 |
| `v4_repair` | **68.5% (37/54)** | **100.0%** | **83.3% (5/6)** | 7,066 | 13,042 |

**Key takeaway:** On the strictly held-out `test` split (never seen in prompts), `v4_repair` improved answer accuracy by **+11.1 percentage points** (`57.4% → 68.5%`), achieved **100.0% valid SQL** (up from `96.3%`), and caught **5/6 (83.3%)** ambiguous/unanswerable questions (up from `0/6`).

## Limitations
- Single-turn questions only (no multi-turn chat memory in v1).
- In-memory rate limiter is suitable for single-instance demos; use Redis for horizontal scaling.
- Historical dataset (2016–2018): relative phrases like "last quarter" are anchored to the latest complete quarter in `dim_date`.

## Data Attribution
Uses the [Olist Brazilian E-commerce Public Dataset](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) from Kaggle for non-commercial portfolio purposes.
