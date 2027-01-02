import unittest
from ontology_memory import OntologyMemory

class T(unittest.TestCase):
    def setUp(self):
        self.m = OntologyMemory(":memory:")
        for n,t in [("alice","Person"),("demo","Project"),("lib","Project"),("sqlite","Tool")]:
            self.m.entity(n,t)
        self.m.fact("alice","worksOn","demo","2026-01-01")
        self.m.fact("demo","dependsOn","lib","2026-01-01")
        self.m.fact("lib","dependsOn","sqlite","2026-01-01")
    def test_inverse(self):
        self.assertIn({"subj":"demo","rel":"workedOnBy","obj":"alice"}, self.m.infer_inverse())
    def test_transitive(self):
        pairs={(r["subj"],r["obj"]) for r in self.m.infer_transitive("dependsOn")}
        self.assertIn(("demo","sqlite"), pairs)
    def test_bitemporal(self):
        self.m.fact("alice","worksOn","lib","2025-01-01","2025-06-01")
        then={r["obj"] for r in self.m.query(subj="alice",at="2025-03-01")}
        now={r["obj"] for r in self.m.query(subj="alice",at="2026-06-01")}
        self.assertEqual(then,{"lib"}); self.assertEqual(now,{"demo"})
    def test_consistency_catches_duplicate(self):
        self.m.fact("alice","worksOn","demo","2026-02-01")
        kinds={i["kind"] for i in self.m.check_consistency()}
        self.assertIn("duplicate_active", kinds)
    def test_hot_index_is_entity_sized(self):
        idx=self.m.hot_index()
        self.assertEqual(len(idx),4)
        self.assertTrue(any("alice" in l for l in idx))
    def test_search(self):
        self.assertTrue(self.m.search("sqlite"))

    def test_alias_and_confidence(self):
        self.m.alias("SQLite3","sqlite")
        self.m.fact("demo","dependsOn","SQLite3","2026-02-01",confidence=0.5)
        rows=self.m.query(obj="sqlite")
        self.assertTrue(any(r["confidence"]==0.5 for r in rows))
        sure=self.m.query(obj="sqlite",min_confidence=0.9)
        self.assertTrue(all(r["confidence"]>=0.9 for r in sure))

if __name__=="__main__":
    unittest.main()

class SimilarCacheT(unittest.TestCase):
    def test_cache_invalidates_on_write_and_close(self):
        m = OntologyMemory(":memory:")
        m.entity("keenable", "Platform"); m.entity("acct", "Account")
        m.fact("acct", "claimedFrom", "keenable", "2026-12-29")
        self.assertTrue(m.similar("keenable"))
        m.fact("acct", "hasQuota", "keenable-quota", "2026-12-29")
        hits = {(h["subj"], h["obj"]) for h in m.similar("keenable quota")}
        self.assertIn(("acct", "keenable-quota"), hits)
        m.close_fact("acct", "hasQuota", "keenable-quota", "2027-01-01")
        hits = {(h["subj"], h["obj"]) for h in m.similar("keenable quota")}
        self.assertNotIn(("acct", "keenable-quota"), hits)

