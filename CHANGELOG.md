# Changelog

Notable changes to this project. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). The app deploys continuously from `main` rather than in numbered releases, so entries are grouped by milestone and date.

## [Unreleased]

### Added
- **Zero-Billing Local Laptop Runtime with Ollama, Firebase Spark Auth, Supabase & Statement RAG (`APP_RUNTIME=local`, DEC-076 / DEC-077)**:
  - Local loopback launcher [`scripts/run_local.py`](scripts/run_local.py) serving both FastAPI and the `npm run build:local` (`--mode local-app`) React SPA on `http://localhost:8080`, using minimal dependencies in [`requirements-local.txt`](requirements-local.txt) (zero Vertex AI or paid GCP Cloud SDKs).
  - Loopback-only Ollama HTTP inference & 384-d embeddings ([`app/ollama_model.py`](app/ollama_model.py)), rejecting non-loopback hosts and `*-cloud` model tags.
  - Bounded local document text/OCR extraction ([`app/local_documents.py`](app/local_documents.py), [`app/local_extraction.py`](app/local_extraction.py)) for searchable PDFs (`pypdf`), Excel sheets (`pandas`), and optional local Tesseract OCR (`LOCAL_OCR_COMMAND`) for receipts/scanned pages, forcing `confidence=0` and `requires_human_review=True` on locally extracted rows.
  - **Full Statement & Transaction Vector RAG (`pgvector` on Supabase, DEC-078 / DEC-079)** ([`app/statement_rag.py`](app/statement_rag.py), [`scripts/index_statements.py`](scripts/index_statements.py), [`app/api.py`](app/api.py), [`app/main.py`](app/main.py), [`app/ai_importer.py`](app/ai_importer.py), [`app/mcp/a2a_orchestrator.py`](app/mcp/a2a_orchestrator.py), [`app/mcp/ledger_server.py`](app/mcp/ledger_server.py), [`app/frontend/src/components/insights.js`](app/frontend/src/components/insights.js)):
    - Enabled by default in `APP_RUNTIME=local` (gracefully warns on startup if Supabase `vector` extension is not yet active; opt out with `ENABLE_STATEMENT_RAG=0`).
    - Indexes uploaded/offline PDF statements (`page >= 1`), monthly ledger chunks (`Ledger (YYYY-MM)`, `page = 0`), **and individual per-transaction 384-d vectors** (`pfa_private.transaction_embeddings` with `ON DELETE CASCADE` and `verified` exemplar flags) after local DLP redaction and reference stripping, all SHA-256 idempotent.
    - **Vector k-NN incoming transaction categorization**: automatically matches incoming PDF, receipt, and Excel rows (plus Master Category Resolver Tier 8b `VECTOR_KNN_SIMILARITY`) against verified historical transaction vectors — high-consensus matches auto-categorize at `85–97%` confidence (`requires_human_review = False`), while medium matches pre-fill suggestions for review.
    - **Live auto-sync & hybrid retrieval**: transaction uploads, manual adds, edits, HITL resolutions, deletes, and Master Resolver applies incrementally sync the vector store; `retrieve()` merges per-transaction vectors and PDF/ledger chunks (`[S1]`–`[S5]`) alongside exact MCP SQL totals in AI CFO chat.
    - Added REST endpoints `GET /rag/status`, `POST /rag/search`, `POST /rag/index-ledger`, and `POST /rag/match-category`, exposed `features.statement_rag` on `GET /me`, added the 13th MCP tool `search_statements`, added `--ledger`/`--month` flags to `scripts/index_statements.py`, and built an interactive Statement & Ledger RAG panel inside the AI CFO screen.
  - **Free Local Gmail Bank Sync (`ENABLE_LOCAL_GMAIL_SYNC=1` default in personal local mode, DEC-080)** ([`app/config.py`](app/config.py), [`app/secret_store.py`](app/secret_store.py), [`app/gmail_sync.py`](app/gmail_sync.py), [`app/api.py`](app/api.py), [`app/main.py`](app/main.py), [`app/frontend/src/components/bankSync.js`](app/frontend/src/components/bankSync.js)):
    - Re-enabled `/api/gmail/*` over free read-only Gmail IMAP (`imap.gmail.com:993`) in `APP_RUNTIME=local` (zero GCP Secret Manager / Cloud Storage / Cloud Scheduler required; opt out with `ENABLE_LOCAL_GMAIL_SYNC=0`, demo still `403`).
    - Saves updated `GMAIL_APP_PASSWORD` and `GMAIL_PDF_PASSWORD` safely into the laptop's git-ignored `.env` (`0o600`, newline-injection guarded, never written to Supabase), stores exported PDFs locally under `data/monthly_statements/<YYYY-MM>/`, labels legacy `gs://` rows gracefully, applies vector k-NN categorization to `"Other"` bank alerts, and auto-syncs RAG vectors + PDF chunks on sync/unlock.
  - **Free Firebase Spark Auth in Local Mode (`LOCAL_AUTH_MODE=firebase`, default)**: keeps Google Sign-In and demo email/password verification locally via `google-auth` public x509 certs and `AUTH_ALLOWED_USERS`, while preserving offline access-key sign-in as an opt-in mode (`LOCAL_AUTH_MODE=key` + `VITE_LOCAL_AUTH_MODE=key`).
  - **Structured Local Statement Parser & RAG-Guided Categorization (DEC-081)** ([`app/local_statement_parser.py`](app/local_statement_parser.py), [`app/statement_agent.py`](app/statement_agent.py), [`app/statement_rag.py`](app/statement_rag.py), [`app/main.py`](app/main.py)):
    - Decoupled tabular PDF row extraction from semantic categorization in `APP_RUNTIME=local`: detects bank column headers (Kotak, SBI `Credit`-before-`Debit`, HDFC `Value Dt`, etc.), skips non-transaction cover/disclaimer pages, stitches wrapped UPI narrations and `Chq/Ref` numbers, and verifies every row via running-balance math (`prev_balance ± amount == curr_balance`) in ~0.2 s with zero dropped rows.
    - Fixed false-positive row counting on statement period banners (e.g., `01 Sep 2026 - 30 Sep 2026` on Kotak page 1) that previously aborted imports with `"The local reader missed some rows"`.
    - Added compact single-line row normalization (`" | "` delimiters instead of raw wide ASCII spacing) and recursive batch-splitting fallback (`4 → 2 → 1` row) for unstructured/OCR PDFs.
    - Added non-fatal `suggest_categories_with_rules_and_ollama()` after `learned_rules` and `apply_vector_categorization()`: applies direction-aware Indian merchant regex rules and passes only leftover unknown merchants to local Ollama with top verified RAG few-shot examples from `pfa_private.transaction_embeddings` (keeping human review enabled for new merchants).
  - **Real-Time Logical Ingestion Pipeline View in UI (DEC-082)** ([`app/pipeline_tracker.py`](app/pipeline_tracker.py), [`app/api.py`](app/api.py), [`app/main.py`](app/main.py), [`app/statement_agent.py`](app/statement_agent.py), [`app/statement_rag.py`](app/statement_rag.py), [`app/gmail_sync.py`](app/gmail_sync.py), [`app/frontend/src/components/pipelineView.js`](app/frontend/src/components/pipelineView.js), [`app/frontend/src/components/upload.js`](app/frontend/src/components/upload.js), [`app/frontend/src/components/bankSync.js`](app/frontend/src/components/bankSync.js)):
    - Added a thread-safe `ContextVar`-scoped live pipeline tracker (`GET /pipeline/runs/latest`, `GET /pipeline/runs/{run_id}`) reporting live stage transitions, durations, parser strategy (`deterministic`, `hybrid_fallback`, `ollama_fallback`, `cloud_multimodal`), balance-check pass counts, and RAG categorization counters.
    - Added a reusable 7-node Real-Time Logical Pipeline panel on both **Upload** (replacing the stale hardcoded Gemini progress bar) and **Bank Sync** (above Exported Monthly Bank Statements), polling every 300 ms while an upload or **Retry import** runs and retaining recent run snapshots.
  - **Clean Transaction Titles & Preserved Hidden Bank Narration / UTR (DEC-084)** ([`app/database.py`](app/database.py), [`app/api.py`](app/api.py), [`app/statement_rag.py`](app/statement_rag.py), [`app/mcp/ledger_server.py`](app/mcp/ledger_server.py), [`app/frontend/src/utils/formatters.js`](app/frontend/src/utils/formatters.js), [`app/frontend/src/api/transactions.ts`](app/frontend/src/api/transactions.ts), [`app/frontend/src/components/ledger.js`](app/frontend/src/components/ledger.js), [`app/frontend/src/components/modal.js`](app/frontend/src/components/modal.js)):
    - Added nullable `display_title TEXT` and indexed `utr_reference VARCHAR(32)` columns to `transactions` while keeping raw bank narrations immutable in `description` for cross-source deduplication, reconciliation, and audit.
    - Added deterministic zero-LLM Indian bank narration cleaner (`clean_display_title()`, `extract_payment_rail()`, `extract_primary_utr()`) covering Kotak, HDFC, SBI, UPI, IMPS, NEFT, RTGS, POS, ATM, ACH, Gmail alerts, and Excel-reconciled titles.
    - Updated the Ledger table, Bento cards, Edit modal, Voice Clarification modal, CSV export, and dual search so users see crisp headings (e.g. `"Friends Party"`, `"Swiggy"`) + subtle rail badges with a collapsible `Ref ▾` drawer & 1-click **Copy UTR** button for the hidden raw bank narration, and can rename titles freely without losing UTRs or polluting `learned_rules`.
    - Indexed custom `display_title` alongside redacted raw bank narration in `statement_rag.py` and `get_recent_transactions` MCP tool so AI CFO search finds both custom titles and raw merchant references.
  - **Month-Aware Manual Add Entry, Full Date/Type Edit & Auto-Synced Categories (DEC-085)** ([`app/api.py`](app/api.py), [`app/frontend/src/api/transactions.ts`](app/frontend/src/api/transactions.ts), [`app/frontend/src/components/modal.js`](app/frontend/src/components/modal.js), [`app/frontend/src/components/ledger.js`](app/frontend/src/components/ledger.js), [`app/frontend/src/legacy/bridge.ts`](app/frontend/src/legacy/bridge.ts), [`app/frontend/src/legacy/index.d.ts`](app/frontend/src/legacy/index.d.ts)):
    - Fixed `+ Add Entry` defaulting its date picker to today's month instead of the currently viewed month (e.g., viewing November 2026 now pre-fills `2026-11-30`), auto-synced **Type ↔ Category** (`INCOME` → `Paycheck`, `TRANSFER` → `Transfer`, `Paycheck`/`Bonus`/`Interest` → `INCOME`), added submit loading lock, and automatically switched/announced the saved month while refreshing the TopBar period picker via `LegacyBridge.onDataMutated`.
    - Added **Date** and **Type** editing to `EditTransactionModal` and `PUT /transactions/{id}` (with cross-month Statement RAG sync for both old and destination months) so mistyped dates (e.g. `Dec 30` → `Nov 30`) can be corrected in place.
    - Hardened `POST /transactions` and `PUT /transactions/{id}` to validate `YYYY-MM-DD` dates and safely upsert missing categories instead of falling back to hardcoded `cat_id = 5`.
  - Comprehensive offline test suite [`tests/test_local_ollama_rag.py`](tests/test_local_ollama_rag.py) (46 tests covering local Firebase/key auth, Ollama loopback/cloud-tag guards, local extraction, deterministic Kotak/SBI/HDFC parsing, compact fallback splitting, RAG-guided local categorization, live pipeline tracker & `/pipeline/runs/*` routes, Statement & Transaction Vector RAG, non-blocking coalesced background RAG sync & chunk-vector reuse, clean display titles & hidden UTR preservation, manual add/edit date & category upsert handling, vector k-NN categorization, Master Resolver Tier 8b, hybrid retrieval, incremental auto-sync, `/rag/*` REST APIs, `search_statements` MCP tool ACLs, `VoiceAgent`, local Gmail IMAP `.env` sync, and all 5 agents without paid Google APIs).
  - Setup & operations guide [`docs/LOCAL_OLLAMA.md`](docs/LOCAL_OLLAMA.md) and full documentation refresh across `README.md`, `docs/`, `app/frontend/FRONTEND_GUIDE.md`, `SECURITY.md`, and `.env.example`.
