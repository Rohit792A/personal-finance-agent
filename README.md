# Personal Finance AI

**A zero-billing, privacy-first personal finance ledger and 5-agent AI CFO for Indian bank accounts.** Runs locally on your laptop with **Ollama** (chat, structured extraction, and embeddings), **Firebase Spark Auth** (free Google / email+password sign-in), and **hosted Supabase PostgreSQL + `pgvector`** for ledger persistence and **Statement RAG**—with zero paid Google Cloud services required. A legacy Google Cloud (Vertex AI + Cloud Run) deployment path and a static zero-backend **GitHub Pages recorded demo** remain supported in the same codebase.

> **Quick start (Local Ollama + Firebase Spark + Supabase + RAG):** see [docs/LOCAL_OLLAMA.md](docs/LOCAL_OLLAMA.md).

![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.141-009688?logo=fastapi&logoColor=white)
![React 19](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-5.9-3178C6?logo=typescript&logoColor=white)
![Ollama Local AI](https://img.shields.io/badge/Ollama-Local_AI_%2B_RAG-000000?logo=ollama&logoColor=white)
![Supabase pgvector](https://img.shields.io/badge/Supabase-Postgres_%2B_pgvector-3ECF8E?logo=supabase&logoColor=white)
![Firebase Spark Auth](https://img.shields.io/badge/Firebase_Spark-Auth-FFCA28?logo=firebase&logoColor=black)
![License: all rights reserved](https://img.shields.io/badge/license-all_rights_reserved-lightgrey)

**Primary runtime (local laptop):** `http://localhost:8080` via [`scripts/run_local.py`](scripts/run_local.py) (`APP_RUNTIME=local`, local Ollama + Firebase Spark sign-in + hosted Supabase + Statement RAG).

**Recorded demo (public portfolio):** [rohit792a.github.io/personal-finance-agent](https://rohit792a.github.io/personal-finance-agent/) — static GitHub Pages build, no sign-in and no backend ([Try the recorded demo](#try-the-recorded-demo)).

**Legacy cloud deployment:** [personal-finance-agent-507010.web.app](https://personal-finance-agent-507010.web.app) (preserved as `APP_RUNTIME=legacy` for optional Vertex AI + Cloud Run deployments).

> [!NOTE]
> This is a personal project that runs in production for its author. The code is published so you can read and evaluate it; it is **not open source** (see [License](#license)). Real financial data never enters this repository: statements, uploads and owner-specific values are git-ignored (see [Privacy](#security-and-privacy)).

---

## Contents

- [Features](#features)
- [Architecture](#architecture)
- [Tech stack](#tech-stack)
- [Repository layout](#repository-layout)
- [Getting started](#getting-started)
- [Try the recorded demo](#try-the-recorded-demo)
- [Configuration](#configuration)
- [Testing](#testing)
- [Deployment](#deployment)
- [Security and privacy](#security-and-privacy)
- [Documentation](#documentation)
- [Project status](#project-status)
- [License](#license)

---

## Features

**Getting data in**
- **Bank statement PDFs** (HDFC, Kotak, SBI and others). In **local Ollama mode (`APP_RUNTIME=local`)**, `pypdf` extracts page text locally (with optional local **Tesseract OCR** + `pypdfium2` for scanned pages) and sends 6-row bounded batches to local Ollama (`qwen3:1.7b`) with JSON schema validation, row-count checks, and forced human review (`confidence=0`, `requires_human_review=True`). In legacy Vertex AI mode, long statements are read 2 pages per Gemini call in parallel.
- **Password-protected PDFs** are unlocked in memory before extraction using the password entered on the Upload screen (never logged or stored; legacy cloud mode can also check Secret Manager). Uploads are deleted after processing.
- **Receipts and bills** (images, via local Tesseract OCR + Ollama or legacy Gemini multimodal) and **spreadsheets** (`.xlsx`/`.xls`, 6-row Ollama batches or legacy Gemini) through dedicated AI importers.
- **Statement & Transaction Vector RAG (default ON in `APP_RUNTIME=local`, opt out with `ENABLE_STATEMENT_RAG=0`)**: Uploaded PDFs, offline PDFs (`scripts/index_statements.py`), and every individual Supabase transaction (`POST /rag/index-ledger` or `--ledger` CLI, plus live auto-sync on uploads/edits/resolves) are DLP-redacted, embedded locally via Ollama (`all-minilm`, 384 dims), and stored in RLS-locked `pfa_private.statement_chunks` + `pfa_private.transaction_embeddings` (`pgvector`) on Supabase. Powers **vector k-NN auto-categorization** of incoming transactions against verified history (`85–97%` confidence on strong consensus), cited AI CFO / Jarvis hybrid search (`[S1]`–`[S5]`), direct UI search (`/rag/search`, `/rag/match-category`), and the `search_statements` MCP tool.
- **Gmail Bank Sync (Free IMAP in personal local & legacy modes)**: Connects read-only over IMAP SSL (`imap.gmail.com:993`) to strict bank sender allowlists to import daily alerts and monthly PDF/Excel statements with zero-duplicate reconciliation. In `APP_RUNTIME=local`, credentials live strictly in your laptop's git-ignored `.env` (`GMAIL_APP_PASSWORD`, `GMAIL_PDF_PASSWORD`), statement PDFs save locally under `data/monthly_statements/<YYYY-MM>/`, and synced rows automatically run vector k-NN categorization + RAG indexing (`ENABLE_LOCAL_GMAIL_SYNC=0` to opt out; always `403` in demo).

**Keeping the ledger correct**
- **Deduplication at import time.** An incoming row that is already in the ledger (an overlapping statement, a re-import, the other side of a transfer between your own accounts, or an alert with matching merchant/wording) updates that row instead of adding a copy. Evidence is a shared 12-digit UPI/IMPS reference number or matching amount and wording. Each statement file is imported only once (SHA-256).
- **Changes need proof.** A re-import never relabels a row on its own say-so, and rows you edited are locked against automatic changes (`user_locked`).
- **A date guard** keeps AI-extracted dates in the statement's period, preventing wrong-year bugs.
- **A review queue** for low-confidence or locally extracted rows, with text replies or **browser-native Web Speech** input/synthesis (legacy cloud mode also supports Google Cloud STT/TTS).
- **Closed-loop learning.** Every confirmed category becomes a learned payee rule (`learned_rules`). The rule is applied to matching unverified rows, injected into extraction prompts, and enforced on later imports.

**Understanding your money**
- Transactions, Analytics (month start and end balances, category breakdown), Budgets (with All Time scaling across expense months), Recurring & Forecast, and an **AI CFO** chat grounded in the ledger: the backend calls MCP tools for verified SQL financial figures and, when Statement RAG is enabled locally, retrieves up to 5 closest redacted vectors (`[S1]`–`[S5]`) across all indexed individual transactions and PDF statements before synthesizing an answer with local Ollama (or tiered Gemini Flash/Flash-Lite in legacy mode).
- **A copilot dock (Jarvis)** on every screen that answers voice (browser Web Speech API) or text commands about the current page and coordinates all 4 specialist agents.

**5 Agents and governance (zero paid Google services required)**
- **A five-agent platform** (`orchestrator` + `ingestion-agent`, `reconciliation-agent`, `clarification-agent`, `advisor-agent`): each has an A2A Agent Card served at `/.well-known/agent.json` and persisted in Supabase `agent_registry`. The orchestrator delegates in-process through that card registry. In local mode, everything runs locally (optional GCP Agent Registry sync returns `403`).
- **A Ledger MCP server** with 13 tools (ledger queries/updates, statements, semantic Statement RAG search `search_statements`, sync status, deterministic calculators), served as JSON-RPC 2.0 at `POST /mcp/jsonrpc` using `mcp-types` (`mcp` SDK types) and called in-process by the agents.
- **Guardrails**: per-agent identities with least-privilege MCP tool allowlists (HMAC-signed SPIFFE-style workload tokens issued and checked in-process), an HITL approval flag (`human_approved=True` / `auto_execute=False` preview mode) on write tools, an immutable audit log (`agent_audit_log`), local **Model Armor regex** prompt-injection screening, local **DLP regex** PII masking (before Ollama chat, before Statement RAG embedding, and before saving extracted narrations), in-memory **OpenTelemetry** traces (`/telemetry/traces`), and a rule-based **Autorater** (`/eval/benchmark`). Paid Google Cloud governance APIs (Model Armor API, Cloud DLP/SDP API, Cloud Trace export, Vertex Context Cache) are automatically disabled in `APP_RUNTIME=local` and opt-in only in legacy cloud deployments.

**Runtime modes from one codebase**
- **Local Laptop (`APP_RUNTIME=local`, primary)**: Runs locally on `http://localhost:8080` with **Ollama** (local LLM + embeddings), **Firebase Spark Auth** (free Google / email+password sign-in, or optional offline `LOCAL_AUTH_MODE=key`), and **hosted Supabase Postgres + `pgvector` Statement RAG**. Zero paid GCP billing.
- **Recorded Demo (`npm run build:recorded`, public portfolio)**: Static copy on GitHub Pages that replays recorded demo responses with zero backend, Firebase, or Ollama dependencies ([details](#try-the-recorded-demo)).
- **Legacy Cloud (`APP_RUNTIME=legacy`)**: Optional dual Cloud Run deployment (personal + demo) with Vertex AI Gemini, Secret Manager, GCS, Cloud Scheduler, and Gmail Bank Sync.

---

## Architecture

### Primary Mode: Local Laptop + Ollama + Firebase Spark Auth + Supabase + Statement RAG (`APP_RUNTIME=local`)

```mermaid
flowchart LR
    U["Browser<br/>React 19 + TypeScript SPA<br/>(npm run build:local)"] -->|"Firebase Spark Sign-In<br/>(Google / email+password, free tier)"| FA["Firebase Auth<br/>(public x509 certs)"]
    U -->|"Same-origin HTTP + Bearer ID token<br/>(http://localhost:8080)"| API["Local FastAPI Backend<br/>scripts/run_local.py (127.0.0.1:8080)<br/>5 Agents · 12 MCP Tools · Regex Guardrails"]
    API -->|"Loopback HTTP only<br/>(127.0.0.1:11434)"| OL["Local Ollama<br/>Chat/Extract: qwen3:1.7b<br/>Embed: all-minilm (384-d)"]
    API -.->|"Optional local OCR<br/>(scans & receipts)"| OCR["Local Tesseract OCR<br/>+ pypdfium2"]
    API -->|"TLS + RLS"| DB[("Hosted Supabase Postgres<br/>Ledger · Budgets · Learned Rules<br/>pfa_private.statement_chunks (pgvector)")]
    IDX["scripts/index_statements.py"] -->|"Offline PDF RAG indexing"| OL
    IDX --> DB
```

### Legacy Cloud Mode (`APP_RUNTIME=legacy`, preserved)

```mermaid
flowchart LR
    U["Browser<br/>React + TypeScript SPA"] -->|"loads the app"| H["Firebase Hosting"]
    U -->|"sign-in"| FA["Firebase Auth"]
    U -->|"HTTPS + Bearer token"| P["Cloud Run: finance-backend (personal)"]
    U -->|"HTTPS + Bearer token"| D["Cloud Run: finance-backend-demo (demo)"]
    CS["Cloud Scheduler"] -->|"OIDC: /internal/*"| P & D
    P & D --> DB[("Supabase Postgres")]
    P & D --> V["Vertex AI (Gemini 3.5 Flash / Flash-Lite)"]
    P & D --> SM["Secret Manager"]
    P --> GCS["Cloud Storage"]
    P --> GM["Gmail (IMAP)"]
```

Inside the backend, [`app/api.py`](app/api.py) is the FastAPI server entry point (`scripts/run_local.py` or `uvicorn api:app`), while [`app/main.py`](app/main.py) (`process_file`) is the document import pipeline (hash check, unlock, extraction, date guard, narration screening, reconciliation, batch save). When `ENABLE_STATEMENT_RAG=1`, PDF uploads also invoke [`app/statement_rag.py`](app/statement_rag.py) to DLP-redact, chunk, embed locally via [`app/ollama_model.py`](app/ollama_model.py), and store vectors in `pfa_private.statement_chunks`. The 5 agents in `app/mcp/` make ledger writes through the 12-tool MCP server where allowlist and approval checks apply. [docs/APPLICATION_ARCHITECTURE.md](docs/APPLICATION_ARCHITECTURE.md) has the detailed diagrams, and [docs/API.md](docs/API.md) documents every HTTP endpoint.

---

## Tech stack

| Layer | Local Laptop Primary (`APP_RUNTIME=local`, $0/mo) | Legacy Cloud Mode (`APP_RUNTIME=legacy`) |
| --- | --- | --- |
| Backend | Python 3.12, FastAPI, Uvicorn (`127.0.0.1:8080`), SQLAlchemy 2 + `pg8000`, Pydantic 2 (`requirements-local.txt`) | Same + `requirements.txt` (Cloud Run container) |
| AI & Embeddings | **Local Ollama** (`qwen3:1.7b` chat/extraction, `all-minilm` 384-d embeddings; loopback-only) | Gemini 3.5 Flash / Flash-Lite on Vertex AI, Cloud STT / TTS |
| Auth | **Firebase Spark Auth** (free tier, verified locally with `google-auth` + `cryptography` against public x509 certs; or optional offline `LOCAL_AUTH_MODE=key`) | Firebase Auth + Cloud Scheduler OIDC |
| Documents & OCR | `pypdf` (layout text, decryption), `pandas` + `openpyxl`/`xlrd`, optional local **Tesseract OCR** + `pypdfium2`/`pillow` | `pypdf` (2-page parallel PDF chunks), Gemini multimodal vision |
| Agents & MCP | 5 in-process A2A Agent Cards + 12-tool Ledger MCP server (`mcp-types`, JSON-RPC 2.0) + browser Web Speech API | Same + optional Google Cloud Agent Registry sync |
| Frontend | React 19, TypeScript 5.9, Vite 5 (`npm run build:local`), Tailwind CSS 3, React Router 7, DOMPurify + marked | Same (`npm run build` on Firebase Hosting; `build:recorded` on GitHub Pages) |
| Data & Vector RAG | **Hosted Supabase Postgres** (free tier, RLS on all tables) + **`pgvector`** (`pfa_private.statement_chunks`) | Supabase Postgres + Google Cloud Storage (`STATEMENT_BUCKET`) |
| Guardrails & Observability | Local Model Armor regex, local DLP regex, SPIFFE/HMAC workload tokens, HITL gates, in-memory OpenTelemetry + Autorater | Same + opt-in Cloud Model Armor API, Cloud DLP/SDP API, Cloud Trace |
| Quality | pytest (300+ offline unit/RAG/agent tests), ESLint strict, Playwright + axe-core, GitHub Actions | Same |

---

## Repository layout

```text
.
├── app/                        # Backend import root (modules import each other by plain name)
│   ├── api.py                  # FastAPI app: REST, MCP JSON-RPC, A2A endpoints, local SPA serving, RAG upload hook
│   ├── main.py                 # Import pipeline: unlock → hash check → extract → reconcile → save
│   ├── ollama_model.py         # Loopback-only Ollama HTTP client (chat + 384-d embeddings, local-tag guard)
│   ├── statement_rag.py        # Private pgvector Statement RAG (`pfa_private.statement_chunks`) with DLP redaction
│   ├── local_documents.py      # Local PDF layout text extraction + optional Tesseract OCR / pypdfium2
│   ├── local_extraction.py     # Bounded JSON-schema Ollama extraction with forced human-review gating
│   ├── database.py             # Postgres access, schema, lockdown, TLS pooler, cross-source reconciliation
│   ├── statement_agent.py      # Statement reader (local 6-row Ollama batches or legacy parallel Gemini)
│   ├── extractor.py            # Receipt / bill reader (local OCR + Ollama or legacy Gemini)
│   ├── ai_importer.py          # Spreadsheet importer (local 6-row Ollama batches or legacy Gemini)
│   ├── gmail_sync.py           # Gmail alerts and statement attachments (IMAP, legacy cloud mode only)
│   ├── advisor.py              # AI CFO chat & insights (local Ollama + MCP + Statement RAG, or legacy Gemini)
│   ├── voice_agent.py          # Clarification classifier (regex → Ollama/Gemini) & payee-rule learning
│   ├── dedupe.py, date_guard.py
│   ├── owner_profile.py        # Loads owner-only data from the git-ignored app/private/
│   ├── auth.py                 # Firebase ID token (RS256 public certs), optional local access key, OIDC (legacy)
│   ├── security/               # Agent identities (HMAC/SPIFFE), Model Armor screening, DLP masking
│   ├── mcp/                    # Ledger MCP server (12 tools), A2A bus, 5-agent orchestrator, Agent Registry
│   ├── telemetry/, eval/       # OpenTelemetry traces; rule-based autorater and golden dataset
│   └── frontend/               # React + TypeScript SPA (Vite), Firebase Auth, Playwright tests
│       ├── src/auth/           # AuthProvider (Firebase Spark default + optional LocalAuthProvider key mode)
│       ├── src/recorded/       # Recorded demo mode: replays recorded responses, no sign-in or backend
│       └── recorded-demo/      # The recorded responses (written by scripts/record_demo.py)
├── tests/                      # pytest suite (unit, local Ollama/RAG/5-agent, Postgres-backed, opt-in live)
├── scripts/                    # run_local.py, index_statements.py, plus legacy GCP deploy/infra/demo scripts
├── docs/                       # LOCAL_OLLAMA.md, Architecture, API reference, FDE design, developer guide
├── Dockerfile                  # Backend image (legacy Cloud Run deployment)
├── requirements-local.txt      # Minimal zero-GCP dependencies for local Ollama + Firebase Auth runtime
├── requirements.txt            # Full legacy GCP runtime dependencies
├── requirements-dev.txt        # + test tools (pytest)
└── start_services.sh           # Legacy local dev launcher (personal / demo backend, optional Vite)
```

---

## Getting started

### Primary Setup: Local Laptop with Ollama, Firebase Spark Auth & Supabase ($0/mo)

See **[docs/LOCAL_OLLAMA.md](docs/LOCAL_OLLAMA.md)** for the complete Windows/Linux/macOS guide (including Statement RAG setup, 8 GB RAM Ollama tuning, and optional Tesseract OCR). Quick version:

```bash
# 1. Configure .env with your Supabase Postgres credentials, Firebase allowlist, and RAG flag
cp .env.example .env

# 2. Install minimal local backend dependencies (no Vertex AI / GCP Cloud SDKs)
python3.12 -m venv .venv
.venv/bin/pip install -r requirements-local.txt

# 3. Pull local Ollama models
ollama pull qwen3:1.7b
ollama pull all-minilm

# 4. Build the local-mode frontend (uses free Firebase Spark Auth, talks same-origin to localhost:8080)
npm --prefix app/frontend ci
npm --prefix app/frontend run build:local

# 5. Start the app locally on http://localhost:8080
.venv/bin/python scripts/run_local.py
```

Open **`http://localhost:8080`** and sign in with your Firebase Spark account (Google Sign-In or demo email/password). To run fully offline without Firebase Auth, build with `VITE_LOCAL_AUTH_MODE=key npm --prefix app/frontend run build:local` and start with `LOCAL_AUTH_MODE=key`.

### Legacy Cloud Development (`APP_RUNTIME=legacy`)

> [!NOTE]
> The legacy path uses Google Cloud (Vertex AI, Secret Manager, Cloud Storage, Cloud Run). To run your own cloud copy, point `PROJECT_ID`, database settings, `AUTH_ALLOWED_USERS`, and [`app/frontend/src/config/firebase.ts`](app/frontend/src/config/firebase.ts) at your own GCP/Firebase projects.

```bash
python3.12 -m venv venv
venv/bin/pip install -r requirements-dev.txt
./start_services.sh             # legacy personal backend on http://127.0.0.1:8080
./start_services.sh demo        # legacy demo backend on http://127.0.0.1:8081
./start_services.sh stop
```

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for local Postgres setup, frontend dev server proxy, and development workflows.

---

## Try the recorded demo

**[Open the recorded demo](https://rohit792a.github.io/personal-finance-agent/)** (live once GitHub Pages is enabled in repository settings). No sign-in needed.

The recorded demo is this React app built so that it needs no backend, no Firebase and no Google Cloud, so it keeps working after the Cloud Run services are switched off. It is a static site on GitHub Pages.

- Every screen shows responses recorded from the real backend on the demo environment's synthetic data: the 18-month ledger and its review queue, analytics, budgets, recurring payments and the forecast, the Agent Registry with its skills and MCP tools, and the upload of a synthetic statement.
- The AI CFO chat offers the recorded questions as suggestion chips and replays Gemini's recorded answers; other questions get a note listing the recorded ones. The Jarvis copilot works the same way.
- Changes (edits, budgets, category answers, rules, uploads) are acknowledged but not saved.
- A banner shows the recording date, with links to this repository and the demo video.

How it works: [`scripts/record_demo.py`](scripts/record_demo.py) runs the real FastAPI app in-process (FastAPI `TestClient`) against a throwaway local PostgreSQL seeded with the demo data, calls the endpoints the screens use, and saves the responses in [`app/frontend/recorded-demo/recorded/`](app/frontend/recorded-demo/recorded/) with a manifest (recording date, commit, Gemini token usage). `npm run build:recorded` builds the frontend from `src/recorded/main.tsx`; its API client answers every request from those files ([`src/recorded/transport.ts`](app/frontend/src/recorded/transport.ts)). The normal build is unchanged and contains none of this code.

**Preview it locally:**

```bash
cd app/frontend
npm run build:recorded      # served from /personal-finance-agent/ (set PAGES_BASE_PATH to change it)
npm run preview:recorded    # http://localhost:4173/personal-finance-agent/
npm run test:e2e:recorded   # optional: Playwright checks every screen and that no request leaves the site
```

**Re-record it** (for example after a feature change):

```bash
venv/bin/python scripts/record_demo.py           # temporary local PostgreSQL + Gemini on Vertex AI (ADC)
venv/bin/python scripts/record_demo.py --no-ai   # everything except the Gemini calls; costs nothing
venv/bin/python -m pytest tests/test_recorded_fixtures.py -q
```

The recorder needs the PostgreSQL server binaries (`initdb`, `pg_ctl`) or `--database-url` for an empty local database, and Application Default Credentials with Vertex AI access for the AI answers. It never touches Supabase, Secret Manager or the owner profile, and it refuses to run next to a `.env` file. It prints the Gemini token usage and stops at `--max-spend-inr` (default ₹300); a full recording is 13 Gemini calls, about 52,000 tokens. `tests/test_recorded_fixtures.py` (part of the normal test run) checks the files: complete, real AI answers, and nothing that looks like a credential or personal data.

**Publish it on GitHub Pages:** [`.github/workflows/pages.yml`](.github/workflows/pages.yml) builds the recorded demo, checks that its code calls no backend, Firebase or Google service, and deploys it on every push to `main` (or from **Actions → Recorded demo (GitHub Pages) → Run workflow**).

1. Push the repository to GitHub.
2. In the repository, open **Settings → Pages** and under **Build and deployment** set **Source** to **GitHub Actions**.
3. Run the workflow (or re-run its first, failed run). The site appears at `https://<owner>.github.io/personal-finance-agent/`; replace the placeholder links above with it.
4. Optional, under **Settings → Secrets and variables → Actions → Variables**: `DEMO_VIDEO_URL` (shown in the banner), `DEMO_REPO_URL` (defaults to this repository), `PAGES_BASE_PATH` (defaults to the path GitHub Pages reports).

To point the live app at the recorded demo when its backend is unreachable, build it with `VITE_RECORDED_DEMO_URL=https://<owner>.github.io/personal-finance-agent/ npm run build`.

---

## Configuration

The backend reads environment variables, plus an optional git-ignored `.env` in the repository root. [`.env.example`](.env.example) lists every setting with its default. The most important ones:

| Variable | Default | Purpose |
| --- | --- | --- |
| `APP_RUNTIME` | `legacy` (`local` via `scripts/run_local.py`) | `local` runs the zero-billing laptop runtime with Ollama + Statement RAG (auto-clears paid GCP flags); `legacy` runs the Cloud Run / Vertex AI mode |
| `LOCAL_AUTH_MODE` | `firebase` | In `APP_RUNTIME=local`: `firebase` keeps free Firebase Spark Auth (`google.com` / `password`); `key` switches to an offline local access key (`LOCAL_ACCESS_KEY` / `data/local-access.key`) |
| `OLLAMA_URL` / `OLLAMA_MODEL` / `OLLAMA_EMBED_MODEL` | `http://127.0.0.1:11434` / `qwen3:1.7b` / `all-minilm` | Loopback-only Ollama HTTP origin, local chat/extraction model tag, and 384-d embedding model tag (cloud tags rejected) |
| `OLLAMA_CONTEXT` / `OLLAMA_TIMEOUT` | `2048` / `120` | Ollama context window (structured calls use `>= 4096`) and read timeout in seconds |
| `ENABLE_STATEMENT_RAG` | `1` in `local` (`0` in `legacy`) | Enables private pgvector Statement & Ledger RAG (`pfa_private.statement_chunks` on Supabase); set `0` to opt out in local mode |
| `LOCAL_OCR_COMMAND` | (off) | Path to local Tesseract binary for receipt images and scanned PDF pages in `APP_RUNTIME=local` |
| `SUPABASE_SSL_ROOT_CERT` | (OS trust store) | Optional custom CA certificate path for Supabase session pooler TLS verification in local mode |
| `APP_ENV` | `personal` | `personal` or `demo`: picks the database defaults, sign-in allowlist and demo AI limits |
| `FIREBASE_PROJECT_ID` / `AUTH_ALLOWED_USERS` | author's Firebase project / owner allowlist | Firebase project ID and comma-separated `email` or `email:provider` allowlist enforced on every API route |
| `DB_PASS` / `DATABASE_URL` | `.env` (local) or Secret Manager (legacy) / Supabase pooler | Database password and optional full PostgreSQL URL |
| `OWNER_PROFILE_PATH` | `app/private/owner_profile.json` | Owner-only data (own accounts, family/friend payees, reconciled balances; git-ignored) |
| `PROJECT_ID` / `LOCATION` / `MODEL_*` | author's project / `global` / `gemini-3.5-flash*` | Legacy Vertex AI settings (ignored in `APP_RUNTIME=local`, where all tiers map to `OLLAMA_MODEL`) |
| `MODEL_ARMOR_TEMPLATE` / `SDP_ENABLED` / `ENABLE_CLOUD_TRACE` / `ENABLE_VERTEX_CONTEXT_CACHE` | (off) | Legacy opt-in paid Google Cloud governance/tracing/caching flags (auto-cleared in `APP_RUNTIME=local`) |
| `STATEMENT_BUCKET` / `STATEMENT_PAGES_PER_CALL` / `STATEMENT_PARALLEL_CALLS` | (local disk) / `2` / `6` | Legacy Cloud Storage bucket and parallel Gemini statement-reading settings |

**Secrets.** In `APP_RUNTIME=local`, credentials (`DB_PASS`, optional `LOCAL_ACCESS_KEY`) stay in your git-ignored `.env` / `data/local-access.key` on your laptop. In legacy cloud mode, secrets live in Google Secret Manager (`pfa-db-password-personal`, `pfa-db-password-demo`, `pfa-gmail-app-password`, `pfa-statement-passwords`, stored via `scripts/set_secret.sh <name>`).

**Owner profile.** The personal deployment knows a few things about its owner: their own account numbers (internal sweeps), how their name appears in UPI narrations (self-transfers), family and friends whose credits are reimbursements, and statement-reconciled monthly balances. These live in `app/private/owner_profile.json`. Git ignores that file, but Cloud Build still ships it in the backend image. Without the file, the rules fall back to generic keywords and no balances are seeded. The format is in [docs/examples/owner_profile.example.json](docs/examples/owner_profile.example.json).

---

## Testing

```bash
# Backend unit tests: no Google credentials, network or database needed
venv/bin/python -m pytest tests -q

# Postgres-backed reconciliation tests against a throwaway local database
docker run -d --name pfa-reconcile-test -e POSTGRES_HOST_AUTH_METHOD=trust -p 127.0.0.1:55433:5432 postgres:17
TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:55433/postgres venv/bin/python -m pytest tests/test_reconcile_db.py -q

# Live integration suite: calls the real personal database and Gemini, so it is opt-in
PFA_LIVE_TESTS=1 venv/bin/python -m pytest tests/test_fde_integration.py -q

# Frontend
cd app/frontend
npm run typecheck && npm run lint && npm run build
npm run test:e2e                # Playwright + axe; real demo sign-in, mocked backend (see below)
```

The Playwright suite signs in to Firebase with the demo account. It reads the credentials at runtime from `~/.config/personal-finance-agent/demo-login.txt` and never prints them. `E2E_BACKEND=http://127.0.0.1:8081 npm run test:e2e -- integration` runs the integration spec against a local backend instead of mocks.

GitHub Actions runs the backend unit tests and the frontend type-check, lint and build on every push to `main` and every pull request ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)). The suites that need credentials (Postgres, live and Playwright) run locally. The recorded demo has its own Playwright spec, which needs no credentials: `npm run build:recorded && npm run test:e2e:recorded`.

---

## Deployment

| What | How |
| --- | --- |
| One-time infrastructure | `scripts/phase1_infra.sh` creates Artifact Registry, least-privilege service accounts, secret access and the private statement bucket (idempotent) |
| Backend (both Cloud Run services, one image, plus Scheduler jobs) | `scripts/deploy_backend.sh build`, or demo first: `scripts/deploy_backend.sh build demo`, then `scripts/deploy_backend.sh <image-tag> personal` |
| Frontend | `cd app/frontend && npm run build && firebase deploy --only hosting` |
| Recorded demo (GitHub Pages) | Automatic on push to `main` ([`.github/workflows/pages.yml`](.github/workflows/pages.yml)); see [Try the recorded demo](#try-the-recorded-demo) |
| Agent Registry sync | `venv/bin/python scripts/register_gcp_agents.py` |
| Demo data reset (normally nightly via Scheduler) | `APP_ENV=demo venv/bin/python scripts/demo_reset.py` |

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md#deployment-and-rollback) for deployment verification and rollback commands.

---

## Security and privacy

- **Sign-in on every route.** By default in both local and legacy modes, the backend verifies Firebase RS256 ID tokens against Google's public certificates and checks `AUTH_ALLOWED_USERS` on every route except `/health` and the static SPA shell. Optional `LOCAL_AUTH_MODE=key` verifies a constant-time local access key for fully offline runs. `/internal/*` is disabled (`403`) in local mode and restricted to Cloud Scheduler OIDC tokens in legacy cloud mode.
- **Local AI isolation.** `app/ollama_model.py` allows only loopback HTTP origins (`127.0.0.1` / `localhost`), disables proxy env inheritance (`trust_env=False`), blocks redirects, and rejects `*-cloud` Ollama model tags so financial prompts never leave your laptop to a remote LLM.
- **No credentials in code.** Local credentials live in git-ignored `.env` / `data/local-access.key`; legacy cloud secrets live in Secret Manager.
- **The database is locked down.** Every table (including `pfa_private.statement_chunks` for Statement RAG) has row-level security, Supabase's `anon` and `authenticated` roles have no access, `pfa_private` has `REVOKE ALL FROM PUBLIC`, and views run as `security_invoker`.
- **Uploads & RAG safety.** Uploads enforce a type allowlist, a 25 MB cap, random per-upload folders, and sanitized filenames. PDF passwords stay in memory only. Locally extracted transactions are forced to `confidence=0`, `requires_human_review=True`. Statement RAG runs `FinancialDLPPipeline` redaction before chunking/embedding and treats retrieved excerpts (`[S1]`–`[S3]`) as untrusted quoted data inside prompts.
- **AI guardrails.** Local Model Armor regex (prompt-injection blocking) and local DLP regex (PII tokenization) run in all modes, alongside per-agent HMAC/SPIFFE workload tokens, least-privilege MCP tool allowlists, HITL approval gates, and audit logging.
- **Personal data stays out of git.** Statements (`data/`), uploads, screenshots of real transactions, internal workspace logs, and the owner profile (`app/private/`) are all git-ignored.

Found a vulnerability? Please follow [SECURITY.md](SECURITY.md) and don't open a public issue.

---

## Documentation

| Document | What's in it |
| --- | --- |
| [docs/LOCAL_OLLAMA.md](docs/LOCAL_OLLAMA.md) | **Primary setup guide:** running locally on your laptop with Ollama, Firebase Spark Auth, Supabase Postgres, Statement RAG, and optional Tesseract OCR |
| [docs/API.md](docs/API.md) | Complete HTTP, MCP JSON-RPC, and A2A endpoint & request-body reference (including local mode behavior) |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | Entry points (`scripts/run_local.py`, `app/api.py`, `app/main.py`), module maps, local Postgres & Ollama workflows, test tiers, and troubleshooting |
| [docs/APPLICATION_ARCHITECTURE.md](docs/APPLICATION_ARCHITECTURE.md) | System diagrams (Local Ollama + Statement RAG & Legacy GCP), 5-agent workflows, data model, and idempotency design |
| [docs/FDE_ENTERPRISE_ARCHITECTURE.md](docs/FDE_ENTERPRISE_ARCHITECTURE.md) | The Build / Govern / Scale / Optimize design across Local Ollama and Legacy GCP modes: MCP, A2A, identity, Statement RAG, and evaluation |
| [app/frontend/FRONTEND_GUIDE.md](app/frontend/FRONTEND_GUIDE.md) | Frontend structure, `build:local` (Firebase Spark + optional key mode), styling, recorded demo mode, and sanitization |
| [CHANGELOG.md](CHANGELOG.md) | Notable changes by milestone |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Development workflow and conventions |
| [SECURITY.md](SECURITY.md) | Security architecture (local loopback + Firebase Spark + pgvector RLS + legacy GCP) and vulnerability reporting |

---

## Project status

The project runs actively in **zero-billing local laptop mode** (`APP_RUNTIME=local`) with local Ollama (`qwen3:1.7b` + `all-minilm`), free Firebase Spark sign-in, hosted Supabase PostgreSQL + `pgvector` Statement RAG, all 5 A2A agents, and the 12-tool Ledger MCP server—plus the static GitHub Pages recorded demo for public sharing and the preserved legacy GCP Cloud Run deployment path (see [CHANGELOG.md](CHANGELOG.md)).

---

## License

Copyright © 2026 Rohit Kushwaha. **All rights reserved.** The source is published for reading and evaluation only. No license is granted to copy, modify, distribute or deploy it without written permission. See [LICENSE](LICENSE).

Nothing in this repository is financial advice.
