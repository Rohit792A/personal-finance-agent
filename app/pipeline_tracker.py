"""In-memory real-time logical ingestion pipeline tracker for UI observability (DEC-082).

Tracks live stage-by-stage execution of bank statement / document imports across:
  1. unlock_scan            — PDF Unlock & Page Scan (`statement_agent.py`, `local_documents.py`)
  2. table_parse            — Structured Columnar Parse & Balance Check (`local_statement_parser.py`)
                              or Compact Normalized Ollama Fallback (`statement_agent.py`)
  3. guardrails             — Model Armor & Financial DLP (`security/model_armor.py`, `security/dlp.py`)
  4. bank_and_learned_rules — Self-Transfers, Bank Interest & Learned Rules (`owner_profile.py`, `database.py`)
  5. vector_rag_knn         — Vector RAG k-NN Categorization (`statement_rag.py`)
  6. rules_and_rag_ollama   — Merchant Regex + RAG-Guided Local Ollama (`statement_rag.py`)
  7. ledger_and_rag_sync    — Ledger Dedupe Save & Vector RAG Auto-Sync (`database.py`, `statement_rag.py`)

Uses a `ContextVar` so deep calls (`StatementExtractor`, `main.process_file`, `statement_rag`,
`gmail_sync`) emit live stage transitions without changing existing function signatures.
"""
from __future__ import annotations

from collections import OrderedDict
import contextlib
import contextvars
from datetime import datetime, timezone
import re
import threading
import time
from typing import Any, Dict, Iterator, List, Optional
import uuid

import config

_MAX_RUNS = 20
_RUN_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")

_lock = threading.Lock()
_runs: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
_active_run_id: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "active_pipeline_run_id", default=None
)

STAGE_BLUEPRINT: List[Dict[str, str]] = [
    {
        "id": "unlock_scan",
        "title": "PDF Unlock & Page Scan",
        "subtitle": "Decrypts password-protected PDFs and filters cover/disclaimer pages",
        "module": "app/statement_agent.py · app/local_documents.py",
    },
    {
        "id": "table_parse",
        "title": "Structured Table Parser & Balance Check",
        "subtitle": "Columnar extraction + running-balance math (or compact 4→2→1 Ollama fallback)",
        "module": "app/local_statement_parser.py · app/statement_agent.py",
    },
    {
        "id": "guardrails",
        "title": "Model Armor & Financial DLP",
        "subtitle": "Prompt-injection screening and sensitive PII redaction on narrations",
        "module": "app/security/model_armor.py · app/security/dlp.py",
    },
    {
        "id": "bank_and_learned_rules",
        "title": "Bank Sweeps, Interest & Learned Rules",
        "subtitle": "Matches owner_profile self-transfers, interest credits, and Supabase learned rules",
        "module": "app/owner_profile.py · app/database.py",
    },
    {
        "id": "vector_rag_knn",
        "title": "Vector RAG k-NN Categorization",
        "subtitle": "Embeds descriptions via all-minilm and votes over verified pgvector history",
        "module": "app/statement_rag.py → pfa_private.transaction_embeddings",
    },
    {
        "id": "rules_and_rag_ollama",
        "title": "Merchant Regex + RAG-Guided Local Ollama",
        "subtitle": "Pre-fills leftover new merchants using rules & RAG few-shot examples (review ON)",
        "module": "app/statement_rag.py → local Ollama",
    },
    {
        "id": "ledger_and_rag_sync",
        "title": "Ledger Dedupe Save & Vector RAG Sync",
        "subtitle": "Saves batch, reconciles vs Gmail alerts, indexes PDF chunks & transaction vectors",
        "module": "app/database.py · app/statement_rag.py",
    },
]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sanitize_run_id(raw: Optional[str]) -> str:
    candidate = (raw or "").strip()
    if candidate and _RUN_ID_RE.match(candidate):
        return candidate
    return f"run_{uuid.uuid4().hex[:12]}"


def _default_stages() -> List[Dict[str, Any]]:
    return [
        {
            "id": spec["id"],
            "title": spec["title"],
            "subtitle": spec["subtitle"],
            "module": spec["module"],
            "status": "pending",
            "detail": "",
            "metrics": {},
            "duration_ms": None,
            "_started_mono": None,
        }
        for spec in STAGE_BLUEPRINT
    ]


