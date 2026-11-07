"""Provider interface: complete / embed / list_models / capabilities."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Protocol

import jsonschema


class ProviderError(Exception):
    pass


@dataclass
class LLMResult:
    text: str
    model_returned: str = ""
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    seconds: float = 0.0


@dataclass
class Capabilities:
    json_schema: bool = False
    json_mode: bool = False
    embeddings: bool = False
    list_models: bool = True
    notes: list[str] = field(default_factory=list)


class Provider(Protocol):
    name: str
    is_local: bool

    def complete(self, system: str, user: str, *, json_schema: dict | None = None,
                 temperature: float = 0.0, max_tokens: int = 2048) -> LLMResult: ...
    def embed(self, texts: list[str]) -> list[list[float]]: ...
    def list_models(self) -> list[str]: ...
    def capabilities(self) -> Capabilities: ...


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)
_THINK = re.compile(r"<think(?:ing)?>.*?</think(?:ing)?>", re.S | re.I)


def extract_json(text: str) -> Any:
    """Parse JSON from model text, tolerating code fences and surrounding prose."""
    text = _THINK.sub("", text).strip()      # reasoning models may print their thinking first
    m = _FENCE.search(text)
    if m:
        text = m.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    for open_c, close_c in (("{", "}"), ("[", "]")):
        s, e = text.find(open_c), text.rfind(close_c)
        if s != -1 and e > s:
            try:
                return json.loads(text[s:e + 1])
            except json.JSONDecodeError:
                continue
    raise ProviderError("Model did not return valid JSON.")


def complete_json(provider: Provider, system: str, user: str, schema: dict, *,
                  retries: int = 2, max_tokens: int = 2048) -> tuple[Any, LLMResult]:
    """Strictly validated structured output. Retries with the validation error appended."""
    last_err = ""
    prompt = user
    for _ in range(retries + 1):
        res = provider.complete(system, prompt, json_schema=schema, max_tokens=max_tokens)
        try:
            data = extract_json(res.text)
            jsonschema.validate(data, schema)
            return data, res
        except (ProviderError, jsonschema.ValidationError) as e:
            last_err = str(e).split("\n")[0][:300]
            prompt = (user + "\n\nYour previous reply was invalid: " + last_err +
                      "\nReply with ONLY valid JSON matching the schema.")
    raise ProviderError(f"No valid structured output after {retries + 1} attempts: {last_err}")


SCHEMA_HINT = ("Reply with ONLY a single JSON object that conforms to this JSON Schema, "
               "with no commentary:\n")


def with_schema_hint(system: str, schema: dict | None) -> str:
    if not schema:
        return system
    return system + "\n\n" + SCHEMA_HINT + json.dumps(schema)