- Senior-developer documentation in `docs/API.md` (complete HTTP, MCP JSON-RPC, and A2A route & schema reference) and `docs/DEVELOPMENT.md` (entry points, module maps, local Postgres workflow, test tiers, extension recipes, and troubleshooting).
- Static recorded demo mode (`npm run build:recorded`, `scripts/record_demo.py`, `.github/workflows/pages.yml`) for zero-backend replay on GitHub Pages.
- Opt-in Google Cloud governance (DEC-063), off by default locally and enabled on both deployed Cloud Run backends in DEC-065 (`us-central1` Model Armor templates `pfa-guard-personal` and `pfa-guard-demo`):
  - `MODEL_ARMOR_TEMPLATE`: the Model Armor API screens chat prompts, statement and receipt text, and the advisor's replies, after the local regex screen.
  - `SDP_ENABLED=1`: Sensitive Data Protection findings are added to the local PII tokens, and statement reference numbers are kept.
  - `ENABLE_CLOUD_TRACE=1`: the OpenTelemetry spans are exported to Cloud Trace.
  - If one of these APIs fails, the local layer's result is used.
- Every Gemini reply's token usage, including tokens served from a cache, is recorded on its trace span and in `PrefixContextCacheManager.get_stats()`.

### Changed
- `ENABLE_VERTEX_CONTEXT_CACHE=1` now creates one explicit Vertex AI cache per model and actually passes it to the advisor's Gemini calls. Today's persona is below gemini-3.5-flash's 4,096-token minimum, so the advisor falls back to normal requests.
- Each chat, insights request and upload is one trace, with the Model Armor, DLP, MCP tool and Gemini calls as child spans.
- The in-memory span store is bounded.