def _snapshot(run: Dict[str, Any]) -> Dict[str, Any]:
    now_mono = time.monotonic()
    elapsed_ms = (
        run["duration_ms"]
        if run["duration_ms"] is not None
        else int(round((now_mono - run["_started_mono"]) * 1000))
    )
    stages_out = []
    for st in run["stages"]:
        st_dur = st["duration_ms"]
        if st_dur is None and st["status"] == "running" and st["_started_mono"] is not None:
            st_dur = int(round((now_mono - st["_started_mono"]) * 1000))
        stages_out.append({
            "id": st["id"],
            "title": st["title"],
            "subtitle": st["subtitle"],
            "module": st["module"],
            "status": st["status"],
            "detail": st["detail"],
            "metrics": dict(st["metrics"]),
            "duration_ms": st_dur,
        })
    return {
        "run_id": run["run_id"],
        "file_name": run["file_name"],
        "source": run["source"],
        "runtime": run["runtime"],
        "model": run["model"],
        "embed_model": run["embed_model"],
        "parser_mode": run["parser_mode"],
        "status": run["status"],
        "started_at": run["started_at"],
        "finished_at": run["finished_at"],
        "duration_ms": elapsed_ms,
        "error": run["error"],
        "summary": dict(run["summary"]),
        "stages": stages_out,
    }


def start_run(
    *,
    file_name: str,
    source: str = "upload",
    run_id: Optional[str] = None,
) -> str:
    """Creates and registers a new tracked ingestion run; returns its `run_id`."""
    rid = _sanitize_run_id(run_id)
    now_mono = time.monotonic()
    record: Dict[str, Any] = {
        "run_id": rid,
        "file_name": str(file_name or "statement.pdf")[:160],
        "source": source if source in ("upload", "bank_sync") else "upload",
        "runtime": "local_ollama" if config.LOCAL_RUNTIME else "cloud_vertex",
        "model": config.OLLAMA_MODEL if config.LOCAL_RUNTIME else config.MODEL_NAME,
        "embed_model": config.OLLAMA_EMBED_MODEL if config.LOCAL_RUNTIME else None,
        "parser_mode": "pending",
        "status": "running",
        "started_at": _utc_now_iso(),
        "finished_at": None,
        "duration_ms": None,
        "_started_mono": now_mono,
        "error": None,
        "summary": {
            "pages_total": 0,
            "pages_parsed": 0,
            "pages_skipped": 0,
            "rows_extracted": 0,
            "balance_checks_passed": 0,
            "balance_checks_total": 0,
            "self_transfers": 0,
            "learned_rules": 0,
            "vector_auto": 0,
            "vector_suggested": 0,
            "rule_suggested": 0,
            "ollama_suggested": 0,
            "flagged_review": 0,
            "added": 0,
            "already_in_ledger": 0,
            "pdf_chunks_indexed": 0,
            "tx_vectors_synced": 0,
        },
        "stages": _default_stages(),
    }
    with _lock:
        _runs[rid] = record
        _runs.move_to_end(rid)
        while len(_runs) > _MAX_RUNS:
            _runs.popitem(last=False)
    return rid


def active_run_id() -> Optional[str]:
    return _active_run_id.get()


@contextlib.contextmanager
def track_run(
    *,
    file_name: str,
    source: str = "upload",
    run_id: Optional[str] = None,
) -> Iterator[str]:
    """Context manager that binds a new pipeline run to the current execution context."""
    rid = start_run(file_name=file_name, source=source, run_id=run_id)
    token = _active_run_id.set(rid)
    try:
        yield rid
    except Exception as exc:
        fail_run(str(exc), run_id=rid)
        raise
    else:
        complete_run(run_id=rid)
    finally:
        _active_run_id.reset(token)


def _find_stage(run: Dict[str, Any], stage_id: str) -> Optional[Dict[str, Any]]:
    for st in run["stages"]:
        if st["id"] == stage_id:
            return st
    return None


