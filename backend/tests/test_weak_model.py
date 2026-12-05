"""The pipeline must keep working with small local models that write sloppy JSON or skip things."""
import json

import pytest

from priorscope.llm.base import LLMResult, ProviderError, coerce, complete_json, extract_json, skeleton
from priorscope.pipeline import novelty, prompts, verifier

ABS = ("We propose a transformer that predicts depth from a single image by using sparse "
       "radar returns as guidance, achieving state of the art on nuScenes.")


class Scripted:
    """A model that replies with the given texts in turn."""
    name, is_local = "scripted", True

    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    def complete(self, system, user, *, json_schema=None, temperature=0.0, max_tokens=2048):
        self.prompts.append(user)
        r = self.replies.pop(0) if self.replies else "{}"
        return LLMResult(r if isinstance(r, str) else r(user), "s")


@pytest.mark.parametrize("text", [
    '```json\n{"queries": ["a b c",]}\n```',                       # trailing comma in a fence
    "Sure! Here you go: {'queries': ['a b c']} Hope this helps",    # Python literal in prose
    '<think>let me think {"no": 1}</think>{"queries": ["a b c"]}',
    'reasoning without a start tag </think> {"queries": ["a b c"]}',
    '{"queries": ["a b c", "d e f", "g h',                          # cut off by the token limit
])
def test_lenient_json(text):
    assert extract_json(text)["queries"][0] == "a b c"


def test_coerce_repairs_judge_replies():
    data = {"Judgements": [{"claim_id": "C1", "label": "Anticipates.", "quote": "x" * 900},
                           {"claim_id": "C2", "label": "PARTIAL"},                        # no quote
                           {"claim_id": "C3", "label": "maybe"}]}                         # cannot be repaired
    out = coerce(data, prompts.JUDGE_SCHEMA)
    assert [j["label"] for j in out["judgements"]] == ["anticipates", "partial"]
    assert len(out["judgements"][0]["quote"]) == 700 and out["judgements"][1]["quote"] == ""


def test_coerce_wraps_bare_list_and_unwraps_result():
    assert coerce(["a b c"], prompts.QUERIES_SCHEMA) == {"queries": ["a b c"]}
    assert coerce({"result": {"queries": ["q r s"]}}, prompts.QUERIES_SCHEMA) == {"queries": ["q r s"]}


def test_retry_prompt_shows_a_skeleton():
    m = Scripted("not json at all", '{"queries": ["radar depth"]}')
    data, _ = complete_json(m, "s", "u", prompts.QUERIES_SCHEMA)
    assert data == {"queries": ["radar depth"]}
    assert '{"queries": ["...", ...]}' in m.prompts[1]
    assert skeleton(prompts.JUDGE_SCHEMA).startswith('{"judgements": [{"claim_id": "..."')


def test_claims_fall_back_to_code_when_model_cannot():
    m = Scripted("x", "y", "z")
    cs = novelty.extract_claims(m, "Cameras fail to estimate depth in heavy rain at night. "
                                   "We propose using sparse radar returns to guide a monocular depth network. "
                                   "We evaluate on the nuScenes benchmark.")
    assert 1 <= len(cs) <= 4 and cs[0]["id"] == "C1"
    assert {c["kind"] for c in cs} & {"problem", "method", "setting"}


def test_queries_fall_back_when_model_cannot():
    qs = novelty.make_queries(Scripted("x", "y", "z"), [{"kind": "method", "text": "radar guided depth estimation in rain"}], "")
    assert qs and "radar" in qs[0]


class P:
    title, year, abstract, full_text = "Radar depth", 2024, ABS, ""


CLAIMS = [{"id": f"C{i}", "kind": "method", "text": f"claim {i}"} for i in range(1, 7)]


def test_many_claims_are_judged_in_batches_and_skipped_claims_are_asked_again():
    def reply(user):
        ids = [c["id"] for c in CLAIMS if f"{c['id']} (" in user]
        if len(ids) == 3 and ids[0] == "C1":            # forgets C3 in the first batch, says "2" instead of "C2"
            return json.dumps({"judgements": [{"claim_id": "C1", "label": "related", "quote": "q"},
                                              {"claim_id": "2", "label": "unrelated", "quote": ""}]})
        return json.dumps({"judgements": [{"claim_id": i, "label": "unrelated", "quote": ""} for i in ids]})
    m = Scripted(*[reply] * 10)
    js = novelty.judge_paper(m, CLAIMS, P, "Abstract: " + ABS)
    assert [j["claim_id"] for j in js] == [c["id"] for c in CLAIMS]
    assert len(m.prompts) == 3                       # two batches + one re-ask for C3
    assert "C3 (" in m.prompts[2] and "C1 (" not in m.prompts[2]


def test_judge_raises_only_when_nothing_usable():
    with pytest.raises(ProviderError):
        novelty.judge_paper(Scripted(*["nope"] * 9), CLAIMS[:2], P, "x")


def test_quote_with_ellipsis_verified_piecewise():
    ok = "predicts depth from a single image ... sparse radar returns as guidance"
    assert verifier.check_quote(ok, ABS).verified
    assert not verifier.check_quote("sparse radar returns as guidance ... predicts depth from a single image", ABS).verified
    assert not verifier.check_quote("predicts depth from a single image ... invented words here too", ABS).verified