class ContradictionT(unittest.TestCase):
    def test_default_functional_conflict_detected(self):
        m = OntologyMemory(":memory:")
        m.entity("acct", "Account")
        m.fact("acct", "expiresOn", "d1", "2026-01-01")
        m.fact("acct", "expiresOn", "d2", "2026-02-01")
        hits = m.contradictions()
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["n"], 2)
    def test_duplicate_same_value_is_not_contradiction(self):
        m = OntologyMemory(":memory:")
        m.fact("acct", "expiresOn", "d1", "2026-01-01")
        m.fact("acct", "expiresOn", "d1", "2026-02-01")
        self.assertEqual(m.contradictions(), [])
    def test_multivalued_and_closed_not_flagged(self):
        m = OntologyMemory(":memory:")
        m.fact("alice", "hasAccount", "a1", "2026-01-01")
        m.fact("alice", "hasAccount", "a2", "2026-01-01")
        m.fact("acct", "expiresOn", "d1", "2026-01-01")
        m.close_fact("acct", "expiresOn", "d1", "2026-06-01")
        m.fact("acct", "expiresOn", "d2", "2026-06-01")
        self.assertEqual(m.contradictions(), [])
    def test_set_functional_toggle_persists(self):
        import os, tempfile
        fd, p = tempfile.mkstemp(suffix=".db"); os.close(fd); os.unlink(p)
        try:
            m = OntologyMemory(p)
            m.fact("acct", "expiresOn", "d1", "2026-01-01")
            m.fact("acct", "expiresOn", "d2", "2026-02-01")
            self.assertEqual(len(m.contradictions()), 1)
            m.set_functional("expiresOn", False)
            self.assertEqual(m.contradictions(), [])
            self.assertEqual(OntologyMemory(p).contradictions(), [])
            with self.assertRaises(ValueError):
                m.set_functional("nope")
        finally:
            os.unlink(p)

class SearchT(unittest.TestCase):
    def setUp(self):
        self.m = OntologyMemory(":memory:")
        self.m.entity("记忆系统", "Project"); self.m.entity("keenable", "Platform")
        self.m.fact("alice", "worksOn", "记忆系统", "2026-01-01")
        self.m.fact("acct", "claimedFrom", "keenable", "2026-12-29")
        self.m.fact("acct", "expiresOn", "到期提醒", "2026-12-29")
    def test_cjk_substring_any_length(self):
        for q in ("记", "记忆", "忆系", "记忆系统", "到期"):
            self.assertTrue(self.m.search(q), q)
        self.assertEqual(self.m.search("记系"), [])  # not a substring
    def test_latin_prefix_and_mixed(self):
        self.assertTrue(self.m.search("kee"))
        self.assertTrue(self.m.search("keenable"))
        self.assertTrue(self.m.search("acct 到期"))
        self.assertEqual(self.m.search("keenable 记忆"), [])  # AND across facts
        self.assertEqual(self.m.search(""), [])
    def test_old_db_fts_rebuilt_on_open(self):
        import os, sqlite3, tempfile
        fd, p = tempfile.mkstemp(suffix=".db"); os.close(fd); os.unlink(p)
        try:
            m = OntologyMemory(p)
            m.fact("alice", "worksOn", "记忆系统", "2026-01-01")
            # Simulate a pre-bigram index: whole CJK run as one token.
            m.c.execute("DELETE FROM facts_fts")
            m.c.execute("INSERT INTO facts_fts(rowid,subj,rel,obj) VALUES (1,'alice','worksOn','记忆系统')")
            m.c.execute("PRAGMA user_version=1"); m.c.commit(); m.c.close()
            m2 = OntologyMemory(p)
            self.assertTrue(m2.search("记忆"))
            self.assertEqual(m2.c.execute("PRAGMA user_version").fetchone()[0], 2)
        finally:
            os.unlink(p)

