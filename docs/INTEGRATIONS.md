# Integrations

## Language models (any)

See [PROVIDERS.md](PROVIDERS.md). Local tools (Ollama, LM Studio, llama.cpp, vLLM, Jan, Hugging Face servers such as `transformers serve`, TGI and TEI) and cloud services (OpenAI, Claude, Gemini, Groq, OpenRouter, Hugging Face Inference Providers, Mistral, DeepSeek, xAI, Together, Fireworks, Cerebras, NVIDIA, GitHub Models) and gateways (OmniRoute, FreeLLMAPI, LiteLLM, any OpenAI-compatible URL) all connect from the **Models** page, with no code changes. A service that speaks neither the OpenAI-style API nor Ollama's or Claude's native API needs a small adapter (see below) or a gateway in front of it.

## Paper sources

arXiv, Crossref, Semantic Scholar and OpenAlex (key required). See [SOURCES.md](SOURCES.md). CORE, PubMed, and a private library of your own PDFs or Zotero export are **not built**.

## Scripting and other tools

There is **no public, token-based HTTP API**. The web app's own API uses a session cookie plus a CSRF header and is not promised to stay stable between versions. `scripts/eval.py` shows the pattern: log in with a username and password, keep the cookie, send the `csrf` value from the login reply in `X-CSRF-Token` on every POST, PUT, PATCH or DELETE. For stable automation, run the command-line tools (`priorscope backup`, `doctor`, ...) or import the Python package.

Exports: reports as Markdown, BibTeX and PDF; whole projects as a versioned zip (importable on another install); notebooks as `.ipynb`.

## Adding a model adapter

Implement the `Provider` protocol in `backend/priorscope/llm/base.py` (`complete`, `embed`, `list_models`, `capabilities`), register it in `ADAPTERS` and `build_provider` in `llm/adapters.py`, and add a preset in `llm/presets.py`. `python scripts/gen_provider_docs.py` refreshes the provider docs, and a test fails if you forget.

## Adding a paper source

Subclass `Source` in `sources/adapters.py`, set its entry in `TERMS` (rate limit, whether a key is needed, the date you read its terms), and add it to `SOURCES`.