### Fixed
- **Fast transaction saves/edits with Statement RAG enabled (DEC-083)** ([`app/statement_rag.py`](app/statement_rag.py), [`app/api.py`](app/api.py), [`app/database.py`](app/database.py), [`app/security/dlp.py`](app/security/dlp.py)): moved RAG vector sync on interactive creates, edits, resolutions, deletes, and Master Resolve applies onto a non-blocking, debounced/coalesced background worker (`schedule_sync_after_mutation()`), stopped incremental syncs from re-scanning every transaction in the month, reused cached 384-d vectors for unchanged monthly narrative chunks, cached `initialize(pool)` DDL once per process, included `retroactively_updated_ids` from `save_learned_rule()`, and moved per-row local regex DLP logs from `INFO [Cloud DLP]` to `DEBUG [Local DLP]`.
- **VoiceAgent local runtime regression (`app/voice_agent.py`)**: fixed an `UnboundLocalError` in `transcribe_audio()` where a local `config = speech.RecognitionConfig(...)` variable shadowed module `import config` in `APP_RUNTIME=local`, and ensured `OllamaModel` is lazily imported inside `if config.LOCAL_RUNTIME:` across `advisor.py`, `statement_agent.py`, `extractor.py`, and `ai_importer.py`.
- Budgets, All Time (DEC-073): each cap is now the monthly budget times the number of months that have expenses (`months_count` in `GET /budgets`). It used to compare the whole ledger's spending with a single month's budgets, so the 18-month demo ledger showed every category about 1,800% over budget. The screen shows the scaling (e.g. `₹52,000.00/month × 18 months`), Adjust Target still edits the monthly budget, spending just under a cap no longer rounds up to "100% · Over Budget", and the overall figure says "Near Limit" from 80%. The recorded demo's 19 budget responses were re-recorded from the same seed.
- StatementBench v1.1 ingestion fixes (DEC-072): `AISpreadsheetImporter` now accepts bare JSON transaction lists alongside `{"transactions": [...]}`; `ReceiptData.category` defaults `null`/blank categories on uncategorized bank `.xlsx` exports to `"Other"`; `statement_agent.count_row_lines` ignores wrapped `Value Dt + Amount + Balance` continuation lines and `Opening/Closing Balance` summary lines (`0` false coverage warnings and `-41%` tokens/row on value-date layouts); and `app/gemini.py` enforces an idempotent 240 s GAPIC + daemon-thread per-call timeout (`VERTEX_CALL_TIMEOUT_SECONDS`) across `StatementExtractor`, `AISpreadsheetImporter`, and `ReceiptExtractor`.
- The public documentation now says what the code does. The architecture, pitch, handover and audit documents, the README, SECURITY.md and a few module docstrings no longer present local stand-ins (HMAC agent tokens, rule-based autoraters), inactive caching (`ENABLE_VERTEX_CONTEXT_CACHE`), retired infrastructure (the `us-central1` backend, the Cloudflare tunnel) or unmeasured numbers as current facts, and clearly distinguish local defaults from the DEC-065 Cloud Run governance flags. Each pitch-style document starts with a dated accuracy note.

