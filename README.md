# Financial Study

LangGraph workflows for PDF-based financial study, RAG chat, and quizzes.

## What It Does

The ingestion command extracts and chunks financial-study PDFs, embeds them, and stores them in Qdrant. The study graph summarizes a chapter; the web app records it as completed for the signed-in learner, and the chat graph answers only from the chapters that learner has completed. Learners also get a virtual ₹10,00,000 paper-trading account whose features unlock chapter by chapter. A FastAPI app serves accounts, chat, quiz, teaching, market and trading endpoints to the included React UI. LangGraph CLI can serve the two compiled graphs independently of that FastAPI app (without accounts, using the shared Redis/Qdrant progress).

```mermaid
%% Dashed arrows are conditional routes; labels are routing outcomes.
flowchart TD
	subgraph study["Study graph"]
		study_start([<p>__start__</p>]):::first
		filter_by_memory(filter_by_memory)
		summarise_chunks(summarise_chunks)
		validate_summary(validate_summary)
		update_progress(update_progress)
		study_end([<p>__end__</p>]):::last
		study_start --> filter_by_memory;
		filter_by_memory --> summarise_chunks;
		summarise_chunks --> validate_summary;
		validate_summary -. &nbsp;retry&nbsp; .-> summarise_chunks;
		validate_summary -. &nbsp;max_retries&nbsp; .-> update_progress;
		update_progress --> study_end;
	end
	subgraph chat["Chat graph"]
		chat_start([<p>__start__</p>]):::first
		guardrail_node(guardrail_node)
		condense_query_node(condense_query_node)
		rag_lookup_node(rag_lookup_node)
		validate_response_node(validate_response_node)
		chat_end([<p>__end__</p>]):::last
		chat_start --> guardrail_node;
		guardrail_node -. &nbsp;flagged&nbsp; .-> chat_end;
		guardrail_node -. &nbsp;clean&nbsp; .-> condense_query_node;
		condense_query_node --> rag_lookup_node;
		rag_lookup_node -. &nbsp;evidence_missing&nbsp; .-> chat_end;
		rag_lookup_node -. &nbsp;has_evidence&nbsp; .-> validate_response_node;
		validate_response_node -. &nbsp;max_retries&nbsp; .-> chat_end;
		validate_response_node -. &nbsp;retry&nbsp; .-> rag_lookup_node;
	end
classDef default fill:#f2f0ff,line-height:1.2
classDef first fill-opacity:0
classDef last fill:#bfb6fc
```

## Features

- PDF metadata extraction, chapter filtering, overlapping chunking, embeddings, and Qdrant indexing.
- Study summaries with LLM quality/length validation and retry routing.
- Guardrails and evidence-gated RAG over the chapters each learner has completed.
- Quiz generation from completed chapters, Redis quiz caching, and answer grading.
- Username and password accounts; per-learner progress, chat memory, quizzes and watchlist.
- Paper trading with chapter-gated features and AI trade reviews (Modules 1 and 2).
- FastAPI chat, quiz, teach, market and trading endpoints; React/Vite web client and interactive CLI.

## Prerequisites

