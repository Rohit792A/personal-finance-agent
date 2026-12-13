# Application Architecture (AA) Specification
## Personal Finance AI — Autonomous Financial Intelligence Platform

**Document Version:** 4.0.0 (Local Ollama + Firebase Spark Auth + Statement RAG update)  
**Status:** Describes the code on `main` as of 13 Dec 2026. Primary runtime is **zero-billing local laptop hosting** (`APP_RUNTIME=local`: local Ollama + free Firebase Spark Auth + hosted Supabase Postgres & `pgvector` Statement RAG). Legacy GCP Cloud Run (`APP_RUNTIME=legacy`) and the static GitHub Pages recorded demo remain supported in the same codebase.  
**Target Audience:** Enterprise Architects, Staff Engineers, Tech Leads, DevOps & Security Engineers  
**Enterprise Specification:** [FDE Enterprise Agent Architecture](FDE_ENTERPRISE_ARCHITECTURE.md) | **Local Setup Guide:** [LOCAL_OLLAMA.md](LOCAL_OLLAMA.md)  
**Primary Runtime (Local Laptop):** `http://localhost:8080` (`scripts/run_local.py`, `APP_RUNTIME=local`, serves both FastAPI and the `npm run build:local` SPA; bound strictly to `127.0.0.1`).  
**Public Portfolio Demo (Static, Zero-Backend):** `https://rohit792a.github.io/personal-finance-agent/` (`npm run build:recorded`).  
**Legacy Cloud Deployment (`APP_RUNTIME=legacy`):** Firebase Hosting (`personal-finance-agent-507010.web.app`) + Cloud Run `finance-backend` (`asia-northeast1`) & `finance-backend-demo` (`asia-northeast3`).  
**Interactive API Documentation (Swagger):** off by default. Set `ENABLE_API_DOCS=1` to serve `/docs`, `/redoc` and `/openapi.json` locally.  
**System Health Check:** `GET /health` (public)

> **Architecture update, 13 Dec 2026 (DEC-076 / DEC-077):** the primary runtime moved off paid Google Cloud services (Vertex AI, Cloud Run, Secret Manager, GCS, Cloud Speech, Cloud Model Armor/SDP APIs, Cloud Trace) onto a **zero-billing local laptop architecture**: local **Ollama** (`qwen3:1.7b` + `all-minilm`), free **Firebase Spark Auth** (RS256 ID tokens verified locally via public certs; optional offline `LOCAL_AUTH_MODE=key`), and **hosted Supabase Postgres + `pgvector` Statement RAG** (`pfa_private.statement_chunks`). All 5 A2A agents, all 12 MCP tools, local Model Armor/DLP regex guardrails, in-memory OpenTelemetry tracing, and the rule-based Autorater run fully locally. The legacy GCP Cloud Run deployment path remains intact behind `APP_RUNTIME=legacy`.

---

## 1. Executive Summary & Solution Context

**Personal Finance AI** is a personal finance ledger and 5-agent AI CFO for Indian bank accounts. It ingests heterogeneous financial documents (searchable/scanned PDF bank statements, receipt images, Excel spreadsheets, and—in legacy cloud mode—Gmail bank alerts), extracts structured transactions with **local Ollama** (or legacy Gemini on Vertex AI), categorizes and reconciles them into one deduplicated PostgreSQL ledger on **Supabase**, indexes statement excerpts into **`pgvector` Statement RAG**, and serves CFO insights, cited chat, and voice/text clarification on top.

