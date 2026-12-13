"""Serve the native app from this checkout on a loopback interface."""
import os
from pathlib import Path
import secrets
import sys

import uvicorn

root = Path(__file__).resolve().parents[1]
os.chdir(root)
os.environ["APP_RUNTIME"] = "local"
sys.path.insert(0, str(root / "app"))


def main():
    import config

    index = root / "app/frontend/dist/index.html"
    if not index.is_file() or 'name="pfa-runtime" content="local"' not in index.read_text(encoding="utf-8"):
        raise SystemExit("Build the frontend with npm run build:local in app/frontend first.")
    if config.LOCAL_AUTH_MODE == "key":
        if not config.LOCAL_ACCESS_KEY:
            key_file = root / "data/local-access.key"
            key_file.parent.mkdir(exist_ok=True)
            try:
                with key_file.open("x", encoding="ascii") as stream:
                    stream.write(secrets.token_urlsafe(32) + "\n")
            except FileExistsError:
                pass
            config.LOCAL_ACCESS_KEY = key_file.read_text(encoding="ascii").strip()
            print(f"Local sign-in key file: {key_file}", flush=True)
        print("Open http://127.0.0.1:8080 (local access key sign-in)", flush=True)
    else:
        print(
            f"Open http://localhost:8080 (Firebase sign-in; project={config.FIREBASE_PROJECT_ID})",
            flush=True,
        )
    uvicorn.run("api:app", host="127.0.0.1", port=8080, proxy_headers=False)


if __name__ == "__main__":
    main()
