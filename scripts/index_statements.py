"""Index a previously downloaded local PDF without changing the ledger."""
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
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args()

    import config
    from database import DatabaseManager
    from statement_agent import decrypt_pdf, pdf_needs_password
    from statement_rag import index_pdf, initialize

    if not config.ENABLE_STATEMENT_RAG:
        parser.error("Set ENABLE_STATEMENT_RAG=1 in the project .env first.")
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
    finally:
        database.close()


if __name__ == "__main__":
    main()
