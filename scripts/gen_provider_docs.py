"""Writes docs/PROVIDERS.md from the preset catalogue so the docs cannot drift from the app.
   python scripts/gen_provider_docs.py            write the file
   python scripts/gen_provider_docs.py --check    exit 1 if the file is out of date"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
from priorscope.llm.presets import PRESETS  # noqa: E402

HEAD = """# Model providers

Priorscope talks to models through three adapters. Almost everything is the **OpenAI-compatible** adapter, so a service that is
not listed still works if it serves `/chat/completions`: choose **Any other OpenAI-compatible URL**.

| Adapter | Used for |
|---|---|
| `openai` | OpenAI, Gemini, Groq, OpenRouter, Hugging Face, Mistral, gateways, LM Studio, llama.cpp, vLLM and any OpenAI-compatible server |
| `ollama` | Ollama's native API (schema-constrained output, local) |
| `anthropic` | Claude's native API |

**None of these services was tested live.** The adapters are tested against simulated servers that reproduce the quirks listed
below. Addresses were taken from each provider's documentation at the time stated in the last column; providers change them.
"Docs read 2026-11-06" means I read the provider's documentation that day; "from memory" means I did not re-check it.
If one fails, the error message says what to check, and you can edit the Base URL.

## How the app copes with differences between services

- **Rate limits and outages (HTTP 429, 502, 503, 504):** waits (honouring `Retry-After`, at most 60 s) and retries up to 4 times. Free tiers need this.
- **Parameters a server rejects** (`max_tokens` vs `max_completion_tokens`, `temperature`, `response_format`): the request is adapted and the adjustment remembered.
- **JSON output:** asks for JSON mode where supported, otherwise prompts for JSON. Every reply is validated against a schema, and invalid replies are retried with the error appended.
- **Reasoning models** that print `<think>...</think>`: the thinking is removed before parsing.
- **Older Ollama** that accepts only `format: json`: falls back automatically.
- **Clear errors:** wrong key, wrong URL or model name, quota, and "server not running" each get a plain-language hint. Keys are never shown in errors.
- **Extra headers:** optional, for things like OpenRouter's `HTTP-Referer` and `X-Title`. They cannot override the key.

## Privacy rule for gateways

Gateways and routers relay your prompts to other companies' models and may log them. Priorscope therefore treats them as **remote**
even when they listen on this computer (for example OmniRoute at `127.0.0.1`): you get the remote warning, and **offline mode blocks them**.

## Presets
"""

def table(group, title):
    rows = [p for p in PRESETS if p["group"] == group]
    out = [f"\n### {title}\n", "| Service | Base URL | Key | Embeddings | Notes | Address checked |", "|---|---|---|---|---|---|"]
    for p in rows:
        key = "needed" if p["needs_key"] else "not needed"
        if p.get("key_url"):
            key += f" ([get one]({p['key_url']}))"
        notes = p["notes"].replace("|", "/")
        out.append(f"| {p['label']} | `{p['base_url'] or '(you paste it)'}` | {key} | {'yes' if p['embeddings'] else 'no'} | {notes} | {p['checked'] or '-'} |")
    return "\n".join(out) + "\n"


def build() -> str:
    return HEAD + table("local", "Run on this computer") + table("cloud", "Cloud APIs") + table("gateway", "Gateways, routers and other addresses") + """
## Adding a service that is not listed

1. Models, then Add a model provider, then **Any other OpenAI-compatible URL**.
2. Paste the base URL from the service's documentation (usually ends in `/v1`) and its key.
3. Add the profile, press **Load list from provider**, pick a model, and save. Then run **Check this model**.

Azure OpenAI, AWS Bedrock and Vertex AI are not preset. Use their OpenAI-compatible endpoint if they offer one that accepts a bearer key, or put a gateway such as LiteLLM in front.

## Embeddings

Ranking works without embeddings (keyword overlap). To add them, set an embedding model on a provider that has one (Ollama `nomic-embed-text`, OpenAI, Gemini, Mistral, ...) and choose it under Models, Embeddings. Claude and Groq have no embeddings API.
"""


if __name__ == "__main__":
    target = ROOT / "docs" / "PROVIDERS.md"
    text = build()
    if "--check" in sys.argv:
        sys.exit(0 if target.exists() and target.read_text("utf-8") == text else 1)
    target.write_text(text, "utf-8")
    print(f"Wrote {target}")
