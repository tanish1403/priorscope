# Evaluation

`eval/benchmark.json` holds 10 well-known papers described as their idea might have looked before publication, plus 3 deliberately odd control ideas. `scripts/eval.py` runs them through a running Priorscope with your model and writes `docs/EVALUATION.md`:

    python scripts/eval.py --url http://127.0.0.1:8765 --user NAME --password PASS

Metrics (all computed by code): how often the known paper appears among the judged papers, how often it is flagged with a verified quote, and how often a control is flagged.

**Status: not yet run against a real model.** The harness and its scoring are unit-tested only. Limits: famous papers are easy for models that memorised them; paper IDs were written from memory (title matching is the fallback); 13 cases cannot estimate rates precisely; a flagged control may be a real prior paper.