class ExportRoundTripT(unittest.TestCase):
    def _seed(self):
        m = OntologyMemory(":memory:")
        m.add_type("Vendor", "Platform")
        m.add_relation("billedBy", "Account", "Vendor", inverse="bills", functional=True)
        m.add_relation("peerOf", "Vendor", "Vendor", symmetric=True)
        m.set_functional("expiresOn", False)  # toggle off a default
        m.entity("acct", "Account"); m.entity("v1", "Vendor"); m.entity("v2", "Vendor")
        m.entity("d1", "Deadline"); m.entity("d2", "Deadline")
        m.fact("acct", "billedBy", "v1", "2027-01-01")
        m.fact("acct", "billedBy", "v2", "2027-01-01")
        m.fact("acct", "expiresOn", "d1", "2027-01-01")
        m.fact("acct", "expiresOn", "d2", "2027-01-01")
        m.touch("acct", "acct")
        return m
    def test_schema_and_state_survive_round_trip(self):
        m = self._seed()
        m2 = OntologyMemory.import_json(":memory:", m.export_json())
        self.assertEqual(m2.check_consistency(), [])
        # custom functional relation still scanned; toggled-off default stays off
        self.assertEqual([c["rel"] for c in m2.contradictions()], ["billedBy"])
        rel = dict(m2.c.execute("SELECT * FROM relations WHERE name='peerOf'").fetchone())
        self.assertEqual(rel["symmetric"], 1)
        typ = dict(m2.c.execute("SELECT * FROM types WHERE name='Vendor'").fetchone())
        self.assertEqual(typ["parent"], "Platform")
        self.assertEqual(m2.retention("acct")["hits"], 2)
        rec = [r[0] for r in m.c.execute("SELECT recorded_at FROM facts ORDER BY id")]
        rec2 = [r[0] for r in m2.c.execute("SELECT recorded_at FROM facts ORDER BY id")]
        self.assertEqual(rec, rec2)
    def test_old_format_still_imports(self):
        import json
        old = json.dumps({"entities": [{"id": "a", "type": "Person", "label": "a"},
                                        {"id": "p", "type": "Project", "label": "p"}],
                          "facts": [{"subj": "a", "rel": "worksOn", "obj": "p",
                                     "valid_from": "2026-01-01", "valid_to": None}],
                          "aliases": []})
        m = OntologyMemory.import_json(":memory:", old)
        self.assertEqual(m.check_consistency(), [])
        self.assertEqual(len(m.query(subj="a")), 1)

class McpWireT(unittest.TestCase):
    """Bad calls must not kill the MCP server: protocol errors get
    JSON-RPC error frames, tool errors get isError results, and the
    next request is still answered (official MCP SDK semantics)."""
    def _run(self, lines):
        import json, os, subprocess, sys
        here = os.path.dirname(os.path.abspath(__file__))
        inp = "\n".join(l if isinstance(l, str) else json.dumps(l)
                        for l in lines) + "\n"
        p = subprocess.run([sys.executable, "mcp_server.py", ":memory:"],
                           input=inp, capture_output=True, text=True,
                           cwd=here, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        return [json.loads(l) for l in p.stdout.strip().splitlines()]
    def test_bad_calls_do_not_kill_server(self):
        out = self._run([
            {"jsonrpc":"2.0","id":1,"method":"initialize","params":{}},
            {"jsonrpc":"2.0","method":"notifications/initialized"},
            {"jsonrpc":"2.0","id":2,"method":"tools/call",
             "params":{"name":"memory_nope","arguments":{}}},
            {"jsonrpc":"2.0","id":3,"method":"tools/call",
             "params":{"name":"memory_similar","arguments":{}}},
            {"jsonrpc":"2.0","id":4,"method":"tools/call",
             "params":{"name":"memory_similar","arguments":{"text":42}}},
            "not json",
            {"jsonrpc":"2.0","id":5,"method":"bogus/method"},
            {"jsonrpc":"2.0","id":6,"method":"ping"},
            {"jsonrpc":"2.0","id":7,"method":"tools/list"},
        ])
        by_id = {r["id"]: r for r in out}
        self.assertEqual(by_id[2]["error"]["code"], -32602)   # unknown tool
        self.assertTrue(by_id[3]["result"]["isError"])        # missing arg
        self.assertIn("text", by_id[3]["result"]["content"][0]["text"])
        self.assertTrue(by_id[4]["result"]["isError"])        # wrong type
        self.assertEqual(by_id[None]["error"]["code"], -32700)  # parse error
        self.assertEqual(by_id[5]["error"]["code"], -32601)   # unknown method
        self.assertEqual(by_id[6]["result"], {})              # ping
        self.assertEqual(len(by_id[7]["result"]["tools"]), 7)  # still alive