### Core Capabilities & FDE Pillars (Local Laptop Primary + Legacy Cloud Compatibility):
1. **Local Structured Ingestion & Statement RAG (Build)**: In `APP_RUNTIME=local`, searchable PDFs (`pypdf`) and Excel workbooks (`pandas`) are read in 6-row bounded batches by local **Ollama** (`qwen3:1.7b`, schema-constrained JSON, `app/local_extraction.py`) with row-count validation and forced human review (`confidence=0`, `requires_human_review=True`). Receipt images and scanned PDF pages use optional local **Tesseract OCR** (`LOCAL_OCR_COMMAND`) + `pypdfium2`. With `ENABLE_STATEMENT_RAG=1`, uploaded PDFs (and offline files via `scripts/index_statements.py`) are DLP-redacted, chunked (520 chars), embedded locally (`all-minilm`, 384-d), and stored in RLS-locked `pfa_private.statement_chunks` (`pgvector`) for cited `[S1]`–`[S3]` retrieval. *(In `APP_RUNTIME=legacy`, Gemini 3.5 Flash reads 2 PDF pages per call in parallel and Gmail sync runs via IMAP.)*
2. **5-Agent A2A Fleet & 13-Tool Ledger MCP Server (Build)**: The root `orchestrator` plus 4 specialist agents (`ingestion-agent`, `reconciliation-agent`, `clarification-agent`, `advisor-agent`) publish A2A Agent Cards at `/.well-known/agent.json` (stored in Supabase `agent_registry`) and delegate in-process via `A2AOrchestrator`. All ledger & RAG tools (13 tools across 4 domains, including `search_statements` for local pgvector RAG) are exposed by `LedgerMCPServer` (`POST /mcp/jsonrpc`, `mcp-types` 2.3.0) and called in-process with per-agent ACLs and HITL approval gates. Zero paid GCP APIs are needed (optional GCP Agent Registry sync returns `403` in local mode).
3. **Guardrails & Local Isolation (Govern)**: Local **Model Armor regex** (prompt-injection blocking/redaction) and local **DLP regex** (PAN, Aadhaar, IFSC, card, email, phone, UPI VPA tokenization while keeping 12-digit UPI/IMPS refs) run in all modes—covering chat prompts, extracted narrations, and Statement RAG chunks before embedding. `app/ollama_model.py` enforces loopback-only `http://127.0.0.1` / `localhost` origins and blocks `*-cloud` tags; `APP_RUNTIME=local` auto-clears paid GCP flags (`MODEL_ARMOR_TEMPLATE`, `SDP_ENABLED`, `ENABLE_CLOUD_TRACE`, `ENABLE_VERTEX_CONTEXT_CACHE`).
4. **Deduplication & Idempotency (Govern)**: A SHA-256 file hash (`ingested_files`) skips already-imported files (and in local mode, spreadsheets claim their hash atomically inside `save_transactions_batch`). Rows upsert on a SHA-256 `row_signature` and cross-source reconcile by 12-digit reference number or matching date/amount/wording; edited rows set `user_locked = TRUE`.
5. **Evaluation & Tracing (Scale)**: A rule-based autorater (`GET /eval/benchmark`) scores fixed examples in `golden_dataset.json` with zero LLM/cloud calls. OpenTelemetry spans (one root trace per chat, insights, upload, or agent workflow) live in a bounded in-memory ring buffer behind `GET /telemetry/traces` with `find_weakest_step()` bottleneck analysis.
6. **Inference Optimization (Optimize)**: In `APP_RUNTIME=local`, all model tiers (`MODEL_NAME`, `MODEL_LITE`, `MODEL_PRO`) map to local `OLLAMA_MODEL`, inference calls serialize through `_model_slot` for 8 GB RAM laptops, chat sends a bounded 2-turn redacted sliding window + truncated MCP snapshot + up to 3 RAG excerpts (`distance <= 0.68`), and structured calls cap output tokens (`num_predict`). *(In `APP_RUNTIME=legacy`, keyword tiering routes between Gemini 3.5 Flash-Lite and Flash with 4-turn sliding compaction.)*
7. **Browser-Native Voice & Natural Language Clarification**: Jarvis Copilot (`MasterCopilotDock.tsx`) and the review modal (`modal.js`) use the **browser's native Web Speech API** (`SpeechRecognition` + `speechSynthesis`) with zero Cloud Speech cost; `/transactions/{id}/clarification-audio` returns `503` in local mode so the modal automatically speaks via `window.speechSynthesis`. Category mapping checks `learned_rules` → deterministic Indian-finance regex (`CATEGORY_RULES`) → local **Ollama** fallback (`VoiceAgent.resolve_category`).
8. **Single Page Application & Free Firebase Spark Auth**: React 19 + TypeScript shell (Vite, Tailwind CSS, React Router). `npm run build:local` (`--mode local-app`) keeps free **Firebase Spark Auth** (Google popup + demo email/password, verified locally by FastAPI via public x509 certs; or optional offline `LOCAL_AUTH_MODE=key`) and talks same-origin to `http://localhost:8080`.

---

## 2. High-Level System Architecture

### 2.1 Primary Topology: Local Laptop + Ollama + Firebase Spark Auth + Supabase + Statement RAG (`APP_RUNTIME=local`)

