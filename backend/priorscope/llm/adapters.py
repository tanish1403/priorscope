"""OpenAI-compatible, Ollama-native and Anthropic-native adapters (httpx, no SDKs)."""
from __future__ import annotations

import time
from typing import Any

import httpx

from .base import Capabilities, LLMResult, ProviderError, with_schema_hint

TIMEOUT = httpx.Timeout(300.0, connect=15.0)
RETRY_STATUS = {429, 502, 503, 504}     # rate limits and temporary outages: wait and try again
MAX_ATTEMPTS = 4
MAX_WAIT = 60.0
HINTS = {401: "The API key was rejected. Check that it is correct and not expired.",
         403: "Access was refused. Check the key's permissions, region and plan.",
         404: "Not found. Check the base URL (many services need /v1 at the end) and the model name.",
         429: "Rate limit or quota reached. Free tiers are strict; wait a bit, pick another model, or use a different provider."}


def _sleep(seconds: float) -> None:      # module level so tests can replace it
    time.sleep(seconds)


def _retry_wait(resp: httpx.Response, attempt: int) -> float:
    try:
        return min(max(float(resp.headers.get("retry-after", "")), 0.5), MAX_WAIT)
    except ValueError:
        return min(2.0 * (2 ** attempt), MAX_WAIT)


def _raise(resp: httpx.Response, who: str) -> None:
    if resp.status_code >= 400:
        body = resp.text[:300].replace("\n", " ")
        hint = HINTS.get(resp.status_code, "")
        # never echo request headers/keys; only status and a short body
        raise ProviderError(f"{who}: HTTP {resp.status_code}: {body}" + (f" Hint: {hint}" if hint else ""))


class _Base:
    def __init__(self, name: str, base_url: str, api_key: str, model: str, embed_model: str,
                 is_local: bool, transport: httpx.BaseTransport | None = None,
                 extra_headers: dict | None = None):
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.embed_model = embed_model
        self.is_local = is_local
        self.extra_headers = dict(extra_headers or {})
        self._client = httpx.Client(timeout=TIMEOUT, transport=transport)

    def _send(self, method: str, path: str, headers: dict | None, payload: dict | None = None) -> httpx.Response:
        merged = {**self.extra_headers, **(headers or {})}      # credentials always win over extras
        for attempt in range(MAX_ATTEMPTS):
            try:
                r = self._client.request(method, self.base_url + path, json=payload, headers=merged)
            except httpx.HTTPError as e:
                raise ProviderError(f"{self.name}: could not connect to {self.base_url} ({type(e).__name__}). "
                                    "Is the server running and the address correct?") from None
            if r.status_code in RETRY_STATUS and attempt < MAX_ATTEMPTS - 1:
                _sleep(_retry_wait(r, attempt))
                continue
            break
        _raise(r, self.name)
        return r

    def _post(self, path: str, payload: dict, headers: dict | None = None) -> dict:
        try:
            return self._send("POST", path, headers, payload).json()
        except ValueError:
            raise ProviderError(f"{self.name}: response was not JSON") from None

    def _get(self, path: str, headers: dict | None = None) -> dict:
        try:
            return self._send("GET", path, headers).json()
        except ValueError:
            raise ProviderError(f"{self.name}: response was not JSON") from None


class OpenAICompatible(_Base):
    """Works with OpenAI, Ollama /v1, llama.cpp, vLLM, LM Studio, OpenRouter and gateways."""

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._drop: set[str] = set()          # parameters this server rejected; not sent again
        self._tokens_key = "max_tokens"       # newer OpenAI models want max_completion_tokens

    def complete(self, system, user, *, json_schema=None, temperature=0.0, max_tokens=2048):
        payload: dict[str, Any] = {
            "model": self.model, "temperature": temperature, self._tokens_key: max_tokens,
            "messages": [{"role": "system", "content": with_schema_hint(system, json_schema)},
                         {"role": "user", "content": user}],
        }
        if json_schema:
            payload["response_format"] = {"type": "json_object"}
        for k in self._drop:
            payload.pop(k, None)
        t0 = time.time()
        for _ in range(5):
            try:
                data = self._post("/chat/completions", payload, self._headers())
                break
            except ProviderError as e:
                # Providers differ in what they accept. Adapt once per problem, remember it, and retry.
                msg = str(e).lower()
                if "http 400" not in msg and "http 422" not in msg:
                    raise
                if "max_completion_tokens" in msg and "max_tokens" in payload:
                    payload["max_completion_tokens"] = payload.pop("max_tokens")
                    self._tokens_key = "max_completion_tokens"
                elif "max_tokens" in msg and "max_completion_tokens" in payload:
                    payload["max_tokens"] = payload.pop("max_completion_tokens")
                    self._tokens_key = "max_tokens"
                elif "temperature" in msg and "temperature" in payload:
                    payload.pop("temperature")
                    self._drop.add("temperature")
                elif "response_format" in payload:
                    payload.pop("response_format")
                    self._drop.add("response_format")
                elif "max_tokens" in payload or "max_completion_tokens" in payload:
                    for k in ("max_tokens", "max_completion_tokens"):
                        payload.pop(k, None)
                    self._drop.update({"max_tokens", "max_completion_tokens"})
                else:
                    raise
        else:
            raise ProviderError(f"{self.name}: the server kept rejecting the request parameters.")
        try:
            text = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError):
            raise ProviderError(f"{self.name}: unexpected response shape") from None
        u = data.get("usage") or {}
        return LLMResult(text, str(data.get("model", "")), u.get("prompt_tokens"),
                         u.get("completion_tokens"), time.time() - t0)

    def embed(self, texts):
        data = self._post("/embeddings", {"model": self.embed_model or self.model, "input": texts},
                          self._headers())
        try:
            return [d["embedding"] for d in sorted(data["data"], key=lambda d: d["index"])]
        except (KeyError, TypeError):
            raise ProviderError(f"{self.name}: unexpected embeddings response") from None

    def list_models(self):
        data = self._get("/models", self._headers())
        return sorted(m["id"] for m in data.get("data", []) if "id" in m)

    def capabilities(self):
        return Capabilities(json_schema=False, json_mode=True, embeddings=True,
                            notes=["Structured output uses JSON mode when supported, "
                                   "otherwise prompt-for-JSON with strict validation."])