## 2026-11-02: First public release (DEC-062)

### Added
- Public documentation: this changelog, a rewritten README, LICENSE (all rights reserved), SECURITY, CONTRIBUTING, a Code of Conduct, a backend `.env.example`, and issue and pull request templates.
- GitHub Actions CI runs the backend unit tests and the frontend type-check, lint and build. Dependabot covers pip, npm and GitHub Actions.
- `app/owner_profile.py` loads owner-only data from the git-ignored `app/private/owner_profile.json`: own account numbers, family and friend payee names and the reconciled monthly balances. An example lives in `docs/examples/`.

### Changed
- The live integration suite (`tests/test_fde_integration.py`) runs only with `PFA_LIVE_TESTS=1`, because it writes to the real personal database.
- The master resolver's advisor step uses the latest reconciled closing balance instead of a fixed figure. The demo no longer sees the owner's balance.

### Security
- Agent workload tokens are signed with a random per-process key unless `AGENT_WIF_SIGNING_KEY` is set, so no default signing key ships in the code.
- Personal data was removed from code, tests and docs, and the public history starts from that scrubbed snapshot.

### Fixed
- Two ESLint errors, in the Agent Registry screen and the copilot dock.

## Pre-release history

### 2026-11-01: Statement import hardening (DEC-060, DEC-061)
- Long statements are read two pages per Gemini call, six calls in parallel, with checks for cut-off replies and row coverage. A partial read never imports silently.
- Failed Bank Sync imports can be retried, and statement cards show the real import status.
- Password-protected PDFs are unlocked before Gemini sees them, and the Upload screen takes a PDF password. A locked upload now gets a clear 400 instead of a 500.