```mermaid
flowchart TB
    subgraph Client_Tier [Local Browser Client]
        Browser["Browser on Laptop<br/>React 19 + TypeScript SPA (npm run build:local)<br/>Native Web Speech API (Jarvis + Clarification)"]
    end

    subgraph Auth_Free [Free Tier Identity]
        FirebaseAuth["Firebase Spark Auth (Free)<br/>Google Popup / Demo Email+Password<br/>(Optional offline mode: LOCAL_AUTH_MODE=key)"]
    end

    subgraph Local_Backend [Local Laptop Backend: scripts/run_local.py on 127.0.0.1:8080]
        Uvicorn["FastAPI + Uvicorn (APP_RUNTIME=local)<br/>FirebaseAuthMiddleware (RS256 local cert verification + allowlist)"]
        Pipeline["Import Pipeline (main.py)<br/>pypdf + optional local Tesseract OCR"]
        subgraph FiveAgents [5 In-Process A2A Agents + 12 MCP Tools]
            Orch["1. orchestrator (AgenticCFOOrchestrator + Jarvis)"]
            Ingest["2. ingestion-agent (Model Armor + DLP regex)"]
            Reconcile["3. reconciliation-agent (dedupe + balance math)"]
            Clarify["4. clarification-agent (learned_rules + regex + Ollama)"]
            Advisor["5. advisor-agent (MCP tools + Statement RAG + Ollama)"]
            MCP["Ledger MCP Server (12 tools, mcp-types JSON-RPC 2.0)"]
        end
        RAG["Statement RAG (statement_rag.py)<br/>DLP redact -> 520-char chunks -> 384-d embed"]
        OTel["In-Memory OpenTelemetry + Rule Autorater"]
    end

    subgraph Local_AI [Loopback-Only Local Ollama: 127.0.0.1:11434]
        OllamaChat["Chat & Structured Extraction<br/>qwen3:1.7b (serialized _model_slot)"]
        OllamaEmbed["Local Embeddings<br/>all-minilm (384 dimensions)"]
    end

    subgraph Data_Tier [Hosted Supabase PostgreSQL (Free Tier)]
        Supabase["Supabase Postgres (TLS + RLS on all tables)<br/>transactions · budgets · learned_rules · agent_registry"]
        PgVector["pfa_private.statement_chunks (pgvector)<br/>REVOKE ALL FROM PUBLIC + RLS"]
    end

    Browser -- "Free Firebase Sign-In" --> FirebaseAuth
    Browser -- "Same-origin HTTP + Bearer ID token" --> Uvicorn
    Uvicorn --> Pipeline & Orch & Advisor
    Orch --> Ingest & Reconcile & Clarify & Advisor
    Orch & Reconcile & Clarify & Advisor --> MCP
    Pipeline & Clarify & Advisor --> OllamaChat
    Pipeline -- "ENABLE_STATEMENT_RAG=1" --> RAG
    Advisor -- "top-3 excerpts <= 0.68" --> RAG
    RAG --> OllamaEmbed
    RAG --> PgVector
    Uvicorn & MCP & Pipeline --> Supabase
    Uvicorn & Orch & Advisor -.-> OTel
```

### 2.2 Legacy Cloud Topology (`APP_RUNTIME=legacy`, Preserved)

The legacy cloud mode hosts the SPA on Firebase Hosting and runs one container image as two Cloud Run services (`finance-backend` in Tokyo, `finance-backend-demo` in Seoul) backed by Vertex AI Gemini 3.5 Flash / Flash-Lite, Secret Manager, Cloud Storage, Cloud Speech/TTS, Gmail IMAP sync, Cloud Scheduler, and opt-in Cloud Model Armor / SDP / Cloud Trace APIs.

---

## 3. Component Breakdown & Interaction Models

### 3.1. Frontend Single Page Application (SPA)
- **Path**: `app/frontend/` (details in [FRONTEND_GUIDE.md](../app/frontend/FRONTEND_GUIDE.md))
- **Build Toolchain**: Vite 5, TypeScript 5.9 (strict), React 19, React Router 7, Tailwind CSS 3, PostCSS; ESLint with strict type-checked rules; Playwright + axe-core.
- **Production Hosting Strategy**:
  - **Firebase Hosting (Global CDN)**: Production UI is deployed to Firebase Hosting at `https://personal-finance-agent-507010.web.app` (backed by `app/frontend/firebase.json`, which rewrites every path to `/index.html`).
  - **Backend selection**: The signed-in account picks the backend (`src/config/backends.ts`): Google sign-in goes to the personal backend, the demo's email and password sign-in to the demo backend. `VITE_API_BASE_URL` overrides this in local development only.
  - **Local single-origin option**: When `app/frontend/dist/` exists, FastAPI also serves it (`/assets`, and `index.html` at `/`). The Cloud Run image doesn't include the frontend (`.dockerignore`), so in production `/` returns the health payload.
