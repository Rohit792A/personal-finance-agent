# Security Policy

This application stores and analyses personal financial data, so security reports are taken seriously and handled first.

## Reporting a vulnerability

**Please don't open a public issue, discussion or pull request for a security problem.**

1. Use GitHub's private reporting: **Security → Report a vulnerability** on this repository.
2. If that isn't available, email **rkushwaha8610@gmail.com** with the subject `SECURITY: personal-finance-agent`.

Please include:
- what an attacker could do, and under which conditions (signed in or not, which environment);
- the steps or a proof of concept, and the affected endpoint, file or commit;
- whether you accessed any data that isn't yours. If you did, stop and say so; don't keep it.

What to expect:
- an acknowledgement within **3 days**;
- an assessment and a fix plan within **10 days**, sooner for anything that exposes data;
- credit in the fix's changelog entry if you want it.

Please give a reasonable amount of time to fix the issue before disclosing it publicly.

## Supported versions

Only the latest code on `main` is supported. The live deployment is rebuilt from it.

## Scope

In scope:
- the backend API (`app/`): authentication and authorization, the `/internal/*` scheduler routes, uploads and file handling, and data exposure between environments (demo vs personal);
- the web app (`app/frontend/`): XSS, token handling, unsafe rendering of AI output;
- the AI paths: prompt injection that leads to data access, unapproved writes or tool misuse;
- secrets or personal data committed to this repository.

Out of scope:
- denial of service, rate-limit exhaustion and volumetric testing against the live services;
- social engineering, phishing and physical attacks;
- findings that need a compromised Google account or device;
- reports from automated scanners without a demonstrated impact.

Please test against a local copy where you can. Don't run automated scans against the live Cloud Run or Firebase endpoints.

## How the application is protected

- **Authentication on every route.** In both the local laptop runtime (`APP_RUNTIME=local`, default `LOCAL_AUTH_MODE=firebase`) and legacy cloud deployments, Firebase ID tokens (RS256) are verified locally against Google's public x509 certificates (`google-auth`) and an allowlist of `email[:provider]` pairs (`AUTH_ALLOWED_USERS`). Optional offline mode (`LOCAL_AUTH_MODE=key`) verifies a 24+ character local access key using constant-time `hmac.compare_digest`. `/internal/*` is disabled (`403`) in local mode and accepts only Cloud Scheduler OIDC tokens in legacy cloud mode. `/health` and the static SPA shell are the only public paths.
- **Local runtime & Ollama isolation.** `scripts/run_local.py` binds strictly to `127.0.0.1:8080` (`proxy_headers=False`). `app/ollama_model.py` enforces loopback-only `http://127.0.0.1` / `http://localhost` origins (disabling redirects and env proxies) and rejects `*-cloud` model tags so local financial prompts cannot leak to remote inference endpoints. `APP_RUNTIME=local` also auto-clears inherited paid GCP flags.
- **Isolated environments.** Personal and demo environments use separate Supabase databases and allowlists; a demo backend refuses to start against the personal database.
- **Secrets.** In local laptop mode, database credentials live in the git-ignored `.env` (and optional `data/local-access.key`); in legacy cloud mode, secrets live in Google Secret Manager with per-service IAM. Nothing secret is committed. The Firebase web config in `app/frontend/src/config/firebase.ts` is public by design.
- **Database & Statement RAG schema.** Row-level security is enabled on every table—including `pfa_private.statement_chunks` (used by Statement RAG)—Supabase's `anon` and `authenticated` roles have no access, `REVOKE ALL ON SCHEMA pfa_private FROM PUBLIC` is applied, and views use `security_invoker`. Local mode enforces TLS verification (`SUPABASE_SSL_ROOT_CERT` supported) to the Supabase pooler.
- **Uploads & local extraction gating.** Uploads are checked against a type allowlist and capped at 25 MB, stored in a random per-upload folder under a sanitized filename, and deleted after processing. PDF passwords stay in memory and are never logged or stored. In local Ollama mode, extracted rows are forced to `confidence=0` and `requires_human_review=True` before persistence.
- **Browser.** CORS is limited to the hosting site and localhost. AI and user content is sanitized (`DOMPurify` allowlist) before rendering.
- **AI, RAG, and agents.** Chat messages are screened for prompt injection (local Model Armor regex) and have PII masked (local DLP regex) before reaching Ollama (or legacy Gemini). Statement RAG runs `FinancialDLPPipeline` redaction before chunking/embedding and marks retrieved `[S1]`–`[S3]` excerpts as untrusted quoted data in the system prompt, with filenames sanitized on citation labels. Each of the 5 agents has a least-privilege MCP tool allowlist and short-lived in-process HMAC/SPIFFE workload tokens; write tools require `human_approved=True` and log every action to `agent_audit_log`. Paid Google Cloud Model Armor and SDP APIs remain opt-in flags in legacy cloud mode and are disabled in local mode.
- **Personal data stays out of git.** Statements (`data/`), uploads, screenshots of real transactions, and owner-specific values (`app/private/`) are git-ignored. The public history starts from a scrubbed snapshot.
