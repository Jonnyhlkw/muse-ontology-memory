# muse-ontology-memory

English | [简体中文](README.zh-CN.md)

Ontology SQLite memory for AI agents: typed relations, inference, bitemporal facts, contradiction scanning, fuzzy recall, associative recall, heat and forgetting — in one file, zero dependencies.

Your agent's MEMORY.md is prose. Prose cannot answer "what did we believe on Oct 1?", "which facts contradict each other?", or "what is connected to this account through two hops?" This ledger can, with plain SQL.

## What it does

- **Typed entities and relations** — 12 entity types, 18 relations, each relation declares domain, range, inverse, transitivity. Open registry: `add_type` / `add_relation` at runtime, persisted.
- **Inference** — inverse relations and transitive closure derived, never stored. Seed facts stay clean; derived facts are computed on read.
- **Bitemporal facts** — `valid_from` / `valid_to` / `recorded_at`. New facts close old ones instead of deleting them. Query "truth now" or "belief at time T".
- **Consistency check** — type violations, domain/range breaks, time-interval errors, transitive cycles. Deterministic rules, no LLM judge.
- **Contradiction scan** — functional relations (OWL FunctionalProperty: one distinct active value only — expiry, quota, balance, status) with multiple distinct active values get flagged; a repeated identical value is a duplicate, not a contradiction, and multi-valued relations never flag. Toggle any relation with `set_functional(name, False)`; databases seeded by older versions are repaired once on open (SQLite `user_version` migration) without overriding your later choices.
- **Full-text search** — FTS5 with application-level CJK bigram expansion (Lucene CJKAnalyzer semantics): Chinese/Japanese/Korean terms match as exact substrings at any length, including the 2-character words unicode61 can never match and trigram (>=3 chars) structurally misses; Latin terms match by prefix. Older databases rebuild their FTS index once on open (`user_version` migration).
- **Fuzzy recall** — character n-gram TF-IDF cosine, no embeddings, no API key. Typos and half-words still hit. Ranking blends relevance × confidence × recency decay. An in-memory gram inverted index (Lucene/FTS5-trigram style candidate pruning) keeps latency flat as the ledger grows: identical top-5 results, ~10× faster at 10,000 facts (688ms → 72ms median).
- **Associative recall** — personalized PageRank over the entity graph (HippoRAG-style). Seed one entity, get its neighbourhood ranked by closeness.
- **Heat and forgetting** — every recall warms an entity; strength decays on a forgetting curve; fading facts queue for lesson distillation before archiving.
- **Link evolution** — suggest `relatedTo` links to nearest neighbours when an entity arrives.
- **Hot-zone index** — one line per entity for the always-loaded zone; bodies stay in the DB. Measured: 44-line index, 1.3k chars, vs 34k chars of full Markdown; query answers returned 2.3% of the characters of text search at equal accuracy.
- **Aliases and confidence** — variant names normalize on write and resolve on read; facts carry confidence, queries filter by it.
- **CLI** — `python3 ontology_memory.py brain.db query|similar|associate|hot|check|export`
- **JSON export/import** — schema-in-dump (pg_dump-style): types, relations (functional/transitive/symmetric/inverse), entities, facts with `recorded_at`, aliases and heat all round-trip losslessly, including `set_functional` toggles; older schema-less exports still import. Your memory is yours, no lock-in.
- **MCP server** — `mcp_server.py`, zero-dependency stdio, 7 tools including writes. Any MCP client can query and update the ledger. Bad calls never kill the server: protocol errors (unknown method/tool, unparseable line) return JSON-RPC error frames, tool errors (missing/invalid arguments) return `isError` results naming the problem — official MCP SDK error-channel semantics, hand-written.

Stress tested at 10,000 facts: exact query 1ms, fuzzy recall ~0.5s, associative recall ~0.1s, hot index 17ms.

## Usage

```python
from ontology_memory import OntologyMemory
m = OntologyMemory("brain.db")
m.entity("keenable", "Platform")
m.entity("keenable-acct", "Account")
m.fact("keenable-acct", "claimedFrom", "keenable", "2026-12-29")
m.similar("keenable到期")          # fuzzy recall
m.associate("keenable")            # PageRank neighbourhood
m.contradictions()                 # functional-relation conflicts
m.check_consistency()              # deterministic audit
print("\n".join(m.hot_index()))    # hot-zone lines
```

## Design choices

- **No auto-extraction.** LLM extraction is expensive and pollutes seeds; a wrong seed infers a wrong neighbourhood. Facts enter manually or as low-confidence candidates that must pass consistency + contradiction gates and human confirmation.
- **Inference is computed, not stored.** Fix the seed, every derived fact fixes itself.
- **Markdown stays the body, this is the reconciliation layer.** Scan periodically, adjudicate contradictions by hand, write back.

## Credits

Inspired by @hAru_mAki_ch's Ontology SQLite experiment (17 types, 20 relations, 51 explicit facts inferring 1,944) — https://x.com/hAru_mAki_ch/status/2138279358381133925 — and mechanisms borrowed from Graphiti (bitemporal), mem0 (entity dedup), Cognee (graph+vector hybrid), Letta (tiered hot zone), HippoRAG (associative PageRank), MemoryOS (heat), A-MEM (link evolution), LightRAG (dual-level), Mnemos (forgetting curve, lesson distillation), Lucene/FTS5 trigram inverted-index candidate pruning, OWL FunctionalProperty semantics (YantrikDB/Cognee-style single-valued-only contradiction flagging), Lucene CJKAnalyzer-style CJK bigram search, pg_dump-style schema-in-dump export (ClawGraph-style full graph + ontology export), MCP Python SDK dual error-channel semantics. Clean-room implementation, MIT.
