# Run Personal Finance AI Locally with Ollama, Firebase Spark Auth, Supabase & Statement RAG

This is the **primary zero-billing laptop runtime** (`APP_RUNTIME=local`).

- **App Hosting (Local Laptop):** FastAPI and the React SPA run on your own machine (`http://localhost:8080` via [`scripts/run_local.py`](../scripts/run_local.py)), bound strictly to loopback (`127.0.0.1`).
- **AI & Embeddings (Local Ollama):** Local [Ollama](https://ollama.com/) (`qwen3:1.7b` for chat/extraction, `all-minilm` for 384-dim embeddings) replaces paid Vertex AI Gemini. Non-loopback Ollama URLs and `*-cloud` model tags are rejected in [`app/ollama_model.py`](../app/ollama_model.py).
- **Sign-In (Free Firebase Spark Auth):** Keeps the same **Firebase Authentication** flow (Google Sign-In for the owner, email + password for demo) on the no-cost Firebase Spark tier. The backend verifies RS256 Firebase ID tokens locally against Google's public x509 certificates (`google-auth`) and checks `AUTH_ALLOWED_USERS`—no Firebase Admin SDK and no paid GCP APIs. *(An optional offline key mode is also available via `LOCAL_AUTH_MODE=key`.)*
- **Database & Vector Store (Hosted Supabase Free Tier):** Hosted Supabase PostgreSQL holds the ledger, budgets, learned rules, and agent registry, plus **Statement RAG** vectors in the private RLS-protected `pfa_private.statement_chunks` table (`pgvector`).

---

## 1. Prerequisites

- **Python 3.12** and **Node.js 20+** (24 recommended)
- **Ollama** installed and running locally on `http://127.0.0.1:11434`
- **Supabase PostgreSQL** project (free tier) with the `vector` extension enabled if using Statement RAG
- **Firebase Spark** project (free tier) with Authentication enabled (Google provider and/or Email/Password) and `localhost` listed under **Authentication → Settings → Authorized domains** (enabled by default in Firebase)
- *(Optional)* **Tesseract OCR** + `pypdfium2` + `pillow` if you upload receipt images or scanned (image-only) PDF statements

---

## 2. Configure `.env`

Create a git-ignored `.env` in the repository root (see [`.env.example`](../.env.example)):

```ini
# Supabase PostgreSQL (copy from Supabase Connect → Session Pooler)
DB_PASS=your_database_password
SUPABASE_PROJECT_REF=your_project_reference
SUPABASE_POOLER_HOST=aws-0-ap-northeast-1.pooler.supabase.com
SUPABASE_POOLER_PORT=5432

# Free Firebase Spark Auth (default in local mode)
LOCAL_AUTH_MODE=firebase
FIREBASE_PROJECT_ID=personal-finance-agent-507010
AUTH_ALLOWED_USERS=you@gmail.com:google.com

# Local Ollama & Statement RAG
OLLAMA_URL=http://127.0.0.1:11434
OLLAMA_MODEL=qwen3:1.7b
OLLAMA_EMBED_MODEL=all-minilm
ENABLE_STATEMENT_RAG=1
```

Notes:
- The app constructs the Supabase pooler username as `postgres.<SUPABASE_PROJECT_REF>`. For a dedicated PostgreSQL instance, set `DATABASE_URL` instead of the `SUPABASE_*` variables.
- If your OS trust store cannot verify the Supabase pooler TLS certificate, download the root certificate from Supabase **Database Settings** and set `SUPABASE_SSL_ROOT_CERT=/path/to/prod-ca-2021.crt` (hostname verification remains active).
- When `APP_RUNTIME=local` is active, paid GCP flags (`MODEL_ARMOR_TEMPLATE`, `SDP_ENABLED`, `ENABLE_CLOUD_TRACE`, `ENABLE_VERTEX_CONTEXT_CACHE`, `STATEMENT_BUCKET`, `INSTANCE_CONNECTION_NAME`, `INTERNAL_AUDIENCE`, `ENABLE_GMAIL_BACKGROUND_WORKER`) are automatically cleared so inherited cloud `.env` entries cannot trigger paid APIs.

---

## 3. Start on Windows (PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-local.txt
ollama pull qwen3:1.7b
ollama pull all-minilm
npm.cmd --prefix app/frontend ci
npm.cmd --prefix app/frontend run build:local
.\.venv\Scripts\python.exe scripts/run_local.py
```

## 4. Start on Linux / macOS

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements-local.txt
ollama pull qwen3:1.7b
ollama pull all-minilm
npm --prefix app/frontend ci
npm --prefix app/frontend run build:local
.venv/bin/python scripts/run_local.py
```

### Laptop RAM Tuning (8 GB RAM)

The backend serializes Ollama inference requests with a process lock (`_model_slot`). On an 8 GB RAM laptop, also set these user environment variables and restart Ollama so chat and embedding models swap cleanly instead of exhausting memory:

```text
OLLAMA_NO_CLOUD=1
OLLAMA_MAX_LOADED_MODELS=1
OLLAMA_NUM_PARALLEL=1
```

### Opening the App

1. Open **`http://localhost:8080`** in your browser *(use `localhost`, not `127.0.0.1`, because Firebase Auth authorizes `localhost` out of the box)*.
2. Click **Continue with Google** (or use the demo email/password if `AUTH_ALLOWED_USERS` allows it).
3. Firebase issues a standard ID token; the local frontend (`build:local`) sends all API requests same-origin to `http://localhost:8080` instead of Cloud Run, where FastAPI verifies the token locally and enforces `AUTH_ALLOWED_USERS`.
4. Press `Ctrl+C` in the terminal to stop the server.

### Optional Fully Offline Mode (`LOCAL_AUTH_MODE=key`)

If you want to run with zero internet access to Firebase Auth:

```bash
# Build frontend for local access key mode
VITE_LOCAL_AUTH_MODE=key npm --prefix app/frontend run build:local

# Run backend with LOCAL_AUTH_MODE=key (generates data/local-access.key on first run)
LOCAL_AUTH_MODE=key .venv/bin/python scripts/run_local.py
```

Then open `http://127.0.0.1:8080` and unlock the workspace with the key from `data/local-access.key` (keep it private).

---

## 5. Enable & Use Statement & Ledger RAG (`pgvector` on Supabase)

Statement & Ledger RAG is **enabled by default** in `APP_RUNTIME=local` (set `ENABLE_STATEMENT_RAG=0` in `.env` to opt out). It lets the AI CFO, Jarvis, and the `search_statements` MCP tool search both raw bank-statement wording and existing Supabase ledger rows while keeping financial totals grounded in deterministic SQL/MCP tools:

1. In Supabase, enable `pgvector` under **Database → Extensions** (or run `CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;` in the SQL Editor). If `pgvector` is not enabled yet, `scripts/run_local.py` still starts cleanly and logs a warning until you enable it.
2. On startup (or on first index), [`app/statement_rag.py`](../app/statement_rag.py) creates two RLS-locked private tables inside `pfa_private` (`REVOKE ALL ON SCHEMA pfa_private FROM PUBLIC`):
   - **`pfa_private.statement_chunks`**: 520-char DLP-redacted chunks from uploaded/offline PDF bank statements (`page >= 1`) and monthly ledger summaries (`Ledger (YYYY-MM)`, `page = 0`).
   - **`pfa_private.transaction_embeddings`**: One 384-d vector **per individual Supabase transaction** (DLP-redacted and reference-stripped, `ON DELETE CASCADE` on `transactions.id`), flagging confirmed/high-confidence rows (`verified = TRUE`) as labeled exemplars for incoming transaction categorization.
   Keep `pfa_private` excluded from Supabase's exposed Data API schemas.
3. **Index PDF bank statements:** Upload any searchable PDF on the **Upload** screen — after ledger import succeeds, FastAPI runs `index_pdf()` and automatically syncs vectors for all newly saved transactions (`sync_after_mutation()`). Re-uploading an already-imported PDF retries indexing without duplicating ledger transactions.
4. **Index existing Supabase ledger transactions (one click or CLI):**
   - **In the Web UI:** Open **AI CFO → Statement & Ledger RAG**, check the live status pill (`tx vectors (verified) · PDFs · mo`), and click **Index Existing Ledger** (calls `POST /rag/index-ledger`). Every transaction gets a per-transaction vector and every month gets `Ledger (YYYY-MM)` chunks with SHA-256 idempotency (unchanged rows/months take 0 Ollama calls).
   - **Via CLI:**
     ```bash
     # Index existing Supabase transactions (all months, or pass --month 2026-10)
     .\.venv\Scripts\python.exe scripts/index_statements.py --ledger

     # Index local historical PDF files (without altering ledger rows)
     .\.venv\Scripts\python.exe scripts/index_statements.py "C:\path\statement.pdf"
     ```
5. **Automatic Vector k-NN Categorization & Live Auto-Sync:**
   - **Incoming imports (PDF, Receipt, Excel):** After exact `learned_rules` are checked, [`statement_rag.apply_vector_categorization()`](../app/statement_rag.py) embeds each incoming transaction with `all-minilm` and matches it against your `verified = TRUE` historical vectors in `pfa_private.transaction_embeddings`. High-consensus matches (`top_similarity >= 0.86` with `>= 70%` vote share, or `>= 2` neighbors at `>= 0.80` with `>= 75%` share) auto-categorize at `85–97%` confidence (`requires_human_review = False`); medium matches (`0.72–0.85`) pre-fill the suggested category while keeping review enabled.
   - **Master Category Resolver (Tier 8b):** Runs batch `VECTOR_KNN_SIMILARITY` matching (excluding each row's own ID) right after `learned_rules` and historical payee precedent.
   - **Automatic background vector sync:** Creating, editing, resolving, deleting, or Master-Resolving transactions returns immediately once PostgreSQL commits and schedules a coalesced background RAG sync (`schedule_sync_after_mutation()`) that updates only the mutated rows in `pfa_private.transaction_embeddings` and reuses cached vectors for unchanged chunks in `pfa_private.statement_chunks`. Uploads also sync vectors live during the final pipeline stage.
6. **Search & Cite across the Entire Vector Database:**
   - **AI CFO & Jarvis chat:** Ask about any merchant, memo, or remark (include `YYYY-MM` to scope totals to a month). `FinancialAdvisor._local_chat()` pairs live MCP SQL totals with up to 5 closest vectors (`[S1]`–`[S5]`, distance `<= 0.68`) merged across **both** `pfa_private.transaction_embeddings` (every individual transaction) and `pfa_private.statement_chunks` (PDFs + monthly ledger chunks).
   - **Direct Semantic Search UI, API & MCP:** Use the **Search RAG** bar on the AI CFO screen (filter by `Individual Transactions`, `Statement PDFs`, `Monthly Ledger Chunks`, or `All sources`), call `GET /rag/status`, `POST /rag/search`, `POST /rag/index-ledger`, or `POST /rag/match-category`, or run the **`search_statements`** MCP tool (13th tool in `LedgerMCPServer`).

> [!NOTE]
> The local DLP redactor masks common identifiers (PAN, Aadhaar, card numbers, emails, phone numbers, VPAs), but free-form statement excerpts can still contain personal details. Keep `ENABLE_STATEMENT_RAG=0` for any statement you do not want excerpted into hosted Supabase.

---

## 6. How All 5 Agents & Features Work Without Paid Google Services

All **5 agents** (`orchestrator`, `ingestion-agent`, `reconciliation-agent`, `clarification-agent`, `advisor-agent`) and all **13 MCP tools** (including `search_statements` for local pgvector RAG) run locally inside FastAPI with zero Vertex AI or paid GCP calls:

| Component | How it runs in `APP_RUNTIME=local` |
| --- | --- |
| **`orchestrator` + Jarvis Copilot** | In-process A2A Agent Card routing (`/.well-known/agent.json`, `/a2a/registry`), local HMAC/SPIFFE tokens, HITL approval gates, and Supabase `agent_audit_log`. Jarvis voice input and spoken replies work via the **browser's native Web Speech API** (`SpeechRecognition` + `speechSynthesis`). Only `POST /a2a/registry/sync-gcp` returns `403`. |
| **`ingestion-agent`** | Searchable bank statement PDFs (Kotak, SBI, HDFC, etc.) are parsed first by the deterministic columnar table parser with running-balance verification ([`app/local_statement_parser.py`](../app/local_statement_parser.py)), skipping cover/disclaimer pages and stitching wrapped narrations & UTR references in ~0.2 s with zero missed rows. Unstructured/OCR PDFs and Excel sheets fall back to compact, normalized single-line rows in small batches with recursive split-in-half retries via local Ollama JSON-schema extraction (`app/local_extraction.py`, marked `confidence=0`, `requires_human_review=True`). Local **Model Armor regex** and **DLP regex** run on all narrations. |
| **`reconciliation-agent`** | 100% deterministic Python + SQL + MCP calculator (`calculate_balance_reconciliation`): SHA-256 file dedupe, cross-source reconciliation, self-transfer detection (including git-ignored `app/private/owner_profile.json` and bank sweeps), and `user_locked` protection work identically. |
| **`clarification-agent`** | Applies `learned_rules` from Supabase first, then **pgvector k-NN similarity** against verified historical transaction vectors (`pfa_private.transaction_embeddings`, auto-categorizing at 85–97% confidence on strong consensus), then deterministic Indian-finance regex (`CATEGORY_RULES`), and finally a non-fatal **RAG-few-shot local Ollama categorization pass** (`suggest_categories_with_rules_and_ollama`) strictly for leftover unknown merchants (keeping human review ON so you confirm new merchants once). Transaction clarification uses text input or browser-native `SpeechRecognition`/`speechSynthesis` (Cloud TTS returns `503` and triggers browser speech automatically; raw server-side audio transcription is disabled). |
| **`advisor-agent`** | Calls the same 13 MCP SQL/calculator/RAG tools for verified figures and EMI/budget alerts, retrieves up to 5 closest vectors (`[S1]`–`[S5]`) across all indexed individual transactions and PDF statements, and synthesizes replies with local **Ollama** (`qwen3:1.7b`). |
| **Gmail Bank Sync (Free IMAP)** | **Enabled by default** in personal local mode (`ENABLE_LOCAL_GMAIL_SYNC=1`, opt out with `0`). Connects directly to `imap.gmail.com:993` using a free 16-char Google App Password saved only in your laptop's git-ignored `.env` (`GMAIL_APP_PASSWORD`, `GMAIL_PDF_PASSWORD`, never in Supabase or Secret Manager), exports statement PDFs locally to `data/monthly_statements/<YYYY-MM>/`, applies **vector k-NN categorization**, and auto-syncs RAG vectors. Trigger on-demand via **Sync Now** (or set `ENABLE_GMAIL_BACKGROUND_WORKER=1` in `.env` for hourly background polling while `scripts/run_local.py` runs). |
| **OCR (Receipts & Scanned PDFs)** | Optional local Tesseract OCR: set `LOCAL_OCR_COMMAND` to the `tesseract` binary path and install `pypdfium2` + `pillow` (`pip install pypdfium2 pillow`). |
| **Telemetry & Eval** | In-memory OpenTelemetry tracing (`/telemetry/traces`, weakest-step analyzer) and the rule-based Autorater benchmark (`/eval/benchmark`) both work fully locally. |
| **Disabled Paid GCP Features** | Vertex AI Gemini, Cloud Run, Cloud Scheduler (`/internal/*` → `403`), Cloud Storage (`STATEMENT_BUCKET`), Secret Manager, Cloud TTS/STT, Cloud Model Armor API, Cloud DLP/SDP API, Cloud Trace export, Vertex Context Caching, and Google Cloud Agent Registry sync (`/a2a/registry/sync-gcp` → `403`). |

---

## 7. Publishing a Public Demo

The local runtime binds strictly to loopback (`127.0.0.1:8080`) on your laptop. To share a public portfolio demo with zero running costs, use the repository's **recorded GitHub Pages demo** (`npm run build:recorded`, deployed via [`.github/workflows/pages.yml`](../.github/workflows/pages.yml)). It serves static synthetic responses and does not depend on your laptop, Supabase credentials, Firebase, or Ollama.