### 2026-10-25 to 2026-10-27: Reconciliation and the copilot (DEC-054 to DEC-058)
- Statement-reconciled monthly balances (`monthly_bank_balances`) across Kotak and HDFC, with missing months backfilled.
- Excel-over-bank consolidation, and hardened payee-pattern extraction.
- Master multi-agent category resolution (`/agents/master-resolve`) with a review-and-apply step.
- A copilot dock (voice and text) on every screen. Salary and summary figures are normalised to one month.

### 2026-10-22 to 2026-10-23: Agent platform (DEC-049 to DEC-053)
- A four-agent CFO workflow with A2A Agent Cards (the orchestrator delegates in-process), and a Ledger MCP server with a JSON-RPC endpoint built with the official MCP SDK's types.
- Agents registered in Google Cloud Agent Registry, plus an Agent Registry screen in the web app.
- Closed-loop categorisation learning (`learned_rules`).
- Start- and end-of-month balance KPIs. "Previous Balance" rows no longer count as income.

### 2026-10-20: Gemini 3 (DEC-042)
- Every AI feature moved off the retiring Gemini 2.5 to Gemini 3.5 Flash and Flash-Lite on Vertex AI's global endpoint. The model is set per tier, and a retired model name falls back with a warning.

### 2026-10-19: Duplicates and dates (DEC-032 to DEC-035)
- A reviewable, reversible duplicate-cleanup tool.
- Duplicates are stopped at import time: references are matched across labels, a row's type changes only with proof, and each statement file is imported once.
- A year guard on every AI reader.

### 2026-10-18 to 2026-10-19: Phase 1, sign-in and two environments (DEC-025 to DEC-031)
- Firebase sign-in is verified on every route. Personal and demo backends run on Cloud Run from one image, and Cloud Scheduler drives the Gmail sync and the nightly demo reset.
- A deterministic 18-month sample ledger for the demo.
- A React + TypeScript shell with routing, theming and Firebase sign-in, tested with Playwright.

### 2026-10-18: Phase 0, security and correctness (DEC-023, DEC-024)
- Secrets moved to Secret Manager. Every table got row-level security and its grants were revoked. CORS got an allowlist, and uploads got type and size limits plus a path-traversal fix.
- XSS hardening in the web app, a single "needs review" rule, and confidence normalised to 0–100.

### Before 2026-10-18: First versions (DEC-001 to DEC-022)
- A FastAPI + Gemini backend that extracts statements, receipts and spreadsheets, behind a vanilla-JS single-page app, with voice clarification and forecasting. This period closed with the UX audit and the phased overhaul plan.
