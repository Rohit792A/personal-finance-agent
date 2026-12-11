"""Private statement excerpts indexed by a local Ollama model."""
from dataclasses import dataclass
import json
import re
import textwrap

from sqlalchemy import text

import config
from local_documents import pdf_pages
from ollama_model import embed
from security.dlp import FinancialDLPPipeline

# Keep the query/table outside the public Supabase API schema.
_TABLE = "pfa_private.statement_chunks"


@dataclass(frozen=True)
class Excerpt:
    filename: str
    page: int
    content: str

    def label(self):
        # Filenames are user-supplied. Render them as plain, single-line citation labels.
        safe_name = re.sub(r"[^-\w. ()]", "_", self.filename)[:120]
        return f"{safe_name}, p. {self.page}"


def _vector_type(connection):
    namespace = connection.execute(text("""
        SELECT n.nspname FROM pg_extension e
        JOIN pg_namespace n ON n.oid = e.extnamespace WHERE e.extname = 'vector'
    """)).scalar_one_or_none()
    if namespace is None:
        raise RuntimeError("Enable the vector extension in Supabase before enabling statement RAG.")
    return connection.dialect.identifier_preparer.quote_identifier(namespace)


def initialize(pool):
    with pool.begin() as connection:
        # Serialize schema creation across app processes.
        connection.execute(text("SELECT pg_advisory_xact_lock(1250974623)"))
        namespace = _vector_type(connection)
        connection.execute(text("CREATE SCHEMA IF NOT EXISTS pfa_private"))
        connection.execute(text(f"""
            CREATE TABLE IF NOT EXISTS {_TABLE} (
                document_hash CHAR(64) NOT NULL,
                filename TEXT NOT NULL,
                page INTEGER NOT NULL,
                ordinal INTEGER NOT NULL,
                model TEXT NOT NULL,
                content TEXT NOT NULL,
                embedding {namespace}.vector(384) NOT NULL,
                PRIMARY KEY (document_hash, model, page, ordinal)
            )
        """))
        connection.execute(text("REVOKE ALL ON SCHEMA pfa_private FROM PUBLIC"))
        connection.execute(text(f"ALTER TABLE {_TABLE} ENABLE ROW LEVEL SECURITY"))


def index_pdf(pool, path, document_hash):
    model = config.OLLAMA_EMBED_MODEL
    with pool.connect() as connection:
        found = connection.execute(text(f"""
            SELECT 1 FROM {_TABLE} WHERE document_hash = :hash AND model = :model LIMIT 1
        """), {"hash": document_hash, "model": model}).first()
        if found:
            return 0

    records = []
    for page, content in pdf_pages(path.read_bytes()):
        redacted, _ = FinancialDLPPipeline().redact(content)
        chunks = textwrap.wrap(redacted, width=520)
        records.extend({
            "hash": document_hash, "filename": path.name, "page": page,
            "ordinal": ordinal, "model": model, "content": chunk,
        } for ordinal, chunk in enumerate(chunks))
    for start in range(0, len(records), 16):
        batch = records[start:start + 16]
        for record, vector in zip(batch, embed([record["content"] for record in batch]), strict=True):
            record["embedding"] = json.dumps(vector)
    if not records:
        return 0
    with pool.begin() as connection:
        namespace = _vector_type(connection)
        result = connection.execute(text(f"""
            INSERT INTO {_TABLE} (document_hash, filename, page, ordinal, model, content, embedding)
            VALUES (:hash, :filename, :page, :ordinal, :model, :content, CAST(:embedding AS {namespace}.vector))
            ON CONFLICT DO NOTHING
        """), records)
        return result.rowcount


def retrieve(pool, query):
    with pool.connect() as connection:
        if connection.execute(text(f"SELECT 1 FROM {_TABLE} WHERE model = :model LIMIT 1"),
                              {"model": config.OLLAMA_EMBED_MODEL}).first() is None:
            return []
    (vector,) = embed([query[:480]])
    with pool.connect() as connection:
        namespace = _vector_type(connection)
        rows = connection.execute(text(f"""
            SELECT filename, page, content FROM (
                SELECT filename, page, content, document_hash, ordinal,
                       embedding OPERATOR({namespace}.<=>) CAST(:embedding AS {namespace}.vector) AS distance
                FROM {_TABLE}
                WHERE model = :model
            ) AS candidates
            WHERE distance <= 0.68
            ORDER BY distance, document_hash, page, ordinal
            LIMIT 3
        """), {"embedding": json.dumps(vector), "model": config.OLLAMA_EMBED_MODEL})
        return [Excerpt(*row) for row in rows]
