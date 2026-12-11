# Run Personal Finance AI with Ollama and Supabase

The React app and FastAPI run on your laptop. Ollama generates answers and embeddings on the same machine. Hosted Supabase continues to hold the ledger. Statement RAG adds redacted excerpts, file names, page numbers and vectors to a private database schema. The Finance Advisor receives up to three excerpts, and SQL-backed ledger tools supply financial figures.

## Start on Windows

Put the Supabase connection details in a project-root .env. If you use the session pooler, copy the values from the Supabase Connect panel. The app constructs the pooler username as postgres followed by a dot and the project reference.

    DB_PASS=your_database_password
    SUPABASE_PROJECT_REF=your_project_reference
    SUPABASE_POOLER_HOST=your_session_pooler_hostname
    SUPABASE_POOLER_PORT=5432

If the system trust store cannot verify the Supabase pooler, download the server root certificate from your Supabase Database Settings and set SUPABASE_SSL_ROOT_CERT to its path. The app still verifies the server hostname.

For a dedicated PostgreSQL instance, DATABASE_URL can replace those settings.

From the checkout in PowerShell:

    py -3.12 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements-local.txt
    ollama pull qwen3:1.7b
    ollama pull all-minilm
    npm.cmd --prefix app/frontend ci
    npm.cmd --prefix app/frontend run build:local
    .\.venv\Scripts\python.exe scripts/run_local.py

If the virtual environment, packages and models are already installed, start at the frontend build. Keep Ollama running on its loopback address. The app serializes inference requests. For a laptop with 8 GB RAM, set OLLAMA_NO_CLOUD=1, OLLAMA_MAX_LOADED_MODELS=1 and OLLAMA_NUM_PARALLEL=1 in the Windows user environment and restart Ollama.

Open http://127.0.0.1:8080. Enter the key from data/local-access.key. The launcher generates it on first run unless LOCAL_ACCESS_KEY is set in the environment or .env. Keep it private. Use Ctrl+C in the terminal to stop the app.

## Enable statement search

1. In your Supabase project, enable the vector extension under Database → Extensions, or run CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions in the SQL editor.
2. Add ENABLE_STATEMENT_RAG=1 to .env and restart the app. On startup it creates the private pfa_private.statement_chunks table. Keep pfa_private out of the project's exposed API schemas.
3. Upload a bank statement PDF. A successful ledger import indexes the PDF for later AI CFO questions. Upload the same file again to retry a failed index without duplicating ledger rows.
4. Ask AI CFO to find an entry by merchant or description. The response lists the retrieved file and page references. Use YYYY-MM to specify the month in a ledger question.

To index previously saved PDFs without importing transactions:

    .\.venv\Scripts\python.exe scripts/index_statements.py "C:\path\statement.pdf"

Download any older files you need from your own storage before indexing them. The app uses the local PDF only for extraction and does not retain the temporary upload. The local redactor detects common identifiers, but free-form excerpts can still contain financial or personal details. Keep statement search disabled for documents you do not want excerpted into hosted Supabase.

## Imports and voice

Searchable PDFs and Excel files use local structured extraction. Check the import against the original, including dates, amounts and totals. The smaller model can miss or misread rows, and uncertain results are held for review. Receipt images and scanned pages require Tesseract. Set LOCAL_OCR_COMMAND to the path of tesseract.exe and install the PDF rendering helpers for scanned PDFs:

    .\.venv\Scripts\python.exe -m pip install pypdfium2 pillow

Use text for transaction clarification. Cloud speech, Gmail sync, Firebase sign-in, Vertex AI, Cloud Storage, Secret Manager and Cloud Scheduler are disabled in this runtime. The existing legacy deployment and the recorded GitHub Pages demo still have their own build paths.

## Publish the project

The personal backend binds to the laptop loopback interface. To share a public portfolio demo, use the repository's existing recorded GitHub Pages build. It serves sample responses and does not depend on your laptop, Supabase credentials or Ollama. Publishing the source or demo does not expose the live personal ledger.
