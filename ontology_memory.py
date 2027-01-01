"""Ontology SQLite memory: typed entities, typed relations, bitemporal facts, pure SQL."""
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS types(name TEXT PRIMARY KEY, parent TEXT);
CREATE TABLE IF NOT EXISTS relations(name TEXT PRIMARY KEY, domain TEXT, range TEXT,
  inverse TEXT, transitive INTEGER DEFAULT 0, symmetric INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS entities(id TEXT PRIMARY KEY, type TEXT, label TEXT);
CREATE TABLE IF NOT EXISTS facts(id INTEGER PRIMARY KEY, subj TEXT, rel TEXT, obj TEXT,
  valid_from TEXT, valid_to TEXT, recorded_at TEXT DEFAULT (datetime('now')), source TEXT,
  confidence REAL DEFAULT 1.0);
CREATE VIRTUAL TABLE IF NOT EXISTS facts_fts USING fts5(subj, rel, obj);
CREATE TABLE IF NOT EXISTS aliases(alias TEXT PRIMARY KEY, entity TEXT);
CREATE TABLE IF NOT EXISTS heat(entity TEXT PRIMARY KEY, hits INTEGER DEFAULT 0, last_hit TEXT);
CREATE INDEX IF NOT EXISTS idx_facts_subj ON facts(subj, valid_to);
CREATE INDEX IF NOT EXISTS idx_facts_obj ON facts(obj, valid_to);
CREATE INDEX IF NOT EXISTS idx_facts_rel ON facts(rel, valid_to);
"""

DEFAULT_TYPES = [("Person",None),("Agent",None),("Project",None),("Tool",None),
 ("Platform","Tool"),("Channel","Platform"),("Account",None),("Rule",None),
 ("Failure",None),("Task",None),("Deadline",None),("Quota",None)]
# (name, domain, range, inverse, transitive, symmetric, functional)
# functional = OWL FunctionalProperty: at most one distinct active value.
DEFAULT_RELATIONS = [
 ("worksOn","Person","Project","workedOnBy",0,0,0),("workedOnBy","Project","Person","worksOn",0,0,0),
 ("uses","Agent","Tool","usedBy",0,0,0),("usedBy","Tool","Agent","uses",0,0,0),
 ("dependsOn","Project","Tool","dependedOnBy",1,0,0),("dependedOnBy","Tool","Project","dependsOn",0,0,0),
 ("hasAccount","Person","Account","accountOf",0,0,0),("accountOf","Account","Person","hasAccount",0,0,0),
 ("blockedBy","Project","Failure","blocks",0,0,0),("blocks","Failure","Project","blockedBy",0,0,0),
 ("governedBy","Project","Rule","governs",0,0,0),("governs","Rule","Project","governedBy",0,0,0),
 ("relatedTo","Project","Project","relatedTo",0,1,0),
 ("expiresOn","Account","Deadline",None,0,0,1),("hasQuota","Account","Quota",None,0,0,1),
 ("claimedFrom","Account","Platform",None,0,0,1),("publishesOn","Project","Platform",None,0,0,0),
 ("sellsOn","Project","Platform",None,0,0,1)]

class OntologyMemory:
    def __init__(self, path="brain.db"):
        self.c = sqlite3.connect(path)
        self.functional_relations = ["expiresOn", "hasQuota", "claimedFrom", "sellsOn"]
        self._version = 0
        self._sim_cache = None
        self.c.row_factory = sqlite3.Row
        self.c.executescript(SCHEMA)
        cols = [r[1] for r in self.c.execute("PRAGMA table_info(facts)")]
        if "confidence" not in cols:
            self.c.execute("ALTER TABLE facts ADD COLUMN confidence REAL DEFAULT 1.0")
        rcols = [r[1] for r in self.c.execute("PRAGMA table_info(relations)")]
        if "functional" not in rcols:
            self.c.execute("ALTER TABLE relations ADD COLUMN functional INTEGER DEFAULT 0")
        self.c.executemany("INSERT OR IGNORE INTO types VALUES (?,?)", DEFAULT_TYPES)
        self.c.executemany("INSERT OR IGNORE INTO relations(name,domain,range,inverse,transitive,symmetric,functional) VALUES (?,?,?,?,?,?,?)", DEFAULT_RELATIONS)
        if self.c.execute("PRAGMA user_version").fetchone()[0] < 1:
            # One-time repair: DBs seeded before functional was part of
            # the seed rows have functional=0 on every default relation,
            # which silently disabled contradictions(). user_version
            # marks the repair done so a later set_functional() choice
            # is never overwritten on reopen.
            self.c.execute("UPDATE relations SET functional=1 WHERE name IN (%s)"
                           % ",".join("?" * len(self.functional_relations)),
                           self.functional_relations)
            self.c.execute("PRAGMA user_version=1")
        self.c.commit()
    def entity(self, eid, etype, label=None):
        self.c.execute("INSERT OR REPLACE INTO entities VALUES (?,?,?)", (eid, etype, label or eid)); self.c.commit()
    def alias(self, alias, entity):
        """Map a variant name to the canonical entity id, so the same
        thing never lands twice under two spellings."""
        self.c.execute("INSERT OR REPLACE INTO aliases VALUES (?,?)", (alias.lower(), entity)); self.c.commit()
    def resolve(self, name):
        row = self.c.execute("SELECT entity FROM aliases WHERE alias=?", (name.lower(),)).fetchone()
        return row[0] if row else name
    def fact(self, subj, rel, obj, valid_from, valid_to=None, source="manual", confidence=1.0):
        subj, obj = self.resolve(subj), self.resolve(obj)
        cur = self.c.execute("INSERT INTO facts(subj,rel,obj,valid_from,valid_to,source,confidence) VALUES (?,?,?,?,?,?,?)",
                             (subj, rel, obj, valid_from, valid_to, source, confidence))
        self.c.execute("INSERT INTO facts_fts(rowid,subj,rel,obj) VALUES (?,?,?,?)",
                       (cur.lastrowid, subj, rel, obj)); self.c.commit()
        self._version += 1
        return cur.lastrowid
    def close_fact(self, subj, rel, obj, valid_to):
        """Bitemporal close: never delete, just end validity."""
        self.c.execute("UPDATE facts SET valid_to=? WHERE subj=? AND rel=? AND obj=? AND valid_to IS NULL",
                       (valid_to, subj, rel, obj)); self.c.commit()
        self._version += 1
    def query(self, subj=None, rel=None, obj=None, at=None, min_confidence=0.0):
        if subj: subj = self.resolve(subj)
        if obj: obj = self.resolve(obj)
        q = "SELECT subj,rel,obj,valid_from,valid_to,source,confidence FROM facts WHERE confidence>=?"; args=[min_confidence]
        for col,val in (("subj",subj),("rel",rel),("obj",obj)):
            if val: q += f" AND {col}=?"; args.append(val)
        if at: q += " AND valid_from<=? AND (valid_to IS NULL OR valid_to>?)"; args += [at, at]
        else: q += " AND valid_to IS NULL"
        rows = [dict(r) for r in self.c.execute(q, args)]
        self.touch(*{r["subj"] for r in rows} | {r["obj"] for r in rows})
        return rows
    def infer_inverse(self):
        """Every explicit fact yields its inverse relation for free."""
        return [dict(r) for r in self.c.execute(
          "SELECT f.obj AS subj, r.inverse AS rel, f.subj AS obj FROM facts f "
          "JOIN relations r ON f.rel=r.name WHERE r.inverse IS NOT NULL AND f.valid_to IS NULL")]
    def infer_transitive(self, rel="dependsOn"):
        return [dict(r) for r in self.c.execute(
          "WITH RECURSIVE reach(a,b,d) AS ("
          " SELECT subj,obj,1 FROM facts WHERE rel=? AND valid_to IS NULL"
          " UNION SELECT reach.a,f.obj,reach.d+1 FROM reach JOIN facts f"
          "   ON f.subj=reach.b AND f.rel=? AND f.valid_to IS NULL AND reach.d<6)"
          " SELECT a AS subj, ? AS rel, b AS obj, d AS depth FROM reach", (rel, rel, rel))]
    def check_consistency(self):
        """Audit explicit facts before trusting inference. Returns list of issues;
        empty list means clean. Inference amplifies errors, so check the seeds:
        unknown entities/relations, domain/range type violations, bad validity
        intervals, duplicate active facts, and cycles in transitive relations."""
        issues = []
        entities = {r["id"]: r["type"] for r in self.c.execute("SELECT id,type FROM entities")}
        parents = {r["name"]: r["parent"] for r in self.c.execute("SELECT name,parent FROM types")}
        def is_a(actual, expected):
            seen = set()
            while actual and actual not in seen:
                if actual == expected: return True
                seen.add(actual); actual = parents.get(actual)
            return False
        relations = {r["name"]: dict(r) for r in self.c.execute("SELECT * FROM relations")}
        facts = [dict(r) for r in self.c.execute("SELECT * FROM facts")]
        seen = {}
        for f in facts:
            rel = relations.get(f["rel"])
            if rel is None:
                issues.append({"kind": "unknown_relation", "fact": f["id"], "detail": f["rel"]})
                continue
            for side, expected in (("subj", rel["domain"]), ("obj", rel["range"])):
                actual = entities.get(f[side])
                if actual is None:
                    issues.append({"kind": "unknown_entity", "fact": f["id"], "detail": f[side]})
                elif expected and not is_a(actual, expected):
                    issues.append({"kind": "type_violation", "fact": f["id"],
                                   "detail": f"{f[side]} is {actual}, {f['rel']} expects {expected} on {side}"})
            if f["valid_to"] and f["valid_to"] <= f["valid_from"]:
                issues.append({"kind": "bad_interval", "fact": f["id"],
                               "detail": f"{f['valid_from']}..{f['valid_to']}"})
            if f["valid_to"] is None:
                key = (f["subj"], f["rel"], f["obj"])
                if key in seen:
                    issues.append({"kind": "duplicate_active", "fact": f["id"],
                                   "detail": f"duplicates fact {seen[key]}"})
                seen[key] = f["id"]
        for name, rel in relations.items():
            if rel["transitive"]:
                for row in self.infer_transitive(name):
                    if row["subj"] == row["obj"]:
                        issues.append({"kind": "transitive_cycle", "fact": None,
                                       "detail": f"{row['subj']} {name} itself via depth {row['depth']}"})
                        break
        return issues

    def touch(self, *entities):
        """MemoryOS-style heat: every recall warms the entity. Hot
        entities stay in the hot zone, cold ones become eviction
        candidates instead of bloating memory forever."""
        from datetime import date
        for e in entities:
            e = self.resolve(e)
            self.c.execute("INSERT INTO heat VALUES (?,1,?) ON CONFLICT(entity) "
                           "DO UPDATE SET hits=hits+1, last_hit=excluded.last_hit",
                           (e, date.today().isoformat()))
        self.c.commit()
    def heat_report(self, cold_below=1):
        rows = self.c.execute(
            "SELECT e.id, COALESCE(h.hits,0) AS hits, h.last_hit FROM entities e "
            "LEFT JOIN heat h ON h.entity=e.id ORDER BY hits DESC, e.id")
        return [{"entity": r[0], "hits": r[1], "last_hit": r[2],
                 "cold": r[1] <= cold_below} for r in rows]
    def hot_index(self):
        """Index layer: the only thing that belongs in the hot zone
        (e.g. MEMORY.md). One line per entity: id, type, active fact
        count. Bodies, relations and history stay in the database and
        are queried on demand, so the hot zone grows with the number
        of entities, not the number of facts."""
        counts = {}
        for (name,) in self.c.execute(
                "SELECT subj FROM facts WHERE valid_to IS NULL "
                "UNION ALL SELECT obj FROM facts WHERE valid_to IS NULL"):
            counts[name] = counts.get(name, 0) + 1
        rows = [(r[0], r[1], counts.get(r[0], 0)) for r in self.c.execute(
            "SELECT id, type FROM entities ORDER BY type, id")]
        return [f"{n} [{t}] {c} facts" for n, t, c in rows]

    def search(self, text):
        # Quote each term so hyphens/dates are literal, not FTS syntax.
        q = " ".join('"' + t.replace('"', '""') + '"' for t in text.split())
        return [dict(r) for r in self.c.execute(
          "SELECT f.subj,f.rel,f.obj,f.valid_from,f.valid_to,f.source "
          "FROM facts_fts JOIN facts f ON f.id=facts_fts.rowid "
          "WHERE facts_fts MATCH ? AND f.valid_to IS NULL", (q,))]

    def similar(self, text, top=5):
        """Fuzzy retrieval: character n-gram TF-IDF cosine over active
        facts, no embeddings, no API key. Catches typos, synonyms and
        half-remembered names that exact FTS misses.

        An in-memory inverted index (gram -> fact postings, with
        precomputed IDF doc norms) is built once and reused until a
        fact is written or closed. Only facts sharing a gram with the
        query are rescored; zero shared grams means zero score, so
        results are identical to scanning every fact."""
        import math
        def grams(t):
            t = t.lower(); g = {}
            for n in (2, 3):
                for i in range(len(t) - n + 1):
                    g[t[i:i+n]] = g.get(t[i:i+n], 0) + 1
            return g
        if self._sim_cache is None or self._sim_cache[0] != self._version:
            docs = [dict(r) for r in self.c.execute(
                "SELECT subj,rel,obj,source,confidence,valid_from FROM facts WHERE valid_to IS NULL")]
            dg = [grams(f"{d['subj']} {d['rel']} {d['obj']}") for d in docs]
            df = {}
            for g in dg:
                for k in g: df[k] = df.get(k, 0) + 1
            idf = {k: math.log(1 + len(docs) / v) for k, v in df.items()}
            postings, norms = {}, []
            for i, g in enumerate(dg):
                norms.append(math.sqrt(sum((v * idf[k]) ** 2 for k, v in g.items())) or 1)
                for k in g: postings.setdefault(k, []).append(i)
            self._sim_cache = (self._version, docs, dg, idf, postings, norms)
        _, docs, dg, idf, postings, norms = self._sim_cache
        if not docs: return []
        qg = grams(text)
        if not qg: return []
        qv = {k: v * idf.get(k, math.log(1 + len(docs))) for k, v in qg.items()}
        qn = math.sqrt(sum(v*v for v in qv.values())) or 1
        cand = set()
        for k in qg: cand.update(postings.get(k, ()))
        from datetime import date
        today = date.today()
        scored = []
        for i in cand:
            d, g = docs[i], dg[i]
            score = sum(qv[k] * g.get(k, 0) * idf.get(k, 0) for k in qv) / (qn * norms[i])
            try:
                age = max((today - date.fromisoformat(d["valid_from"])).days, 0)
            except Exception:
                age = 0
            rank = score * d["confidence"] * (0.5 ** (age / 180))
            if score > 0: scored.append((i, {**d, "score": round(rank, 3)}))
        return [d for _, d in sorted(scored, key=lambda x: (-x[1]["score"], x[0]))[:top]]

    def associate(self, seed, top=8, alpha=0.85, steps=30):
        """HippoRAG-style associative recall: personalized PageRank over
        the entity graph. Seed one entity, get everything it is
        connected to through chains, ranked by closeness. Multi-hop
        questions stop needing hand-written joins."""
        seed = self.resolve(seed)
        edges = {}
        for r in self.c.execute("SELECT subj,obj FROM facts WHERE valid_to IS NULL"):
            edges.setdefault(r[0], []).append(r[1])
            edges.setdefault(r[1], []).append(r[0])
        if seed not in edges: return []
        score = {seed: 1.0}
        for _ in range(steps):
            nxt = {seed: 1 - alpha}
            for node, val in score.items():
                nbrs = edges.get(node, [])
                if not nbrs: continue
                share = alpha * val / len(nbrs)
                for nb in nbrs: nxt[nb] = nxt.get(nb, 0) + share
            score = nxt
        ranked = sorted(((n, round(v, 4)) for n, v in score.items() if n != seed),
                        key=lambda x: -x[1])
        return [{"entity": n, "score": v} for n, v in ranked[:top]]

    def add_type(self, name, parent=None):
        """Open type registry: real memory invents types faster than
        any fixed list. Register at runtime, persisted in the DB."""
        self.c.execute("INSERT OR IGNORE INTO types VALUES (?,?)", (name, parent)); self.c.commit()
    def add_relation(self, name, domain, range_, inverse=None, transitive=False, functional=False):
        self.c.execute("INSERT OR IGNORE INTO relations(name,domain,range,inverse,transitive,symmetric,functional) VALUES (?,?,?,?,?,0,?)",
                       (name, domain, range_, inverse, int(transitive), int(functional))); self.c.commit()
    def set_functional(self, name, functional=True):
        """Declare an existing relation single-valued (or not).
        Only functional relations are contradiction-scanned."""
        cur = self.c.execute("UPDATE relations SET functional=? WHERE name=?",
                             (int(functional), name))
        if cur.rowcount == 0:
            raise ValueError(f"unknown relation: {name}")
        self.c.commit()
    def contradictions(self):
        """Same subject+functional relation, multiple distinct active
        values: the classic new-fact-vs-old-fact fight. Surface it
        instead of silently believing both. A repeated identical value
        is a duplicate (check_consistency flags it), not a
        contradiction; multi-valued relations never flag."""
        functional = tuple(r[0] for r in self.c.execute(
            "SELECT name FROM relations WHERE functional=1"))
        if not functional:
            return []
        rows = self.c.execute(
            "SELECT subj,rel,GROUP_CONCAT(DISTINCT obj) AS objs,"
            "COUNT(DISTINCT obj) AS n FROM facts "
            "WHERE valid_to IS NULL AND rel IN (%s) GROUP BY subj,rel HAVING n>1"
            % ",".join("?" * len(functional)), functional)
        return [dict(r) for r in rows]
    def evolve_links(self, entity, threshold=0.3):
        """A-MEM-style link evolution: when an entity arrives or
        changes, suggest relatedTo links to its nearest neighbours
        by fuzzy similarity, so the graph rewires itself."""
        hits = self.similar(entity, top=10)
        out = []
        for h in hits:
            for cand in (h["subj"], h["obj"]):
                if cand != entity and h["score"] >= threshold:
                    out.append({"from": entity, "to": cand, "score": h["score"]})
        seen, uniq = set(), []
        for o in sorted(out, key=lambda x: -x["score"]):
            if o["to"] not in seen:
                seen.add(o["to"]); uniq.append(o)
        return uniq[:5]
    def themes(self):
        """LightRAG-style dual level: entity level is query/similar,
        theme level groups active facts by relation and type so
        whole-corpus questions get a map, not a pile."""
        by_rel = [dict(r) for r in self.c.execute(
            "SELECT rel,COUNT(*) AS facts FROM facts WHERE valid_to IS NULL "
            "GROUP BY rel ORDER BY facts DESC")]
        by_type = [dict(r) for r in self.c.execute(
            "SELECT type,COUNT(*) AS entities FROM entities GROUP BY type ORDER BY entities DESC")]
        return {"relations": by_rel, "types": by_type}

    def retention(self, entity, half_life_days=30):
        """Mnemos-style forgetting curve: strength decays with time
        since last recall, each hit re-strengthens. Distinguishes
        stored-firmly from recallable-now, which heat alone cannot."""
        import math
        from datetime import date
        row = self.c.execute("SELECT hits,last_hit FROM heat WHERE entity=?",
                             (self.resolve(entity),)).fetchone()
        if not row: return {"entity": entity, "strength": 0.0, "hits": 0}
        hits, last = row
        age = (date.today() - date.fromisoformat(last)).days if last else 999
        strength = min(1.0, hits / 5) * math.exp(-age / half_life_days)
        return {"entity": entity, "strength": round(strength, 3), "hits": hits, "age_days": age}
    def distill_candidates(self, below=0.1):
        """Lesson distillation queue: facts fading below threshold
        should be distilled into a Rule before archiving, not just
        dropped. Returns the queue; the agent writes the lesson."""
        out = []
        for (e,) in self.c.execute("SELECT id FROM entities"):
            r = self.retention(e)
            if r["hits"] > 0 and r["strength"] < below:
                out.append(r)
        return sorted(out, key=lambda x: x["strength"])
    def export_json(self):
        """Portable dump: entities, facts, aliases. Your memory is
        yours, one file in, one JSON out, no lock-in."""
        import json
        return json.dumps({
            "entities": [dict(r) for r in self.c.execute("SELECT id,type,label FROM entities")],
            "facts": [dict(r) for r in self.c.execute(
                "SELECT subj,rel,obj,valid_from,valid_to,source,confidence FROM facts")],
            "aliases": [dict(r) for r in self.c.execute("SELECT alias,entity FROM aliases")],
        }, ensure_ascii=False, indent=1)
    @classmethod
    def import_json(cls, path, text):
        import json
        data = json.loads(text); m = cls(path)
        for e in data["entities"]: m.entity(e["id"], e["type"], e.get("label"))
        for a in data.get("aliases", []): m.alias(a["alias"], a["entity"])
        for f in data["facts"]:
            m.fact(f["subj"], f["rel"], f["obj"], f["valid_from"], f["valid_to"],
                   source=f.get("source", "import"), confidence=f.get("confidence", 1.0))
        return m

def _cli():
    import sys, json
    if len(sys.argv) < 3:
        print("usage: ontology_memory.py <db> query|similar|associate|hot|check|export [args...]")
        return
    m = OntologyMemory(sys.argv[1]); cmd = sys.argv[2]
    if cmd == "query": print(json.dumps(m.query(subj=sys.argv[3] if len(sys.argv) > 3 else None), ensure_ascii=False, indent=1))
    elif cmd == "similar": print(json.dumps(m.similar(" ".join(sys.argv[3:])), ensure_ascii=False, indent=1))
    elif cmd == "associate": print(json.dumps(m.associate(sys.argv[3]), ensure_ascii=False, indent=1))
    elif cmd == "hot": print("\n".join(m.hot_index()))
    elif cmd == "check": print(m.check_consistency() or "clean", m.contradictions() or "no contradictions")
    elif cmd == "export": print(m.export_json())

if __name__ == "__main__" and len(__import__("sys").argv) > 1:
    _cli()
elif __name__ == "__main__":
    m = OntologyMemory(":memory:")
    m.entity("alice","Person"); m.entity("demo","Project"); m.entity("sqlite","Tool")
    m.fact("alice","worksOn","demo","2026-01-01")
    m.fact("demo","dependsOn","sqlite","2026-01-01")
    print("explicit:", m.query(subj="alice"))
    print("inverse :", m.infer_inverse())
    print("search  :", m.search("sqlite"))
    print("check   :", m.check_consistency() or "clean")