class Ollama(_Base):
    def complete(self, system, user, *, json_schema=None, temperature=0.0, max_tokens=2048):
        payload: dict[str, Any] = {
            "model": self.model, "stream": False,
            "messages": [{"role": "system", "content": with_schema_hint(system, json_schema)},
                         {"role": "user", "content": user}],
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }
        if json_schema:
            payload["format"] = json_schema  # Ollama supports schema-constrained output
        t0 = time.time()
        try:
            data = self._post("/api/chat", payload)
        except ProviderError as e:
            # Older Ollama versions accept only format="json", not a schema.
            if json_schema and "HTTP 400" in str(e):
                payload["format"] = "json"
                data = self._post("/api/chat", payload)
            else:
                raise
        try:
            text = data["message"]["content"]
        except (KeyError, TypeError):
            raise ProviderError(f"{self.name}: unexpected response shape") from None
        return LLMResult(text, str(data.get("model", "")), data.get("prompt_eval_count"),
                         data.get("eval_count"), time.time() - t0)

    def embed(self, texts):
        data = self._post("/api/embed", {"model": self.embed_model or self.model, "input": texts})
        try:
            return data["embeddings"]
        except KeyError:
            raise ProviderError(f"{self.name}: unexpected embeddings response") from None

    def list_models(self):
        data = self._get("/api/tags")
        return sorted(m["name"] for m in data.get("models", []))

    def capabilities(self):
        return Capabilities(json_schema=True, json_mode=True, embeddings=True,
                            notes=["Schema-constrained decoding available."])


class Anthropic(_Base):
    API_VERSION = "2023-06-01"

    def _headers(self) -> dict:
        return {"x-api-key": self.api_key, "anthropic-version": self.API_VERSION}

    def complete(self, system, user, *, json_schema=None, temperature=0.0, max_tokens=2048):
        payload = {"model": self.model, "max_tokens": max_tokens, "temperature": temperature,
                   "system": with_schema_hint(system, json_schema),
                   "messages": [{"role": "user", "content": user}]}
        t0 = time.time()
        data = self._post("/v1/messages", payload, self._headers())
        try:
            text = "".join(b.get("text", "") for b in data["content"] if b.get("type") == "text")
        except (KeyError, TypeError):
            raise ProviderError(f"{self.name}: unexpected response shape") from None
        u = data.get("usage") or {}
        return LLMResult(text, str(data.get("model", "")), u.get("input_tokens"),
                         u.get("output_tokens"), time.time() - t0)

    def embed(self, texts):
        raise ProviderError("Anthropic provides no embeddings API; assign an embedding model "
                            "from another provider profile (e.g. local Ollama).")

    def list_models(self):
        data = self._get("/v1/models?limit=100", self._headers())
        return [m["id"] for m in data.get("data", [])]

    def capabilities(self):
        return Capabilities(json_schema=False, json_mode=False, embeddings=False,
                            notes=["Structured output uses prompt-for-JSON with strict validation."])


ADAPTERS = {"openai": OpenAICompatible, "ollama": Ollama, "anthropic": Anthropic}
DEFAULT_URLS = {"openai": "https://api.openai.com/v1", "ollama": "http://127.0.0.1:11434",
                "anthropic": "https://api.anthropic.com"}


def build_provider(adapter: str, *, name: str, base_url: str, api_key: str, model: str,
                   embed_model: str, is_local: bool, offline: bool,
                   transport: httpx.BaseTransport | None = None, extra_headers: dict | None = None):
    if adapter not in ADAPTERS:
        raise ProviderError(f"Unknown adapter '{adapter}'.")
    if offline and not is_local:
        raise ProviderError("Offline mode is on: remote providers are blocked.")
    return ADAPTERS[adapter](name, base_url or DEFAULT_URLS[adapter], api_key, model, embed_model,
                             is_local, transport, extra_headers)
