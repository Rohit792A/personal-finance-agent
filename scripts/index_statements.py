"""Index local PDF statements and/or existing Supabase ledger rows for Statement RAG."""
import argparse
import hashlib
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

root = Path(__file__).resolve().parents[1]
os.environ["APP_RUNTIME"] = "local"
sys.path.insert(0, str(root / "app"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path, help="Local PDF bank statement files to index")
    parser.add_argument(
        "--ledger",
        action="store_true",
        help="Index existing transactions from Supabase Postgres into private pgvector RAG",
    )
    parser.add_argument(
        "--month",
        default=None,
        help="Optional YYYY-MM filter when using --ledger (default: all months)",
    )
    args = parser.parse_args()

    if not args.files and not args.ledger:
        parser.error("Provide one or more PDF files and/or pass --ledger to index Supabase transactions.")

    import config
    from database import DatabaseManager
    from statement_agent import decrypt_pdf, pdf_needs_password
    from statement_rag import index_ledger, index_pdf, initialize

    if not config.ENABLE_STATEMENT_RAG:
        parser.error("Statement RAG is disabled (ENABLE_STATEMENT_RAG=0). Remove or set ENABLE_STATEMENT_RAG=1 in .env.")
    database = DatabaseManager()
    try:
        initialize(database.pool)
        for file in args.files:
            if file.suffix.lower() != ".pdf" or not file.is_file():
                parser.error(f"Choose an existing PDF: {file}")
            data = file.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            if pdf_needs_password(data):
                from getpass import getpass

                data = decrypt_pdf(data, [getpass(f"Password for {file.name}: ")])
                if data is None:
                    parser.error(f"The password did not unlock {file.name}.")
            with TemporaryDirectory() as directory:
                unlocked = Path(directory) / file.name
                unlocked.write_bytes(data)
                count = index_pdf(database.pool, unlocked, digest)
            print(f"{file.name}: {count} new excerpts")

        if args.ledger:
            summary = index_ledger(database.pool, month=args.month)
            print(
                f"Ledger RAG ({summary['model']}): {summary['transactions_indexed']} transaction vector(s) indexed "
                f"({summary['transactions_unchanged']} unchanged, {summary['verified_transactions']} verified for auto-categorization); "
                f"{summary['months_indexed']} month(s) chunked ({summary['months_unchanged']} unchanged, {summary['chunks_indexed']} new chunks)."
            )
    finally:
        database.close()


if __name__ == "__main__":
    main()
