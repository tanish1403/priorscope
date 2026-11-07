# Model providers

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

### Run on this computer

| Service | Base URL | Key | Embeddings | Notes | Address checked |
|---|---|---|---|---|---|
| Ollama | `http://127.0.0.1:11434` | not needed | yes | Install from ollama.com, then `ollama pull qwen2.5:7b`. Supports schema-constrained output. | from memory, not re-checked |
| LM Studio | `http://127.0.0.1:1234/v1` | not needed | yes | Start the local server in LM Studio (Developer tab) and load a model first. | from memory, not re-checked |
| llama.cpp server (llama-server) | `http://127.0.0.1:8080/v1` | not needed | no | Run `llama-server -m model.gguf`. The model field can be any name. Start it with --embeddings for embeddings. | from memory, not re-checked |
| vLLM | `http://127.0.0.1:8000/v1` | not needed | yes | Run `vllm serve <model>`. Use the same model name here. Needs a GPU. | from memory, not re-checked |
| Hugging Face models on this computer (transformers serve, TGI, TEI) | `http://127.0.0.1:8000/v1` | not needed | yes | Any Hugging Face model served through an OpenAI-compatible local server: `transformers serve`, Text Generation Inference (TGI), or Text Embeddings Inference (TEI). Change the port to match your server. Or use Ollama and `ollama pull hf.co/<user>/<repo>` for GGUF models. | from memory, not re-checked |
| Jan | `http://127.0.0.1:1337/v1` | not needed | no | Enable the local API server in Jan's settings. | from memory, not re-checked |
| LocalAI / GPT4All / other local OpenAI-compatible server | `http://127.0.0.1:8080/v1` | not needed | yes | Any server that implements /v1/chat/completions. Edit the URL to match it. | from memory, not re-checked |

### Cloud APIs

| Service | Base URL | Key | Embeddings | Notes | Address checked |
|---|---|---|---|---|---|
| OpenAI | `https://api.openai.com/v1` | needed ([get one](https://platform.openai.com/api-keys)) | yes | Paid. Your text is sent to OpenAI. | from memory, not re-checked |
| Claude (Anthropic) | `https://api.anthropic.com` | needed ([get one](https://console.anthropic.com/settings/keys)) | no | Paid. Claude has no embeddings API; pick another provider for embeddings. Use the Load list button to see the current model names. | from memory, not re-checked |
| Google Gemini (AI Studio) | `https://generativelanguage.googleapis.com/v1beta/openai` | needed ([get one](https://aistudio.google.com/apikey)) | yes | Free tier with rate limits (Priorscope retries politely). Free-tier prompts may be used by Google to improve products: do not use it for ideas you want private. Model names look like gemini-2.5-flash; use Load list. | docs read 2026-11-06 |
| Groq | `https://api.groq.com/openai/v1` | needed ([get one](https://console.groq.com/keys)) | no | Fast, has a free tier with strict rate limits. Groq serves chat models only (no embeddings). | from memory, not re-checked |
| Mistral | `https://api.mistral.ai/v1` | needed ([get one](https://console.mistral.ai/api-keys)) | yes |  | from memory, not re-checked |
| DeepSeek | `https://api.deepseek.com/v1` | needed ([get one](https://platform.deepseek.com/api_keys)) | no | Reasoning models may print their thinking; Priorscope strips <think> blocks. | from memory, not re-checked |
| xAI (Grok) | `https://api.x.ai/v1` | needed ([get one](https://console.x.ai)) | no |  | from memory, not re-checked |
| Together AI | `https://api.together.xyz/v1` | needed ([get one](https://api.together.ai/settings/api-keys)) | yes |  | from memory, not re-checked |
| Fireworks AI | `https://api.fireworks.ai/inference/v1` | needed ([get one](https://fireworks.ai/account/api-keys)) | yes |  | from memory, not re-checked |
| Cerebras | `https://api.cerebras.ai/v1` | needed ([get one](https://cloud.cerebras.ai)) | no | Free tier with rate limits. | from memory, not re-checked |
| NVIDIA NIM (build.nvidia.com) | `https://integrate.api.nvidia.com/v1` | needed ([get one](https://build.nvidia.com)) | no | Free credits for development. | from memory, not re-checked |
| GitHub Models | `https://models.github.ai/inference` | needed ([get one](https://github.com/settings/tokens)) | no | Use a GitHub personal access token with the models scope. | from memory, not re-checked |
| Hugging Face Inference Providers | `https://router.huggingface.co/v1` | needed ([get one](https://huggingface.co/settings/tokens)) | no | Use a Hugging Face token with inference permission. It routes to several back-end providers, so it is treated as a gateway. | docs read 2026-11-06 |

### Gateways, routers and other addresses

| Service | Base URL | Key | Embeddings | Notes | Address checked |
|---|---|---|---|---|---|
| OpenRouter | `https://openrouter.ai/api/v1` | needed ([get one](https://openrouter.ai/keys)) | yes | One key for many providers; some models are free. Prompts go to whichever company serves the model. Model names look like vendor/model, with :free for free ones. | from memory, not re-checked |
| OmniRoute (local gateway) | `http://127.0.0.1:20128/v1` | not needed | no | Default local address reported by third-party guides; confirm in your OmniRoute dashboard. Create an endpoint key there and paste it here if you enabled key enforcement (recommended: some versions listen on all interfaces and enforce no key by default). The model field takes a provider/model id, a combo name, or a virtual route such as `auto`. OmniRoute relays prompts onward, so Priorscope treats it as remote. | third-party guide read 2026-11-06 |
| FreeLLMAPI (hosted or self-hosted) | `(you paste it)` | needed | no | Several unrelated projects use this name, so no address is preset. Paste the OpenAI-compatible base URL from the one you use (it usually ends in /v1) and its key. Free services relay your prompts to third parties and may log them: do not use them for ideas you want private. | not preset on purpose |
| LiteLLM proxy / other self-hosted gateway | `http://127.0.0.1:4000` | not needed | yes | Any OpenAI-compatible proxy you run yourself. Edit the URL. It may relay prompts to cloud models, so it is treated as remote. | from memory, not re-checked |
| Any other OpenAI-compatible URL | `(you paste it)` | not needed | yes | Paste a base URL that serves /chat/completions (often ending in /v1). Remote addresses are treated as remote. | - |

## Adding a service that is not listed

1. Models, then Add a model provider, then **Any other OpenAI-compatible URL**.
2. Paste the base URL from the service's documentation (usually ends in `/v1`) and its key.
3. Add the profile, press **Load list from provider**, pick a model, and save. Then run **Check this model**.

Azure OpenAI, AWS Bedrock and Vertex AI are not preset. Use their OpenAI-compatible endpoint if they offer one that accepts a bearer key, or put a gateway such as LiteLLM in front.

## Embeddings

Ranking works without embeddings (keyword overlap). To add them, set an embedding model on a provider that has one (Ollama `nomic-embed-text`, OpenAI, Gemini, Mistral, ...) and choose it under Models, Embeddings. Claude and Groq have no embeddings API.
