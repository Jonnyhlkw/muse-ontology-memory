# muse-ontology-memory

Give your AI agent a memory that can reason, not just store.

Most agent memory is a pile of Markdown: it stores text, but it cannot
infer, it cannot tell current truth from expired belief, and the same
fact written two ways becomes two unrelated notes.

This is a clean-room implementation of the "Ontology SQLite" idea
(inspired by @hAru_mAki_ch's Ontology SQLite experiment on X: https://x.com/hAru_mAki_ch/status/2138279358381133925): typed entities, typed relations
with declared domain/range/inverse/transitivity, and bitemporal facts,
all in a single SQLite file. No API key, no extra downloads, pure SQL.

## What you get

- **Ontology as tables** — types (Person, Project, Tool, Rule, Failure…)
  and relations (worksOn, dependsOn, blockedBy…) with inverse and
  transitive rules declared once.
- **Inference for free** — every explicit fact yields its inverse;
  transitive relations close over chains via recursive CTE.
- **Bitemporal facts** — new truth never deletes old belief; it closes
  it with `valid_to`. Query "what did we believe on date T" and
  "what is true now" separately.
- **FTS5 search** over facts, in the same file.

## Quick start

```python
from ontology_memory import OntologyMemory
m = OntologyMemory("brain.db")
m.entity("alice", "Person"); m.entity("demo", "Project"); m.entity("sqlite", "Tool")
m.fact("alice", "worksOn", "demo", "2026-01-01")
m.fact("demo", "dependsOn", "sqlite", "2026-01-01")
print(m.query(subj="alice"))        # explicit facts
print(m.infer_inverse())            # demo workedOnBy alice, sqlite dependedOnBy demo
print(m.query(at="2026-06-01"))     # belief at a point in time
m.close_fact("alice", "worksOn", "demo", "2026-12-31")  # close, never delete
```

Run the demo: `python3 ontology_memory.py`

## License

MIT


## Consistency check

Inference amplifies whatever you feed it: one wrong seed fact can fan out
into many wrong inferred ones. `check_consistency()` audits the explicit
facts first and returns a list of issues (empty = clean): unknown entities
or relations, domain/range type violations, invalid validity intervals,
duplicate active facts, and cycles in transitive relations. Run it before
trusting inferred results; fix the seed, not the inference.


## Hot index + ontology (combined)

Keep only `hot_index()` output in the hot zone (one line per entity:
id, type, active fact count) and query bodies, relations and history
from the database on demand. In a small paired test (36 seed facts,
5 injected duplicates) index-only scored inference 0/3 and temporal
recall 0/1 with a 920-char hot zone; ontology-only scored 3/3 and 1/1
with 1,226 chars; the combined design scored 3/3 and 1/1 with a
371-char hot zone. Small sample, directional only.

## Tests

`python3 -m unittest test_ontology_memory -v`

## Credits

The Ontology SQLite idea and the original experiment (17 types, 20 relations,
51 explicit relations inferring 1,944) are by [@hAru_mAki_ch](https://x.com/hAru_mAki_ch):
https://x.com/hAru_mAki_ch/status/2138279358381133925
This repository is a clean-room implementation built from that idea.