- Python 3.12 and [uv](https://docs.astral.sh/uv/getting-started/installation/).
- Qdrant and Redis for the current graph workflows.
- A Google API key for the example Gemini models, or credentials for your chosen
  internet model provider. Ollama is optional for local model use.
- Node.js/npm only when rebuilding the React UI.
- Docker Desktop with Linux containers for the Compose stack, or `langgraph build`.
- PostgreSQL for the stock watchlist; application progress remains Redis-backed.

## Installation

Run from the repository root in PowerShell:

```powershell
uv sync --extra dev
Copy-Item .env.example .env
```

Edit `.env` to provide `GOOGLE_API_KEY` and any service URLs that differ from your
local defaults. Start Qdrant and Redis before invoking workflows that use them;
start Ollama only if choosing a local Ollama model. To connect host-side commands
to the Compose services, use `REDIS_URL=redis://localhost:6381` and
`QDRANT_URL=http://localhost:6343` in `.env`.
For the watchlist outside Compose, set `DATABASE_URL` to an accessible PostgreSQL
database and run `uv run alembic upgrade head` before starting the API. Load the concept
list with `uv run python -m mastery.seed`; it reads `data/concepts.json` and is safe to re-run.
With Compose, load it with `docker compose run --rm seed` after the stack is up.

To build the web UI before serving it:

```powershell
Push-Location frontend/ui
npm install
npm run build
Pop-Location
```

## Configuration

The example environment uses `google_genai:gemini-2.5-flash` for chat and study.
The Python settings retain Ollama defaults when no model environment variables
are set. Google credentials are required only for Gemini; LangSmith is optional.
RAG uses dense and BM25 sparse retrieval fused with reciprocal-rank fusion, then
grades candidate chunks in one structured call. Follow-up query condensation is
enabled when conversation memory is available. The optional cross-encoder
reranker is disabled by default. Ingestion uses versioned dense and sparse
collections so the previous collection remains available during verification.

| Variable | Required | Purpose | Example placeholder |
|---|---|---|---|
| `LLM_CHAT_MODEL_NAME` | No | Chat and quiz model | `ollama:<model>` |
| `LLM_STUDY_MODEL_NAME` | No | Study summary model | `google_genai:<model>` |
| `LLM_TEMPERATURE` | No | Summary generation temperature | `<float>` |
| `LLM_KEY_ENCRYPTION_KEY` | For browser selections | Fernet key for encrypted Redis credentials | `<Fernet key>` |
| `LLM_SESSION_TTL_SECONDS` | No | Browser selection/cookie lifetime, 60-604800 seconds (default 43200) | `<seconds>` |
| `GOOGLE_API_KEY` | For Gemini | Google model credential | `<Google API key>` |
| `EMBEDDING_MODEL_NAME` | No | Embedding model | `<HuggingFace model>` |
| `EMBEDDING_NORMALIZE` | No | Normalize embeddings | `<true or false>` |
| `QDRANT_URL` | For graph/ingestion | Vector database URL | `<Qdrant URL>` |
| `QDRANT_COLLECTION` | No | Dense collection (new default: `zerodha-varsity-v2`) | `<collection name>` |
| `RAG_SPARSE_COLLECTION` | No | Sparse BM25 collection (new default: `zerodha-varsity-v2-sparse`) | `<collection name>` |
| `RAG_TOP_K` | No | Maximum relevant chunks used in the answer | `<integer>` |
| `RAG_CANDIDATE_K` | No | Candidate chunks fetched and graded before final top-k (default `20`) | `<integer>` |
| `RAG_GRADE_CHUNKS` | No | Grade candidate chunks in one structured call (default `true`) | `<true or false>` |
| `RAG_HYBRID` | No | Fuse dense and sparse retrieval with RRF (default `true`) | `<true or false>` |
| `RAG_RERANK` | No | Enable cross-encoder reranking after fusion (default `false`) | `<true or false>` |
| `RAG_QUERY_CONDENSATION_ENABLED` | No | Condense follow-up questions before retrieval (default `true`) | `<true or false>` |
| `CHUNK_SIZE` | No | Ingestion chunk size | `<integer>` |
| `CHUNK_OVERLAP` | No | Ingestion overlap | `<integer>` |
| `REDIS_URL` | For Redis-backed features | Progress, memory, and quiz cache | `redis://localhost:6381` |
| `REDIS_HOST_PORT` | No | Compose Redis host port (default `6381`) | `6381` |
| `DATABASE_URL` | For local watchlist/migrations | PostgreSQL connection string | `postgresql+asyncpg://<user>:<password>@<host>:5432/<database>` |
| `POSTGRES_PASSWORD` | For Compose | URL-safe password for the Compose PostgreSQL database | `<random URL-safe password>` |
| `LANGSMITH_TRACING` | No | Tracing toggle | `<true or false>` |
| `LANGSMITH_API_KEY` | LangSmith only | Tracing credential | `<LangSmith API key>` |
| `LANGSMITH_PROJECT` | No | Trace project name | `<project name>` |
| `OLLAMA_BASE_URL`, `OLLAMA_MODEL` | No | Base URL default for a browser Ollama selection; legacy model selection still uses `LLM_*_MODEL_NAME` | `<Ollama URL>`, `<model>` |
| `QUIZ_DEFAULT_COUNT`, `QUIZ_CACHE_TTL` | No | Declared settings; quiz code currently uses its own defaults/constants | `<integer>`, `<seconds>` |

`DATABASE_URL` is used by Alembic, accounts, progress, the watchlist and paper trading.
Compose configures its own database URL and runs `alembic upgrade head` before the
backend starts. Local runs need a separately accessible PostgreSQL database with
migrations applied. `AUTH_SESSION_TTL_SECONDS` (default 7 days),
`AUTH_LOGIN_MAX_FAILURES` (5) and `AUTH_LOGIN_WINDOW_SECONDS` (900) tune sign-in.
See [`.env.example`](.env.example) for a secret-free template.

### Accounts and progress

Every `/api` route except `/api/auth/*` requires sign-in. Create an account with a
username (3-32 letters, digits or underscores, case-insensitive) and a password of at
least 8 characters. Passwords are stored as salted scrypt hashes; the browser holds an
HttpOnly, SameSite=Lax `ds_session` cookie (Secure over HTTPS) whose SHA-256 digest is
stored server-side. Failed sign-ins are throttled per username and address through
Redis. There is no password reset or email verification.

Each learner has their own teaching position, completed chapters (a chapter is
completed when its study summary is delivered), chat memory (`chat:memory:<user id>`),
quiz ownership and watchlist. Chat and quizzes use only the chapters the learner has
completed; a new learner is asked to study first. The Qdrant `seen` flag is no longer
used by the web app. Restarting teaching resets the position but keeps completions.

### Paper trading

Open **Paper trade** for a virtual ₹10,00,000 account. Features unlock when the
matching chapter is completed (completing a later chapter implies earlier ones):

| Feature | Unlocks after |
| --- | --- |
| Market orders and delivery (CNC) buy/sell, absolute and annualised returns | Module 1, Chapter 6 |
| Nifty 50 benchmark comparison | Module 1, Chapter 7 |
| Limit, SL and SL-M orders; order and trade books; modify/cancel; intraday (MIS) and short selling | Module 1, Chapter 9 |
| Target price and reward-to-risk | Module 2, Chapter 18 |

Futures, options, margin and leverage stay locked ("unlocks in a later module"), and
brokerage, charges and corporate actions are not simulated. The API enforces every
lock; `GET /api/trade/capabilities` reports the current state.

Prices are Yahoo's delayed data. Market orders fill at the latest price; outside NSE
hours (no holiday calendar: a stale quote counts as closed) they fill at the last
close and are flagged. Limit and stop orders stay pending and are checked against
price history (5- or 15-minute candles, daily for older orders) the next time the
learner opens the app; there is no background worker. Intraday orders are accepted
only while the market is open before 15:20 IST, open intraday positions are squared
off at the 15:20 price, and short sales block 100% of their value in cash (no
leverage). A closed position can be reviewed by the AI: it combines the trade's facts
and chart context (trend, RSI, support/resistance, volume) with passages retrieved from
all of Modules 1 and 2, and every cited chapter is validated against what was
retrieved. It makes no claims about earnings or news.

### Stock prices

Open **Stock prices** to search NSE or BSE, save stocks to your watchlist,
and view intraday or historical prices as candlesticks or a line. The selected
stock refreshes every five minutes while the panel is open; use **Refresh price**
to refresh immediately. The price history is also available as a table.

Data comes from Yahoo Finance's unofficial endpoints, which may be delayed,
rate-limited, or unavailable. The displayed market timestamp is in India time;
prices are not guaranteed real-time and are not intended for trading decisions.

### Browser model settings

Open **LLM settings** in the web UI to choose Azure OpenAI, Anthropic Claude,
Ollama, Google Gemini, or an installed LangChain `provider:model` integration.
Model suggestions are editable examples, not an account-specific availability list.
One saved selection overrides the model for chat, quizzes, and study; clearing it
or expiry restores the separate environment defaults. CLI/direct graph calls
without a browser session continue to use those defaults.

Generate a Fernet encryption key locally:

```powershell
uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Set `LLM_KEY_ENCRYPTION_KEY` in your untracked `.env`, consistently across workers.
Redis must be available to save/read selections. Credentials and provider fields
are encrypted together under `llm:sess:<random UUID>` with a 12-hour TTL by default.
They are never stored in localStorage or graph state. The browser only holds an
HttpOnly, SameSite=Lax cookie (Secure over HTTPS). GET returns a masked suffix,
never a reusable key. A blank key retains a saved key only for the same provider
and endpoint (and same integration for Custom); supply a new key when changing
those. Clear deletes the Redis entry and cookie. Lost/rotated encryption keys
make existing selections unreadable: clear them and re-enter credentials.

**Test connection** sends only a short test prompt, may incur provider charges,
and does not save the form. It can test a submitted form or the saved selection.
Azure requires an HTTPS endpoint, API version and deployment; Ollama's URL is
resolved from the server, not the browser. Custom supports installed integrations
and an optional generic API key, not arbitrary provider-specific configuration.
Missing packages or unsupported model parameters produce a failed connection test.
Model calls use a 30-second client timeout for browser selections.

`GET /api/llm/providers`, `GET/PUT/DELETE /api/llm/config`, and
`POST /api/llm/test` are served by FastAPI, not the separate LangGraph server.
Settings errors omit submitted inputs and raw provider exceptions. Browser
session workflows and connection tests disable LangSmith tracing, including
quiz worker calls; environment-only workflows keep their existing tracing policy.

**Deployment limit:** accounts separate each learner's progress, chat history,
watchlist and trades, but there is no email verification, password reset, or admin
role. The settings cookie still isolates model credentials per browser, not per
account. Use HTTPS and trusted network egress controls before remote deployment, and
protect the Redis database and encryption key. Custom/Ollama endpoints are
user-selected server-side destinations, not safe to expose to untrusted users; no
endpoint allowlist is provided by this feature.

## Running

Start the LangGraph development server from the repository root:

```powershell
uv run langgraph dev
```

This serves the compiled graphs through the LangGraph API server. It does not serve the existing FastAPI routes.

Run the PDF ingestion pipeline, study flow, one-off chat, interactive CLI, or FastAPI server with:

```powershell
uv run python main.py ingest --source-dir data
uv run python main.py run
uv run python main.py chat "What is a bond?"
uv run python -m frontend.cli
uv run python -m frontend.server
```

The LangGraph chat graph can also be invoked directly:

```python
from graph.graph_builder import chat_graph

result = chat_graph.invoke({"user_input": "What is a stock?"})
print(result["chatbot_response"])
```

The result is the graph state, including `chatbot_response`; its content depends on model output and available Qdrant evidence.

## Project Structure

```text
auth/                    Accounts, password hashing, cookie sessions, sign-in throttling
config/                  Pydantic application settings
data/                    Source financial-study PDFs
docs/                    Architecture guide and generated graph diagram
frontend/server.py       FastAPI API and static UI host
frontend/cli.py          Interactive chatbot CLI
frontend/ui/              React/Vite UI source
frontend/static/          Built UI assets
graph/                    Graph state, builders, and node functions
ingestion/                PDF extraction, chunking, embeddings, and Qdrant
infrastructure/database/ SQLAlchemy models and async session factory
learning/                 Per-learner teaching position and chapter completion
mastery/                  Concept mastery, SM-2 scheduling, and the daily review
memory/                   Redis chat memory (per learner) and CLI progress
quiz/                     Quiz generation and grading
trading/                  Paper-trading engine, chapter unlocks, and AI trade review
llm/                      Provider selection, model factory, encrypted session credentials
alembic/                  PostgreSQL migrations
scripts/                  Graph diagram generator
tests/                    API, ingestion, quiz, and database tests
main.py                   Ingestion, study, and chat CLI
langgraph.json            LangGraph CLI manifest
```

## Testing and Linting

```powershell
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run pyright
```

Regenerate the diagram after graph edits with `uv run python -m scripts.generate_graph`.

## Deployment

### Run the web stack with Docker Compose

Quick start, from the repository root in PowerShell:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
# Set GOOGLE_API_KEY, LLM_KEY_ENCRYPTION_KEY and POSTGRES_PASSWORD in .env.
docker compose up --build -d --wait --wait-timeout 180
docker compose exec backend python main.py ingest --source-dir data
```

Then open http://localhost:8010. The steps below explain each part.

Compose starts separate backend and frontend images, plus Redis, Qdrant and
PostgreSQL. A migration service updates the PostgreSQL schema before the backend
starts. The PostgreSQL volume persists the shared watchlist. The backend image
contains the FastAPI service; the frontend image contains the built React UI and
Nginx reverse proxy.
Compose sets `SERVE_STATIC=false` for the backend because Nginx serves the UI.
Outside Compose, static serving defaults to enabled and requires `frontend/static`.
Models use internet providers; no Ollama container is included. The separate
LangGraph development server is not needed for this UI.

1. Start Docker Desktop with Linux containers.
2. Copy `.env.example` to `.env` if you do not already have one. Set
   `GOOGLE_API_KEY` for the default Gemini models, or set the appropriate provider
   credentials and `LLM_CHAT_MODEL_NAME` / `LLM_STUDY_MODEL_NAME`.
3. Generate the encryption key and paste it into `LLM_KEY_ENCRYPTION_KEY` in `.env`:

   ```powershell
   docker run --rm python:3.12-slim python -c "import base64, secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"
   ```

4. Generate a URL-safe PostgreSQL password, paste it into `POSTGRES_PASSWORD`
   in `.env`, and keep it stable for the existing database volume:

   ```powershell
   python -c "import secrets; print(secrets.token_urlsafe(32))"
   ```

   Do not use URL-special characters such as `@`, `:` or `/` in this password.
   PostgreSQL uses the password only when initializing a new data volume; changing
   the environment variable later does not change an existing database password.

5. Build and start everything:

   ```powershell
   docker compose up --build -d --wait --wait-timeout 180
   ```

#### Build images and start containers separately

Image builds and container startup are intentionally separate. Configuration from
`.env` is injected when containers start, not baked into either image. Therefore,
changing `.env` does not require an image rebuild; recreate the affected containers
with `docker compose up`.

Build images only (does not start containers):

```powershell
# Backend image only
 docker compose build backend

# Frontend image only (React build + Nginx)
 docker compose build frontend

# Both application images
 docker compose build backend frontend
```

Start containers using the already-built images:

```powershell
# Complete stack, without rebuilding images
 docker compose up -d --wait --wait-timeout 180

# Backend and its dependencies only
 docker compose up -d --wait --wait-timeout 180 backend

# Frontend, backend, and backend dependencies
 docker compose up -d --wait --wait-timeout 180 frontend
```

After changing `.env`, apply the new runtime configuration without rebuilding:

```powershell
# Recreate all containers with the current .env values
 docker compose up -d --force-recreate --wait --wait-timeout 180

# Recreate only the backend after backend-related env changes
 docker compose up -d --force-recreate --wait --wait-timeout 180 backend
```

Use `docker compose up --build -d --wait --wait-timeout 180` only when source,
dependencies, Dockerfiles, or the frontend build changed and you want to build and
start in one command. The frontend is served at http://localhost:8010 and proxies
`/api` requests to the backend service internally.

Open http://localhost:8010. Provider choices can also be saved through **LLM
settings**; a saved selection overrides the environment models. The encryption
key is required even if you only choose a provider later. Keep it stable across
container replacements to retain access to saved credentials.

#### Ingest the PDFs

Ingestion is a separate step; the app does not run it on startup. Run it once
after the stack is healthy:

```powershell
docker compose exec backend python main.py ingest --source-dir data
```

The `data` folder is bind-mounted into the container, so the 18 PDFs in
[data/](data/) are available there without rebuilding the image. Ingestion
embeds every chunk and writes it to Qdrant. Markdown copies of the chunks are
written to `data/md/`.

Ingestion deterministically upserts the dense and sparse point IDs, so rerunning
the same PDFs replaces those points rather than duplicating them. The v2
collections are separate from the previous collection; keep the old collection
until the new indexes and studied-chapter retrieval have been verified. Existing
`.env` values override the defaults, so set `QDRANT_COLLECTION=zerodha-varsity-v2`
and `RAG_SPARSE_COLLECTION=zerodha-varsity-v2-sparse` before this re-ingestion.
To rebuild only the configured v2 indexes from scratch, delete both collections:

```powershell
docker compose exec backend python -c "from qdrant_client import QdrantClient; from config.settings import settings; QdrantClient(url=settings.qdrant_url).delete_collection(settings.qdrant_collection)"
docker compose exec backend python -c "from qdrant_client import QdrantClient; from config.settings import settings; QdrantClient(url=settings.qdrant_url).delete_collection(settings.rag_sparse_collection)"
docker compose exec backend python main.py ingest --source-dir data
```

After ingesting, use **Next Chapter** or **Restart Teaching** in the UI to mark
chapters as studied. RAG chat and quizzes only use studied chapters.

Embeddings run locally inside the app with HuggingFace, not through an internet
LLM. The first ingestion downloads the embedding model into the
`huggingface_cache` volume. The first image build downloads large Python/ML
dependencies and needs internet access and several GB of disk space. CPU
execution is used.

Compose overrides Redis/Qdrant URLs with container hostnames. Existing `.env`
model choices still win over Compose defaults: replace any `ollama:...` values
when using internet providers. The web app, Redis, and Qdrant are published on
loopback ports 8010, 6381, and 6343/6344, respectively. If 6381 is in use, set
`REDIS_HOST_PORT` in `.env` to another free port and use the same port in
`REDIS_URL` for host-side commands. The backend always connects to Redis on
the internal port 6379. The app health check probes the
web route, Redis and Qdrant, not provider credentials or the presence of ingested
material. Provider access must be verified with **Test connection**.

```powershell
docker compose logs -f backend
docker compose logs -f frontend
docker compose down
```

Redis, Qdrant, and embedding-cache data persist in named volumes; source PDFs and
generated Markdown use the bind-mounted `data` directory. Do not run
`docker compose down -v` unless you intend to delete the stored state and cache.
The host encryption key must be backed up separately from Redis data.

### Separate LangGraph server

The manifest declares the `study` and `chat` graphs in `graph/graph_builder.py`. Build the LangGraph API server Docker image with:

```powershell
uv run langgraph build -t financial-study:latest
```

Docker must be installed and running. This image serves the graphs, not
`frontend.server`; use the Compose stack above for the FastAPI/UI routes.

`langgraph.json` keys:

| Key | Meaning |
|---|---|
| `dependencies` | Use the repository root project dependencies |
| `graphs` | Map graph IDs to compiled Python graph exports |
| `env` | Load local environment settings from `.env` |
| `python_version` | Build with Python 3.12 |

Validate locally with `uv run langgraph dev`; validate/build the Docker image with `uv run langgraph build -t financial-study:latest`.

## Documentation

See [docs/architecture.md](docs/architecture.md) for state fields, node behavior, routes, persistence, and deployment details.

## Contributing and License

TODO: confirm contribution instructions and license. No contributing guide or license file is present in the repository.
