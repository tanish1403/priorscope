# Models and memory

Priorscope talks to a model through small adapters: **OpenAI-compatible** (OpenAI, Gemini, Groq, OpenRouter, Hugging Face, gateways such as OmniRoute and FreeLLMAPI, LM Studio, vLLM, llama.cpp and more), **Ollama** (native) and **Anthropic** (native). The Models page has presets for each; see [PROVIDERS.md](PROVIDERS.md) for the full list, addresses, and what is and is not verified. API keys are encrypted at rest and only the last four characters are ever shown. No service was tested live.

## What fits your machine

The Models page and `priorscope doctor` print guidance from your detected RAM and GPU. As a rule of thumb for judging many papers:

| Free memory | Suggestion |
|---|---|
| under 6 GB | Search-only mode, or a remote endpoint |
| 6 to 12 GB | A small 3B to 4B model; expect more quotes to fail verification |
| 12 to 24 GB | A 7B to 8B model (for example `qwen2.5:7b`) |
| 24 GB and up, or a 16 GB GPU | A 14B or larger model |

Smaller models make more mistakes. The verifier drops any quote it cannot find in the paper, and confidence falls when many are dropped, but a weak model can still miss real overlap. Prefer a larger model and read the evidence.

## The model check

Runs: valid JSON ×3, claim extraction, label accuracy on fixtures, quote fidelity, resistance to two prompt-injection cases, and tokens per second. Grades come from fixed thresholds (pass 0.8, warn 0.5). Passing does not guarantee good results on your topic.

## Privacy

A remote model receives your idea text and paper excerpts. The app warns when you select one. Offline mode blocks every non-local provider.
