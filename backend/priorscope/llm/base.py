"""Provider interface: complete / embed / list_models / capabilities."""
from __future__ import annotations

import ast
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


def _loads_lenient(s: str) -> Any:
    """json.loads, then the mistakes small models make most: trailing commas, Python literals
    (True/None/single quotes), smart quotes, comments, and replies cut off before the last brackets."""
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        pass
    t = s.replace("“", '"').replace("”", '"')
    t = re.sub(r"(?m)^\s*//.*$", "", t)
    t = re.sub(r",\s*([}\]])", r"\1", t)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    try:
        v = ast.literal_eval(re.sub(r"\btrue\b", "True", re.sub(r"\bfalse\b", "False", re.sub(r"\bnull\b", "None", t))))
        if isinstance(v, (dict, list)):
            return json.loads(json.dumps(v))
    except (ValueError, SyntaxError, MemoryError, RecursionError, TypeError):
        pass
    closed = _close_truncated(t)
    if closed != t:
        return json.loads(closed)          # raises JSONDecodeError if still broken
    raise json.JSONDecodeError("unparseable", s, 0)


def _close_truncated(t: str) -> str:
    """Close an object that was cut off by the token limit, dropping the half-written last item."""
    stack, in_str, esc, last_safe = [], False, False, -1
    for i, ch in enumerate(t):
        if in_str:
            esc = (ch == "\\") and not esc
            if ch == '"' and not esc:
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "{[":
            stack.append("}" if ch == "{" else "]")
        elif ch in "}]":
            if stack:
                stack.pop()
            last_safe = i
        elif ch == ",":
            last_safe = i - 1
    if not stack:
        return t
    body = t[:last_safe + 1].rstrip().rstrip(",")
    # recount what is still open in the kept part
    stack2, in_str, esc = [], False, False
    for ch in body:
        if in_str:
            esc = (ch == "\\") and not esc
            if ch == '"' and not esc:
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "{[":
            stack2.append("}" if ch == "{" else "]")
        elif ch in "}]" and stack2:
            stack2.pop()
    return body + "".join(reversed(stack2))


def extract_json(text: str) -> Any:
    """Parse JSON from model text, tolerating code fences, surrounding prose and common slips."""
    text = _THINK.sub("", text).strip()      # reasoning models may print their thinking first
    text = re.sub(r"^.*?</think(?:ing)?>", "", text, flags=re.S | re.I).strip()   # unclosed-open think block
    m = _FENCE.search(text)
    if m:
        text = m.group(1).strip()
    try:
        return _loads_lenient(text)
    except json.JSONDecodeError:
        pass
    for open_c, close_c in (("{", "}"), ("[", "]")):
        s, e = text.find(open_c), text.rfind(close_c)
        if s != -1:
            try:
                return _loads_lenient(text[s:e + 1] if e > s else text[s:])
            except json.JSONDecodeError:
                continue
    raise ProviderError("Model did not return valid JSON.")


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def _enum_match(value: Any, options: list) -> Any:
    """Map a near-miss onto an allowed value: 'Anticipates.', 'PARTIAL overlap', 'partially' -> 'partial'.
    Only unambiguous matches; anything else is left for the validator to reject."""
    if value in options or not isinstance(value, str):
        return value
    v = _norm(value)
    strs = [o for o in options if isinstance(o, str)]
    exact = [o for o in strs if _norm(o) == v]
    if len(exact) == 1:
        return exact[0]
    pref = [o for o in strs if v and (v.startswith(_norm(o)) or _norm(o).startswith(v[:max(4, len(v) - 3)]))]
    if len(pref) == 1:
        return pref[0]
    return value