def update_stage(
    stage_id: str,
    status: str,
    *,
    detail: Optional[str] = None,
    metrics: Optional[Dict[str, Any]] = None,
    run_id: Optional[str] = None,
) -> None:
    """Updates one logical stage's status, live message, metrics, and duration."""
    rid = run_id or _active_run_id.get()
    if not rid:
        return
    now_mono = time.monotonic()
    with _lock:
        run = _runs.get(rid)
        if not run:
            return
        st = _find_stage(run, stage_id)
        if not st:
            return
        if status == "running" and st["_started_mono"] is None:
            st["_started_mono"] = now_mono
        if status in ("done", "skipped", "error"):
            if st["_started_mono"] is not None:
                st["duration_ms"] = int(round((now_mono - st["_started_mono"]) * 1000))
            elif st["duration_ms"] is None:
                st["duration_ms"] = 0
        st["status"] = status
        if detail is not None:
            st["detail"] = str(detail)[:240]
        if metrics:
            st["metrics"].update(metrics)


def update_run_meta(
    *,
    parser_mode: Optional[str] = None,
    summary_updates: Optional[Dict[str, Any]] = None,
    run_id: Optional[str] = None,
) -> None:
    """Updates top-level parser strategy or live KPI summary counters."""
    rid = run_id or _active_run_id.get()
    if not rid:
        return
    with _lock:
        run = _runs.get(rid)
        if not run:
            return
        if parser_mode:
            run["parser_mode"] = parser_mode
        if summary_updates:
            run["summary"].update(summary_updates)


def complete_run(run_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Marks the run completed (leaving already-error/skipped stages intact)."""
    rid = run_id or _active_run_id.get()
    if not rid:
        return None
    now_mono = time.monotonic()
    with _lock:
        run = _runs.get(rid)
        if not run:
            return None
        if run["status"] == "running":
            run["status"] = "completed"
            run["finished_at"] = _utc_now_iso()
            run["duration_ms"] = int(round((now_mono - run["_started_mono"]) * 1000))
            for st in run["stages"]:
                if st["status"] == "running":
                    st["status"] = "done"
                    if st["_started_mono"] is not None:
                        st["duration_ms"] = int(round((now_mono - st["_started_mono"]) * 1000))
        return _snapshot(run)


def fail_run(error: str, run_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Marks the active stage (if any) and the run as failed."""
    rid = run_id or _active_run_id.get()
    if not rid:
        return None
    now_mono = time.monotonic()
    clean_err = str(error or "Ingestion failed")[:300]
    with _lock:
        run = _runs.get(rid)
        if not run:
            return None
        run["status"] = "failed"
        run["error"] = clean_err
        run["finished_at"] = _utc_now_iso()
        run["duration_ms"] = int(round((now_mono - run["_started_mono"]) * 1000))
        marked = False
        for st in run["stages"]:
            if st["status"] == "running":
                st["status"] = "error"
                st["detail"] = clean_err
                if st["_started_mono"] is not None:
                    st["duration_ms"] = int(round((now_mono - st["_started_mono"]) * 1000))
                marked = True
        if not marked:
            # Mark first pending stage as error if failure happened before any stage started
            for st in run["stages"]:
                if st["status"] == "pending":
                    st["status"] = "error"
                    st["detail"] = clean_err
                    st["duration_ms"] = 0
                    break
        return _snapshot(run)


def get_run(run_id: str) -> Optional[Dict[str, Any]]:
    with _lock:
        run = _runs.get((run_id or "").strip())
        return _snapshot(run) if run else None


def get_latest_run() -> Optional[Dict[str, Any]]:
    with _lock:
        if not _runs:
            return None
        latest = next(reversed(_runs.values()))
        return _snapshot(latest)


def list_recent_runs(limit: int = 5) -> List[Dict[str, Any]]:
    safe_limit = max(1, min(int(limit), _MAX_RUNS))
    with _lock:
        items = list(reversed(_runs.values()))[:safe_limit]
        return [
            {
                "run_id": r["run_id"],
                "file_name": r["file_name"],
                "source": r["source"],
                "parser_mode": r["parser_mode"],
                "status": r["status"],
                "started_at": r["started_at"],
                "duration_ms": (
                    r["duration_ms"]
                    if r["duration_ms"] is not None
                    else int(round((time.monotonic() - r["_started_mono"]) * 1000))
                ),
                "rows_extracted": r["summary"].get("rows_extracted", 0),
                "added": r["summary"].get("added", 0),
            }
            for r in items
        ]


def clear_runs() -> None:
    """Test helper to reset in-memory run history."""
    with _lock:
        _runs.clear()
