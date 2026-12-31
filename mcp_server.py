#!/usr/bin/env python3
"""Minimal MCP stdio server: lets any MCP client query the memory ledger.
Zero dependencies, JSON-RPC 2.0 over stdin/stdout."""
import sys, json
from ontology_memory import OntologyMemory

DB = sys.argv[1] if len(sys.argv) > 1 else "memory.db"
m = OntologyMemory(DB)
TOOLS = [
 {"name":"memory_query","description":"Query facts by subject","inputSchema":{"type":"object","properties":{"subj":{"type":"string"}}}},
 {"name":"memory_similar","description":"Fuzzy recall","inputSchema":{"type":"object","properties":{"text":{"type":"string"}},"required":["text"]}},
 {"name":"memory_associate","description":"Associative recall from a seed entity","inputSchema":{"type":"object","properties":{"seed":{"type":"string"}},"required":["seed"]}},
 {"name":"memory_hot","description":"Hot-zone index lines","inputSchema":{"type":"object","properties":{}}},
 {"name":"memory_add_fact","description":"Add a fact (subj, rel, obj, valid_from)","inputSchema":{"type":"object","properties":{"subj":{"type":"string"},"rel":{"type":"string"},"obj":{"type":"string"},"valid_from":{"type":"string"},"confidence":{"type":"number"}},"required":["subj","rel","obj","valid_from"]}},
 {"name":"memory_add_entity","description":"Add an entity","inputSchema":{"type":"object","properties":{"id":{"type":"string"},"type":{"type":"string"}},"required":["id","type"]}},
 {"name":"memory_check","description":"Consistency + contradiction scan","inputSchema":{"type":"object","properties":{}}},
]
def call(name, args):
    if name=="memory_query": return m.query(subj=args.get("subj"))
    if name=="memory_similar": return m.similar(args["text"])
    if name=="memory_associate": return m.associate(args["seed"])
    if name=="memory_hot": return m.hot_index()
    if name=="memory_add_entity": m.entity(args["id"],args["type"]); return {"ok":True}
    if name=="memory_add_fact":
        m.fact(args["subj"],args["rel"],args["obj"],args["valid_from"],confidence=args.get("confidence",1.0)); return {"ok":True}
    if name=="memory_check": return {"consistency":m.check_consistency() or "clean","contradictions":m.contradictions()}
    raise ValueError(name)
for line in sys.stdin:
    line=line.strip()
    if not line: continue
    req=json.loads(line); rid=req.get("id"); method=req.get("method")
    if method=="initialize":
        result={"protocolVersion":"2024-11-05","capabilities":{"tools":{}},"serverInfo":{"name":"muse-ontology-memory","version":"1.0"}}
    elif method=="tools/list": result={"tools":TOOLS}
    elif method=="tools/call":
        p=req["params"]
        result={"content":[{"type":"text","text":json.dumps(call(p["name"],p.get("arguments",{})),ensure_ascii=False)}]}
    else: result={}
    if rid is not None:
        print(json.dumps({"jsonrpc":"2.0","id":rid,"result":result},ensure_ascii=False),flush=True)
