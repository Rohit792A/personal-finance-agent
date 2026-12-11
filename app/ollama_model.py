"""Loopback-only Ollama inference and embeddings."""
import ipaddress
import math
import re
import threading
from types import SimpleNamespace
from urllib.parse import urlsplit

import requests

import config

_model_slot = threading.Lock()


class OllamaError(RuntimeError):
    pass


def _request(path, payload):
    base = urlsplit(config.OLLAMA_URL)
    if (
        base.scheme != "http"
        or not base.hostname
        or not (base.hostname == "localhost" or _is_loopback(base.hostname))
        or base.username or base.password or base.path not in ("", "/")
        or base.query or base.fragment
    ):
        raise OllamaError("OLLAMA_URL must be a loopback HTTP origin.")
    try:
        with _model_slot, requests.Session() as session:
            session.trust_env = False
            response = session.post(
                config.OLLAMA_URL.rstrip("/") + path,
                json=payload,
                timeout=(5, config.OLLAMA_TIMEOUT),
                allow_redirects=False,
            )
            if response.status_code != 200:
                raise OllamaError(f"Ollama returned HTTP {response.status_code}. Check that the configured model is installed.")
            return response.json()
    except (requests.RequestException, ValueError) as error:
        raise OllamaError("Could not complete the request to local Ollama.") from error


def _is_loopback(host):
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _local_model(name):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+(?::[A-Za-z0-9_.-]+)?", name) or re.search(
        r"(?:^|[-:])cloud(?:$|[-:])", name, re.IGNORECASE
    ):
        raise OllamaError("Use an installed local Ollama model tag.")
    return name


def embed(texts):
    vectors = _request("/api/embed", {
        "model": _local_model(config.OLLAMA_EMBED_MODEL),
        "input": list(texts),
        "truncate": False,
    }).get("embeddings")
    if not isinstance(vectors, list) or len(vectors) != len(texts) or any(
        not isinstance(vector, list) or len(vector) != 384
        or not any(vector)
        or any(not isinstance(value, (int, float)) or not math.isfinite(value) for value in vector)
        for vector in vectors
    ):
        raise OllamaError("The embedding model must return 384-dimensional vectors.")
    return vectors


class OllamaModel:
    def generate_content(self, prompt, *, generation_config=None):
        return self.chat([{"role": "user", "content": prompt}], generation_config=generation_config)

    def chat(self, messages, *, generation_config=None):
        settings = generation_config or {}
        structured = settings.get("response_schema") or (
            "json" if settings.get("response_mime_type") == "application/json" else None
        )
        context = max(config.OLLAMA_CONTEXT, 4096) if structured else config.OLLAMA_CONTEXT
        payload = {
            "model": _local_model(config.OLLAMA_MODEL),
            "messages": messages,
            "stream": False,
            "think": False,
            "options": {
                "num_ctx": context,
                "num_predict": min(settings.get("max_output_tokens", 1400 if structured else 350), context // 2),
                "temperature": 0 if structured else 0.3,
            },
        }
        if structured:
            payload["format"] = structured
        result = _request("/api/chat", payload)
        text = result.get("message", {}).get("content", "")
        if not text.strip():
            raise OllamaError("Ollama returned an empty reply.")
        if structured and result.get("done_reason") == "length":
            raise OllamaError("Ollama reached its output limit while reading the document.")
        return SimpleNamespace(
            text=text,
            usage_metadata=SimpleNamespace(
                prompt_token_count=result.get("prompt_eval_count", 0),
                candidates_token_count=result.get("eval_count", 0),
                total_token_count=result.get("prompt_eval_count", 0) + result.get("eval_count", 0),
            ),
        )
