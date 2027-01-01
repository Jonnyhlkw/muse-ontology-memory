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
