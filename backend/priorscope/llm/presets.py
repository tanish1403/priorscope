"""Provider presets: single source of truth for the Models page and docs.

Every preset maps onto one of three adapters: "openai" (any OpenAI-compatible chat API), "ollama" (native)
or "anthropic" (native). Base URLs are the providers' documented OpenAI-compatible endpoints; confirm them in the
provider's own docs, because they change. `checked` says how each URL was last confirmed.

`forwards=True` marks gateways and routers: they relay prompts to other companies' models, so even when the gateway
itself listens on this computer, Priorscope treats it as REMOTE (privacy warning, blocked in offline mode).
"""
from __future__ import annotations

CHECKED_DOCS = "docs read 2026-11-06"
CHECKED_MEMORY = "from memory, not re-checked"

PRESETS: list[dict] = [
    # ---------------------------------------------------------------- run on this computer
    {"id": "ollama", "group": "local", "label": "Ollama", "adapter": "ollama", "base_url": "http://127.0.0.1:11434",
     "needs_key": False, "embeddings": True, "model_hint": "qwen2.5:7b", "embed_hint": "nomic-embed-text",
     "notes": "Install from ollama.com, then `ollama pull qwen2.5:7b`. Supports schema-constrained output.",
     "key_url": "", "checked": CHECKED_MEMORY},
    {"id": "lmstudio", "group": "local", "label": "LM Studio", "adapter": "openai", "base_url": "http://127.0.0.1:1234/v1",
     "needs_key": False, "embeddings": True, "model_hint": "", "embed_hint": "",
     "notes": "Start the local server in LM Studio (Developer tab) and load a model first.", "key_url": "", "checked": CHECKED_MEMORY},
    {"id": "llamacpp", "group": "local", "label": "llama.cpp server (llama-server)", "adapter": "openai",
     "base_url": "http://127.0.0.1:8080/v1", "needs_key": False, "embeddings": False, "model_hint": "",
     "notes": "Run `llama-server -m model.gguf`. The model field can be any name. Start it with --embeddings for embeddings.",
     "key_url": "", "checked": CHECKED_MEMORY},
    {"id": "vllm", "group": "local", "label": "vLLM", "adapter": "openai", "base_url": "http://127.0.0.1:8000/v1",
     "needs_key": False, "embeddings": True, "model_hint": "",
     "notes": "Run `vllm serve <model>`. Use the same model name here. Needs a GPU.", "key_url": "", "checked": CHECKED_MEMORY},
    {"id": "hf-local", "group": "local", "label": "Hugging Face models on this computer (transformers serve, TGI, TEI)",
     "adapter": "openai", "base_url": "http://127.0.0.1:8000/v1", "needs_key": False, "embeddings": True, "model_hint": "",
     "notes": "Any Hugging Face model served through an OpenAI-compatible local server: `transformers serve`, "
              "Text Generation Inference (TGI), or Text Embeddings Inference (TEI). Change the port to match your server. "
              "Or use Ollama and `ollama pull hf.co/<user>/<repo>` for GGUF models.", "key_url": "", "checked": CHECKED_MEMORY},
    {"id": "jan", "group": "local", "label": "Jan", "adapter": "openai", "base_url": "http://127.0.0.1:1337/v1",
     "needs_key": False, "embeddings": False, "model_hint": "", "notes": "Enable the local API server in Jan's settings.",
     "key_url": "", "checked": CHECKED_MEMORY},
    {"id": "localai", "group": "local", "label": "LocalAI / GPT4All / other local OpenAI-compatible server", "adapter": "openai",
     "base_url": "http://127.0.0.1:8080/v1", "needs_key": False, "embeddings": True, "model_hint": "",
     "notes": "Any server that implements /v1/chat/completions. Edit the URL to match it.", "key_url": "", "checked": CHECKED_MEMORY},
    # ---------------------------------------------------------------- cloud APIs
    {"id": "openai", "group": "cloud", "label": "OpenAI", "adapter": "openai", "base_url": "https://api.openai.com/v1",
     "needs_key": True, "embeddings": True, "model_hint": "gpt-4o-mini", "embed_hint": "text-embedding-3-small",
     "notes": "Paid. Your text is sent to OpenAI.", "key_url": "https://platform.openai.com/api-keys", "checked": CHECKED_MEMORY},
    {"id": "anthropic", "group": "cloud", "label": "Claude (Anthropic)", "adapter": "anthropic",
     "base_url": "https://api.anthropic.com", "needs_key": True, "embeddings": False, "model_hint": "",
     "notes": "Paid. Claude has no embeddings API; pick another provider for embeddings. "
              "Use the Load list button to see the current model names.",
     "key_url": "https://console.anthropic.com/settings/keys", "checked": CHECKED_MEMORY},
    {"id": "gemini", "group": "cloud", "label": "Google Gemini (AI Studio)", "adapter": "openai",
     "base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "needs_key": True, "embeddings": True,
     "model_hint": "", "embed_hint": "gemini-embedding-001",
     "notes": "Free tier with rate limits (Priorscope retries politely). Free-tier prompts may be used by Google to improve products: "
              "do not use it for ideas you want private. Model names look like gemini-2.5-flash; use Load list.",
     "key_url": "https://aistudio.google.com/apikey", "checked": CHECKED_DOCS},
    {"id": "groq", "group": "cloud", "label": "Groq", "adapter": "openai", "base_url": "https://api.groq.com/openai/v1",
     "needs_key": True, "embeddings": False, "model_hint": "", "notes": "Fast, has a free tier with strict rate limits. "
     "Groq serves chat models only (no embeddings).", "key_url": "https://console.groq.com/keys", "checked": CHECKED_MEMORY},
    {"id": "mistral", "group": "cloud", "label": "Mistral", "adapter": "openai", "base_url": "https://api.mistral.ai/v1",
     "needs_key": True, "embeddings": True, "model_hint": "mistral-small-latest", "embed_hint": "mistral-embed",
     "notes": "", "key_url": "https://console.mistral.ai/api-keys", "checked": CHECKED_MEMORY},
    {"id": "deepseek", "group": "cloud", "label": "DeepSeek", "adapter": "openai", "base_url": "https://api.deepseek.com/v1",
     "needs_key": True, "embeddings": False, "model_hint": "deepseek-chat",
     "notes": "Reasoning models may print their thinking; Priorscope strips <think> blocks.",
     "key_url": "https://platform.deepseek.com/api_keys", "checked": CHECKED_MEMORY},
    {"id": "xai", "group": "cloud", "label": "xAI (Grok)", "adapter": "openai", "base_url": "https://api.x.ai/v1",
     "needs_key": True, "embeddings": False, "model_hint": "", "notes": "", "key_url": "https://console.x.ai", "checked": CHECKED_MEMORY},
    {"id": "together", "group": "cloud", "label": "Together AI", "adapter": "openai", "base_url": "https://api.together.xyz/v1",
     "needs_key": True, "embeddings": True, "model_hint": "", "notes": "", "key_url": "https://api.together.ai/settings/api-keys",
     "checked": CHECKED_MEMORY},
    {"id": "fireworks", "group": "cloud", "label": "Fireworks AI", "adapter": "openai",
     "base_url": "https://api.fireworks.ai/inference/v1", "needs_key": True, "embeddings": True, "model_hint": "",
     "notes": "", "key_url": "https://fireworks.ai/account/api-keys", "checked": CHECKED_MEMORY},
    {"id": "cerebras", "group": "cloud", "label": "Cerebras", "adapter": "openai", "base_url": "https://api.cerebras.ai/v1",
     "needs_key": True, "embeddings": False, "model_hint": "", "notes": "Free tier with rate limits.",
     "key_url": "https://cloud.cerebras.ai", "checked": CHECKED_MEMORY},
    {"id": "nvidia", "group": "cloud", "label": "NVIDIA NIM (build.nvidia.com)", "adapter": "openai",
     "base_url": "https://integrate.api.nvidia.com/v1", "needs_key": True, "embeddings": False, "model_hint": "",
     "notes": "Free credits for development.", "key_url": "https://build.nvidia.com", "checked": CHECKED_MEMORY},
    {"id": "github", "group": "cloud", "label": "GitHub Models", "adapter": "openai", "base_url": "https://models.github.ai/inference",
     "needs_key": True, "embeddings": False, "model_hint": "", "notes": "Use a GitHub personal access token with the models scope.",
     "key_url": "https://github.com/settings/tokens", "checked": CHECKED_MEMORY},
    {"id": "hf-inference", "group": "cloud", "label": "Hugging Face Inference Providers", "adapter": "openai",
     "base_url": "https://router.huggingface.co/v1", "needs_key": True, "embeddings": False, "model_hint": "meta-llama/Llama-3.1-8B-Instruct",
     "notes": "Use a Hugging Face token with inference permission. It routes to several back-end providers, so it is treated as a gateway.",
     "key_url": "https://huggingface.co/settings/tokens", "forwards": True, "checked": CHECKED_DOCS},
    # ---------------------------------------------------------------- gateways and routers (forward prompts onward)
    {"id": "openrouter", "group": "gateway", "label": "OpenRouter", "adapter": "openai", "base_url": "https://openrouter.ai/api/v1",
     "needs_key": True, "embeddings": True, "model_hint": "", "forwards": True,
     "notes": "One key for many providers; some models are free. Prompts go to whichever company serves the model. "
              "Model names look like vendor/model, with :free for free ones.", "key_url": "https://openrouter.ai/keys",
     "checked": CHECKED_MEMORY},
    {"id": "omniroute", "group": "gateway", "label": "OmniRoute (local gateway)", "adapter": "openai",
     "base_url": "http://127.0.0.1:20128/v1", "needs_key": False, "embeddings": False, "model_hint": "auto", "forwards": True,
     "notes": "Default local address reported by third-party guides; confirm in your OmniRoute dashboard. "
              "Create an endpoint key there and paste it here if you enabled key enforcement (recommended: some versions "
              "listen on all interfaces and enforce no key by default). The model field takes a provider/model id, a combo name, "
              "or a virtual route such as `auto`. OmniRoute relays prompts onward, so Priorscope treats it as remote.",
     "key_url": "", "checked": "third-party guide read 2026-11-06"},
    {"id": "freellmapi", "group": "gateway", "label": "FreeLLMAPI (hosted or self-hosted)", "adapter": "openai",
     "base_url": "", "needs_key": True, "embeddings": False, "model_hint": "", "forwards": True,
     "notes": "Several unrelated projects use this name, so no address is preset. Paste the OpenAI-compatible base URL from the "
              "one you use (it usually ends in /v1) and its key. Free services relay your prompts to third parties and may log "
              "them: do not use them for ideas you want private.", "key_url": "", "checked": "not preset on purpose"},
    {"id": "litellm", "group": "gateway", "label": "LiteLLM proxy / other self-hosted gateway", "adapter": "openai",
     "base_url": "http://127.0.0.1:4000", "needs_key": False, "embeddings": True, "model_hint": "", "forwards": True,
     "notes": "Any OpenAI-compatible proxy you run yourself. Edit the URL. It may relay prompts to cloud models, so it is treated as remote.",
     "key_url": "", "checked": CHECKED_MEMORY},
    {"id": "custom", "group": "gateway", "label": "Any other OpenAI-compatible URL", "adapter": "openai", "base_url": "",
     "needs_key": False, "embeddings": True, "model_hint": "", "forwards": False,
     "notes": "Paste a base URL that serves /chat/completions (often ending in /v1). Remote addresses are treated as remote.",
     "key_url": "", "checked": ""},
]

BY_ID = {p["id"]: p for p in PRESETS}


def forwards(preset_id: str) -> bool:
    return bool(BY_ID.get(preset_id, {}).get("forwards"))