- **Component Hierarchy**:
  - React shell (`src/App.tsx`, `src/shell/`): sign-in gate, sidebar, top bar (period picker, search, theme toggle, user menu), URL state, the Agent Registry screen (`AgentRegistryScreen.tsx`) and the copilot dock (`MasterCopilotDock.tsx`). `src/legacy/bridge.ts` mounts the legacy screens and keeps them in sync with the URL.
  - Legacy vanilla-JS screens (`src/components/`), each mounted inside the shell:
    - `ledger.js`: Transaction table with month filtering (from the URL's `?month=`), search, the statement overview stages (overview → years → months), metrics cards and an edit modal.
    - `analytics.js`: Summary cards, category breakdown, start and end-of-month balances and savings rate.
    - `budgets.js`: Category spending limits with progress bars (warning at 80%, critical at 100%) and budget editing.
    - `recurring.js`: Recurring charges and the cost forecast (from `GET /recurring` and `GET /forecast`).
    - `upload.js`: Drag-and-drop upload with an optional PDF password, result messages and a ledger refresh.
    - `insights.js`: AI CFO recommendation cards and the **Multi-Turn Chat**; markdown is rendered with `marked` and sanitised with DOMPurify.
    - `bankSync.js`: Gmail Bank Sync settings, sync and the statement vault (personal environment only).
    - `modal.js`: Voice clarification modal (Web Speech API for live feedback, browser SpeechSynthesis fallback, Cloud STT/TTS through the backend) and the edit dialogs.
    - `toast.js`: Text-only notification queue supporting stacked alerts.

### 3.2. FastAPI Application & REST Gateway
- **Path**: `app/api.py`, launched primarily via `scripts/run_local.py` (`APP_RUNTIME=local`) on `127.0.0.1:8080` (legacy cloud deployment: two Cloud Run services `finance-backend` and `finance-backend-demo`).
- **Framework**: FastAPI (Asynchronous Server Gateway Interface / ASGI via Uvicorn).
- **Security & Middleware**:
  - `FirebaseAuthMiddleware` (`app/auth.py`): every route except `/health`, `/assets/*`, and the SPA HTML shell requires a verified **Firebase Spark ID token** (RS256, checked locally via `google-auth` public x509 certs + `AUTH_ALLOWED_USERS` allowlist) by default in both local and legacy modes. Setting `LOCAL_AUTH_MODE=key` switches local mode to constant-time `LOCAL_ACCESS_KEY` verification. `/internal/*` returns `403` in local mode and accepts only Cloud Scheduler OIDC tokens in legacy cloud mode.
  - `CORSMiddleware` allows only localhost/127.0.0.1 dev ports and the Firebase Hosting origins (override with `CORS_ALLOWED_ORIGINS`).
  - Uploads: type allowlist (`.pdf`, `.jpg`, `.jpeg`, `.png`, `.xlsx`, `.xls`), 25 MB cap, random per-upload folder under `temp_uploads/`, sanitized filename, deleted after processing. When `ENABLE_STATEMENT_RAG=1`, PDF uploads also invoke `statement_rag.index_pdf()`.

### 3.3. Document Ingestion & AI Routing Pipeline
- **Path**: `app/main.py`, `app/extractor.py`, `app/statement_agent.py`, `app/ai_importer.py`, `app/local_documents.py`, `app/local_extraction.py`, `app/ollama_model.py`, `app/statement_rag.py`
- **Local Ollama Mode (`APP_RUNTIME=local`, primary)**:
  - **`.pdf` Files**: Skips already-imported files (SHA-256 `ingested_files`). Unlocks password-protected PDFs in memory with the uploaded password. `local_documents.pdf_pages()` extracts layout text with `pypdf` (or optional local Tesseract OCR + `pypdfium2` for scanned pages), splits into 6-row bounded batches (`<= 4,500` chars), calls local **Ollama** (`qwen3:1.7b`, schema-constrained JSON), verifies row counts via `count_row_lines()`, and marks every row `confidence=0`, `requires_human_review=True`. When `ENABLE_STATEMENT_RAG=1`, `api.py` then DLP-redacts, chunks (520 chars), embeds via local `all-minilm` (384-d), and upserts excerpts into `pfa_private.statement_chunks`.
  - **`.png`, `.jpg`, `.jpeg` Files**: Uses local Tesseract OCR (`LOCAL_OCR_COMMAND`) via `local_documents.image_text()` and structures the receipt text via `local_extraction.request()` into `ReceiptData` (flagged for human review).
  - **`.xlsx`, `.xls` Files**: `pandas` reads the sheet in 6-row batches (`<= 6,500` chars per batch prompt) through `local_extraction.rows()` and claims `file_hash` atomically inside `save_transactions_batch()`.
- **Legacy Vertex AI Mode (`APP_RUNTIME=legacy`)**: Sends 2 PDF pages per Gemini 3.5 Flash call (up to 6 parallel calls), receipt images directly to Gemini multimodal, and spreadsheets in one Gemini call.
- **After extraction**: Narrations pass local **Model Armor regex** + local **DLP regex** (keeping 12-digit UPI/IMPS refs), `date_guard.fix_years()` repairs misread years, `learned_rules` auto-categorize known payees, and `DatabaseManager.save_transactions_batch()` reconciles and persists rows.

### 3.4. Voice Clarification & Human-In-The-Loop Agent
- **Path**: `app/voice_agent.py`
- **Mechanism**:
  1. Flagged transactions (`requires_human_review = true`, including all locally extracted rows and any row with `< 85%` confidence or unknown category) surface in the review queue.
  2. `/transactions/{id}/clarification` generates the clarification question text.
  3. `/transactions/{id}/clarification-audio` returns `503` in `APP_RUNTIME=local` (Cloud TTS disabled), causing the frontend modal (`modal.js`) to speak automatically via browser-native `window.speechSynthesis`. *(In legacy cloud mode, calls Cloud TTS `en-US-Neural2-F`.)*
  4. The user speaks via the browser's native Web Speech API (`SpeechRecognition`) or types a reply; the frontend submits `text_reply` to `POST /transactions/{id}/resolve`.
  5. `VoiceAgent.resolve_category()` runs deterministic `CATEGORY_RULES` regex first (<1 ms, $0), then falls back to local **Ollama** (`OllamaModel`) in local mode (or Gemini Flash-Lite in legacy mode). Confirmed categories lock the row (`user_locked = TRUE`) and teach a persistent payee rule (`learned_rules`, DEC-051).

### 3.5. Multi-Turn Strategic AI CFO Advisor (Local Ollama + Statement RAG / Legacy Stateless Gemini)
- **Path**: `app/advisor.py`, `POST /insights/chat`, `GET /insights`
- **Local Mode (`APP_RUNTIME=local`, primary)**:
  1. Screens the incoming prompt with local **Model Armor regex** and tokenizes PII with local **DLP regex**.
  2. Extracts any `YYYY-MM` period mentioned in the question (or passed by Jarvis) and calls 4 MCP tools in-process (`get_financial_summary`, `get_recent_transactions`, `project_savings_capacity`, `calculate_emi_and_shortfall`) for verified ledger totals.
  3. When `ENABLE_STATEMENT_RAG=1`, embeds the redacted query with local `all-minilm` and queries `pfa_private.statement_chunks` (`distance <= 0.68`, `LIMIT 3`) for cited statement excerpts (`[S1]`–`[S3]`), embedded as untrusted quoted JSON in the system prompt.
  4. Calls loopback-only **Ollama** (`OLLAMA_MODEL`, serialized `_model_slot`, last 2 redacted history turns), restores PII tokens, and appends sanitized `**Retrieved statement excerpts**` citations. Returns a clear offline notice if Ollama is not running.
- **Legacy Cloud Mode (`APP_RUNTIME=legacy`)**: Uses stateless Vertex AI `start_chat` with 4-turn sliding compaction, keyword tiering (Flash-Lite vs Flash), and opt-in Cloud Model Armor / SDP APIs.

---

## 4. Data Architecture & Database Schema

The persistence layer is managed PostgreSQL on Supabase, connected through a SQLAlchemy engine pool with the `postgresql+pg8000` driver. `_ensure_schema()` creates the whole schema on an empty database (the demo database was set up this way). Every table has row-level security, Supabase's `anon` and `authenticated` roles have no privileges, and the view runs with `security_invoker`.

```mermaid
erDiagram
    CATEGORIES ||--o{ TRANSACTIONS : "classifies"
    TRANSACTIONS ||--o{ ASSETS : "source files"

    CATEGORIES {
        int id PK
        varchar name UK
    }

    TRANSACTIONS {
        serial id PK
        date transaction_date
        numeric amount
        text description
        int category_id FK
        varchar transaction_type
        double ai_confidence_score
        boolean is_self_transfer
        varchar row_signature UK
        boolean requires_human_review
        timestamptz created_at
        boolean user_locked
    }

    ASSETS {
        serial id PK
        int transaction_id FK
        varchar asset_type
        text gcs_uri
        timestamptz created_at
    }

    INGESTED_FILES {
        varchar file_hash PK
        text file_name
        int rows_imported
        timestamptz imported_at
    }

    FINANCIAL_SUMMARY {
        varchar category
        varchar transaction_type
        bigint transaction_count
        numeric total_amount
        numeric avg_amount
    }
```

### 4.1. Table Specifications

#### `categories`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | SERIAL | PRIMARY KEY | Unique category identifier |
| `name` | VARCHAR(100) | UNIQUE, NOT NULL | Standard category (Food, Rent, Utilities, SIP, etc.) |

#### `transactions`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | SERIAL | PRIMARY KEY | Primary key |
| `transaction_date`| DATE | NOT NULL | Execution date |
| `amount` | NUMERIC(12,2)| NOT NULL | Monetary amount (INR) |
| `description` | TEXT | NOT NULL | Transaction merchant/narration |
| `category_id` | INTEGER | FOREIGN KEY -> categories(id), ON DELETE SET NULL | Associated category |
| `transaction_type`| VARCHAR(20) | DEFAULT 'EXPENSE' | 'EXPENSE', 'INCOME', or 'TRANSFER' |
| `ai_confidence_score`| DOUBLE PRECISION | DEFAULT 100.0 | Model confidence (0 to 100) |
| `is_self_transfer` | BOOLEAN | DEFAULT FALSE | Transfer between the owner's own accounts |
| `row_signature` | VARCHAR(64) | NOT NULL, UNIQUE | SHA-256 of `date|amount|description|type` |
| `requires_human_review`| BOOLEAN | DEFAULT FALSE | Flag for low confidence or ambiguous records |
| `created_at` | TIMESTAMPTZ | DEFAULT CURRENT_TIMESTAMP | Ingestion timestamp |
| `user_locked` | BOOLEAN | NOT NULL, DEFAULT FALSE | Edited or confirmed by the user; imports and reconciliation never overwrite it |

#### `ingested_files`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `file_hash` | VARCHAR(64) | PRIMARY KEY | SHA-256 hash of raw file contents |
| `file_name` | TEXT | NOT NULL | Original filename |
| `rows_imported` | INTEGER | NOT NULL | Count of rows read from the file |
| `imported_at` | TIMESTAMPTZ | DEFAULT CURRENT_TIMESTAMP | Processing timestamp |

For statement PDFs the file hash is claimed inside the same database transaction as the rows, so two imports of the same file running at once add nothing the second time (DEC-034); the spreadsheet importer checks the hash before calling Gemini and records it after saving. There is no foreign key between files and transactions; `assets` records which source file each row came from.

#### Other tables
| Table | Holds |
|---|---|
| `assets` | The source document (Cloud Storage or local path) behind each transaction |
| `budgets` | Monthly budget per category (seeded once, then edited on the Budgets screen) |
| `ai_usage` | The demo's daily AI counters per feature (India time) |
| `app_meta` | Small facts about the database, e.g. the marker the demo reset requires |
| `gmail_sync_settings`, `gmail_processed_emails`, `exported_statement_pdfs` | Bank Sync settings (the App Password lives in Secret Manager, not here), processed messages and exported statement PDFs |
| `learned_rules` | Payee pattern → category rules learned from the user's corrections (DEC-051) |
| `agent_audit_log` | MCP tool calls, A2A delegations and approved rule updates |
| `agent_registry` | The Agent Cards, with their Google Cloud Agent Registry URNs |
| `monthly_bank_balances` | Statement-reconciled month start and end balances (DEC-054) |
| `pfa_private.statement_chunks` | **Statement & Monthly Ledger RAG table** (`pgvector`, default ON in local mode): stores `(document_hash, model, page, ordinal)` PK, `filename` (PDF name for `page >= 1`, `Ledger (YYYY-MM)` for `page = 0`), DLP-redacted 520-char `content`, and `vector(384)` `embedding` (Ollama `all-minilm`). Schema has `REVOKE ALL FROM PUBLIC` + RLS enabled, kept outside Supabase's exposed Data API schemas. |
| `pfa_private.transaction_embeddings` | **Per-Transaction Vector table** (`pgvector`, DEC-079, `ON DELETE CASCADE` on `transactions(id)`): stores one DLP-redacted, reference-stripped 384-d Ollama `all-minilm` vector per individual transaction with SHA-256 `content_hash` and `verified` flag (`user_locked` or `confidence >= 85` & non-generic). Powers k-NN auto-categorization of incoming transactions, Master Resolver Tier 8b, and per-transaction hybrid Q&A retrieval. |

#### `financial_summary` (Database View)
```sql
CREATE OR REPLACE VIEW financial_summary WITH (security_invoker = true) AS
SELECT 
    COALESCE(c.name, 'Uncategorized') AS category,
    t.transaction_type,
    COUNT(t.id) AS transaction_count,
    ROUND(SUM(t.amount)::numeric, 2) AS total_amount,
    ROUND(AVG(t.amount)::numeric, 2) AS avg_amount
FROM transactions t
LEFT JOIN categories c ON t.category_id = c.id
GROUP BY COALESCE(c.name, 'Uncategorized'), t.transaction_type
ORDER BY t.transaction_type, total_amount DESC;
```
Only the legacy Streamlit dashboard (`app/frontend.py`) reads this view. The `get_financial_summary` MCP tool queries `transactions` directly, excluding self-transfers and balance-marker rows.

---

## 5. End-to-End Data Flow (Local Ollama + Statement RAG Mode)

```mermaid
sequenceDiagram
    autonumber
    actor User as User / Browser (localhost:8080)
    participant UI as React SPA (build:local)
    participant FB as Firebase Spark Auth
    participant API as Local FastAPI (127.0.0.1:8080)
    participant Agent as Pipeline, RAG & 5 Agents
    participant Ollama as Local Ollama (127.0.0.1:11434)
    participant DB as Hosted Supabase Postgres + pgvector

    User->>UI: Clicks "Continue with Google" (or demo login)
    UI->>FB: Firebase Auth Popup (free Spark tier)
    FB-->>UI: Signed RS256 Firebase ID Token
    User->>UI: Uploads Bank Statement PDF (optional password)
    UI->>API: POST /upload (multipart/form-data, Bearer ID token)
    API->>API: Verify RS256 JWT + allowlist, compute SHA-256, check type/25 MB
    API->>Agent: process_file() -> pypdf / optional Tesseract OCR
    Agent->>Ollama: Structured JSON extraction (6-row batches, qwen3:1.7b)
    Ollama-->>Agent: Validated rows (marked confidence=0, requires_human_review=True)
    Agent->>Agent: Date guard + Model Armor regex + DLP regex + learned rules
    Agent->>DB: Batch save: reconcile, upsert on row_signature, claim file_hash
    opt ENABLE_STATEMENT_RAG=1
        API->>Agent: statement_rag.index_pdf() -> DLP redact + 520-char chunks
        Agent->>Ollama: /api/embed (all-minilm, 384-d vectors, batches of 16)
        Ollama-->>Agent: 384-d embeddings
        Agent->>DB: Upsert into pfa_private.statement_chunks (RLS-protected)
    end
    API-->>UI: 200 OK with row counts & RAG excerpt count
    User->>UI: Asks AI CFO / Jarvis a question
    UI->>API: POST /insights/chat or /agents/orchestrator/command
    API->>Agent: Model Armor regex + DLP redact + 4 MCP SQL tools
    opt ENABLE_STATEMENT_RAG=1
        Agent->>Ollama: /api/embed (query)
        Agent->>DB: Cosine similarity search <= 0.68, LIMIT 3
        DB-->>Agent: Cited statement excerpts [S1]..[S3]
    end
    Agent->>Ollama: /api/chat (verified ledger + untrusted quoted excerpts + last 2 turns)
    Ollama-->>Agent: Concise grounded answer
    Agent->>Agent: Restore DLP tokens & append citation labels
    API-->>UI: 200 OK {reply}
```

---

## 6. Complete REST API Specifications

Every route needs a Firebase ID token from an allowlisted account except `/health`; `/internal/*` accepts only Cloud Scheduler OIDC tokens. Routes marked † count against the demo's daily AI limits.

| Method | Endpoint | Description | Request Body / Parameters | Response Status |
|---|---|---|---|---|
| `GET` | `/` | `index.html` when `app/frontend/dist/` exists (local builds); otherwise the health payload | None | 200 OK |
| `GET` | `/health` | Health check (public) | None | 200 OK (JSON) |
| `GET` | `/me` | Signed-in account, environment, enabled features, demo AI usage | None | 200 OK |
| `POST`| `/upload` † | Upload and import a statement PDF, receipt image or Excel file | Multipart (`file`, optional `password`) | 200 OK; 400, 413, 429 |
| `GET` | `/transactions` | List filtered transactions | `month`, `order_by`, `order_dir`, `type`, `category`, `search`, `requires_review`, `limit` (default 1000) | 200 OK |
| `POST`| `/transactions` | Manually insert a transaction record | JSON (`date`, `description`, `amount`, `category`, `type`) | 200 OK |
| `GET` | `/transactions/months` | Months in the ledger with totals, review counts and reconciled balances | None | 200 OK |
| `GET` | `/transactions/{id}/clarification` | Retrieve text clarification prompt | Path `id` | 200 OK |
| `GET` | `/transactions/{id}/clarification-audio` † | Spoken clarification question (Cloud TTS, MP3) | Path `id`; optional `description`, `amount`, `category` | 200 OK (`audio/mpeg`) |
| `POST`| `/transactions/{id}/resolve` † | Resolve a flagged row by text or voice; learns a payee rule | Form Data (`text_reply` or `audio_file`) | 200 OK |
| `PUT` | `/transactions/{id}` | Update a row; locks it against automatic changes and learns a payee rule | JSON (`description`, `category`, `amount`) | 200 OK |
| `DELETE`| `/transactions/{id}` | Delete a transaction and its asset rows | Path `id` | 200 OK |
| `GET` | `/analytics/summary` | Totals, category breakdown, start and end-of-month balances | `month` (optional, default all time) | 200 OK |
| `GET` | `/recurring` | List identified recurring expenses | None | 200 OK |
| `GET` | `/forecast` | Rule-based cost forecast from the last 7 days, last month and the same months last year | None | 200 OK |
| `GET` | `/budgets` | Category spending limits vs. utilization (All Time multiplies the monthly limits by the months that have expenses) | `month` (optional) | 200 OK |
| `POST`| `/budgets` | Set or update the budget for a category | JSON (`category`, `monthly_budget`) | 200 OK |
| `GET` | `/insights` † | Three AI CFO recommendations | None | 200 OK |
| `POST`| `/insights/chat` † | Multi-turn stateless conversation with the AI CFO advisor | JSON (`message: str`, `history: List[Dict]`, optional `month`) | 200 OK (`{"reply": str}`) |
| `GET` | `/rag/status` | Private Statement & Transaction RAG readiness (`pgvector`, indexed PDFs, ledger months, chunks, per-transaction vectors & verified count) | None | 200 OK |
| `POST`| `/rag/search` † | Direct semantic search across DLP-redacted statement PDFs, monthly ledger chunks, and individual transaction vectors (local Ollama + pgvector) | JSON (`query`, `limit?`, `max_distance?`, `source_type?`) | 200 OK; 400, 503 |
| `POST`| `/rag/index-ledger` | Indexes all Supabase transactions into `pfa_private.transaction_embeddings` (per-tx vectors) + `pfa_private.statement_chunks` (`Ledger (YYYY-MM)`) | JSON (`month?`) | 200 OK; 400, 503 |
| `POST`| `/rag/match-category` | Previews vector k-NN category matching for a description against verified historical transaction vectors | JSON (`description`, `transaction_type?`) | 200 OK; 400 |
| `GET` | `/eval/benchmark` † | Rule-based autorater over the golden dataset | None | 200 OK |
| `GET`, `POST` | `/mcp/tools`, `/mcp/execute`, `/mcp/jsonrpc` | MCP tool catalogue, a direct tool call, and JSON-RPC 2.0 (`initialize`, `ping`, `tools/list`, `tools/call`) | JSON | 200 OK |
| `GET`, `POST` | `/.well-known/agent.json`, `/a2a/agents/{id}/.well-known/agent.json`, `/a2a/agents`, `/a2a/registry`, `/a2a/registry/register`, `/a2a/registry/sync-gcp`, `/a2a/agents/{id}/tasks/send`, `/a2a/delegate` | Agent Cards, the registry, Agent Registry sync and in-process task delegation | JSON | 200 OK |
| `POST`| `/agents/workflow` | Four-agent workflow over a batch of rows passed in the request; returns the processed rows without saving them | JSON | 200 OK |
| `POST`| `/agents/master-resolve`, `/agents/master-resolve/apply` | Rule-based category resolver (dry run unless `auto_apply`) and applying its approved decisions | JSON | 200 OK; 403 |
| `POST`| `/agents/orchestrator/command` | Copilot command (voice or text) about the current screen | JSON (`message`, screen, month, ...) | 200 OK |
| `GET`, `POST`, `DELETE` | `/agents/learned-rules` | Learned payee rules | JSON / `pattern` | 200 OK |
| `GET` | `/agents/audit-trail` | Recent agent audit log entries | `limit` | 200 OK |
| `GET` | `/telemetry/traces` | Recent trace summaries and the weakest step | `limit` | 200 OK |
| `GET`, `POST` | `/api/gmail/settings`, `/api/gmail/sync`, `/api/gmail/statements`, `/api/gmail/statements/{id}/download`, `/api/gmail/statements/{id}/unlock` | Gmail Bank Sync (personal only; 403 in the demo) | JSON | 200 OK |
| `POST`| `/internal/gmail-sync`, `/internal/demo-reset` | Cloud Scheduler jobs (hourly Gmail tick on personal, nightly reset on demo) | None | 200 OK |

---

## 7. Security, Resilience & Scalability Architecture

1. **Zero-Billing Local-First Runtime (`APP_RUNTIME=local`)**:
   - FastAPI and the built SPA run on `127.0.0.1:8080` (`scripts/run_local.py`, `proxy_headers=False`), Ollama inference is restricted to loopback HTTP (`127.0.0.1:11434`, cloud tags blocked) and serialized through `_model_slot` for 8 GB laptops, while free Firebase Spark Auth and free hosted Supabase Postgres + `pgvector` provide sign-in and durable storage at $0/month.
2. **Deterministic Idempotency**:
   - File-level hashes (`ingested_files.file_hash`) skip already-imported PDFs and spreadsheets, and row-level signatures (`transactions.row_signature`) plus cross-source reconciliation update existing ledger rows instead of duplicating them. Statement RAG chunks use a composite primary key `(document_hash, model, page, ordinal)` with `ON CONFLICT DO NOTHING`.
3. **Connection & TLS Resilience**:
   - Database sessions use SQLAlchemy pooling with `pool_pre_ping=True`, explicit session teardown (`finally: db.close()`), and TLS verification (`SUPABASE_SSL_ROOT_CERT` supported) in local mode.
4. **Graceful Degradation**:
   - Clarification and Jarvis voice features fall back cleanly to the browser's native Web Speech API (`SpeechRecognition` + `speechSynthesis`). If Ollama is offline, `FinancialAdvisor._local_chat()` returns a clear local-setup hint; if Statement RAG retrieval fails, the advisor still answers from verified MCP ledger figures and appends a retrieval-unavailable notice.
5. **Sign-in & Database Isolation**:
   - Every protected route verifies a Firebase RS256 ID token against `AUTH_ALLOWED_USERS` (or `LOCAL_ACCESS_KEY` when `LOCAL_AUTH_MODE=key`). Every Supabase table—including `pfa_private.statement_chunks`—has RLS enabled and `anon`/`authenticated` privileges revoked.
6. **Preserved Cloud Portability & Static Portfolio Demo**:
   - The legacy Cloud Run + Firebase Hosting deployment (`Dockerfile`, `scripts/deploy_backend.sh`) remains intact behind `APP_RUNTIME=legacy`, and `npm run build:recorded` produces a zero-backend static portfolio site for GitHub Pages.