def coerce(data: Any, schema: dict) -> Any:
    """Schema-guided repair of a parsed reply, before strict validation. It never invents content:
    it renames near-miss enum values, wraps a bare list in its object, truncates over-long strings and
    lists, turns numbers-as-strings into numbers, fills missing optional-looking strings with "", drops
    unknown keys where the schema forbids them, and drops array items that are still invalid when the
    array may be shorter. Whatever cannot be repaired is left for jsonschema to reject (and retry)."""
    t = schema.get("type")
    if "enum" in schema:
        return _enum_match(data, schema["enum"])
    if t == "object":
        props = schema.get("properties", {})
        if isinstance(data, list):
            arrays = [k for k, p in props.items() if p.get("type") == "array"]
            if len(arrays) == 1 and set(schema.get("required", [])) <= {arrays[0]}:
                data = {arrays[0]: data}
        if not isinstance(data, dict):
            return data
        if len(data) == 1 and not (set(data) & set(props)):          # {"result": {...}} wrappers
            inner = next(iter(data.values()))
            if isinstance(inner, (dict, list)):
                return coerce(inner, schema)
        lower = {k.lower().replace(" ", "_"): k for k in data}
        out = {}
        for k, p in props.items():
            src = k if k in data else lower.get(k.lower())
            if src is not None:
                out[k] = coerce(data[src], p)
            elif k in schema.get("required", []) and p.get("type") == "string" and not p.get("minLength"):
                out[k] = ""
        if schema.get("additionalProperties", True) is not False:
            out.update({k: v for k, v in data.items() if k not in out and k not in props})
        return out
    if t == "array":
        if isinstance(data, (str, dict)) and schema.get("items", {}).get("type") in ("string", "object"):
            data = [data] if not isinstance(data, str) or schema["items"].get("type") == "string" else data
        if not isinstance(data, list):
            return data
        item = schema.get("items", {})
        items = [coerce(x, item) for x in data]
        if item and len(items) > schema.get("minItems", 0):
            ok = [x for x in items if _valid(x, item)]
            if len(ok) >= schema.get("minItems", 0):
                items = ok
        if "maxItems" in schema:
            items = items[:schema["maxItems"]]
        return items
    if t == "string":
        if isinstance(data, (int, float)) and not isinstance(data, bool):
            data = str(data)
        if isinstance(data, list) and all(isinstance(x, str) for x in data):
            data = " ".join(data)
        if isinstance(data, str):
            data = data.strip()
            if "maxLength" in schema and len(data) > schema["maxLength"]:
                data = data[:schema["maxLength"]].rstrip()
        return data
    if t in ("number", "integer") and isinstance(data, str):
        try:
            n = float(data.strip().rstrip("%"))
            return int(n) if t == "integer" and n.is_integer() else n
        except ValueError:
            return data
    return data


def _valid(x: Any, schema: dict) -> bool:
    try:
        jsonschema.validate(x, schema)
        return True
    except jsonschema.ValidationError:
        return False


def complete_json(provider: Provider, system: str, user: str, schema: dict, *,
                  retries: int = 2, max_tokens: int = 2048) -> tuple[Any, LLMResult]:
    """Strictly validated structured output. Each reply is parsed leniently and repaired against the
    schema (see `coerce`) before it is validated, so small local models fail far less often; what is
    still invalid is retried with the validation error and a short reminder of the expected shape."""
    last_err = ""
    prompt = user
    for attempt in range(retries + 1):
        res = provider.complete(system, prompt, json_schema=schema, max_tokens=max_tokens)
        try:
            data = coerce(extract_json(res.text), schema)
            jsonschema.validate(data, schema)
            return data, res
        except (ProviderError, jsonschema.ValidationError) as e:
            last_err = str(e).split("\n")[0][:300]
            prompt = (user + "\n\nYour previous reply was invalid: " + last_err +
                      "\nReply with ONLY one JSON object, no other text. It must look like: " + skeleton(schema))
    raise ProviderError(f"No valid structured output after {retries + 1} attempts: {last_err}")


def skeleton(schema: dict, depth: int = 0) -> str:
    """A tiny example of the expected JSON shape, easier for small models to copy than a schema."""
    if depth > 4:
        return "..."
    if "enum" in schema:
        return json.dumps(schema["enum"][0]) if len(schema["enum"]) == 1 else "one of " + "|".join(map(str, schema["enum"]))
    t = schema.get("type")
    if t == "object":
        return "{" + ", ".join(f'"{k}": {skeleton(p, depth + 1)}' for k, p in schema.get("properties", {}).items()) + "}"
    if t == "array":
        return "[" + skeleton(schema.get("items", {}), depth + 1) + ", ...]"
    if t in ("number", "integer"):
        return "0"
    if t == "boolean":
        return "true"
    return '"..."'


SCHEMA_HINT = ("Reply with ONLY a single JSON object that conforms to this JSON Schema, "
               "with no commentary:\n")


def with_schema_hint(system: str, schema: dict | None) -> str:
    if not schema:
        return system
    return system + "\n\n" + SCHEMA_HINT + json.dumps(schema)
