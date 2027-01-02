#!/usr/bin/env python3
"""Minimal MCP stdio server: lets any MCP client query the memory ledger.
Zero dependencies, JSON-RPC 2.0 over stdin/stdout.

Error channels follow the official MCP Python SDK semantics: protocol
errors (unparseable line, unknown method, unknown tool) get a JSON-RPC
error frame; tool execution errors (missing/invalid arguments, handler
exceptions) get a normal result with isError=true and readable text, so
the model can see what went wrong and retry. One bad call must never
kill the server -- before this, any of those crashed the process and
every later request went unanswered. Diagnostics go to stderr; stdout
carries protocol messages only."""
import sys, json, traceback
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
TOOL_NAMES = {t["name"] for t in TOOLS}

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

def _error(rid, code, message):
    return {"jsonrpc":"2.0","id":rid,"error":{"code":code,"message":message}}

def _tool_error(rid, text):
    return {"jsonrpc":"2.0","id":rid,
            "result":{"content":[{"type":"text","text":text}],"isError":True}}

def _validate(name, args):
    """Check arguments against the tool's declared inputSchema.
    Returns an error string naming the problem, or None."""
    if not isinstance(args, dict):
        return f"arguments for {name} must be an object"
    schema = next(t["inputSchema"] for t in TOOLS if t["name"] == name)
    for field in schema.get("required", []):
        if field not in args:
            return f"missing required argument: {field}"
    for field, spec in schema.get("properties", {}).items():
        if field not in args or args[field] is None:
            continue
        want = spec.get("type")
        ok = (want == "string" and isinstance(args[field], str)
              or want == "number" and isinstance(args[field], (int, float))
              and not isinstance(args[field], bool)
              or want not in ("string", "number"))
        if not ok:
            return f"argument {field} must be a {want}"
    return None

def handle(req):
    """One JSON-RPC message in, one response dict (or None for
    notifications) out. Never raises for client-side mistakes."""
    if not isinstance(req, dict) or "method" not in req:
        return _error(req.get("id") if isinstance(req, dict) else None,
                      -32600, "Invalid Request")
    rid, method = req.get("id"), req["method"]
    if method == "initialize":
        result = {"protocolVersion":"2024-11-05","capabilities":{"tools":{}},
                  "serverInfo":{"name":"muse-ontology-memory","version":"1.0"}}
    elif method == "tools/list":
        result = {"tools":TOOLS}
    elif method == "ping":
        result = {}
    elif method == "tools/call":
        params = req.get("params") or {}
        name, args = params.get("name"), params.get("arguments", {})
        if name not in TOOL_NAMES:
            return _error(rid, -32602, f"Unknown tool: {name}")
        problem = _validate(name, args)
        if problem:
            return _tool_error(rid, problem)
        try:
            out = call(name, args)
        except Exception:
            traceback.print_exc(file=sys.stderr)
            return _tool_error(rid, f"error executing tool {name}")
        result = {"content":[{"type":"text",
                               "text":json.dumps(out, ensure_ascii=False)}]}
    elif rid is None:
        return None  # unknown notification: no response, by spec
    else:
        return _error(rid, -32601, f"Method not found: {method}")
    if rid is None:
        return None
    return {"jsonrpc":"2.0","id":rid,"result":result}

def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            resp = _error(None, -32700, "Parse error")
        else:
            resp = handle(req)
        if resp is not None:
            print(json.dumps(resp, ensure_ascii=False), flush=True)

if __name__ == "__main__":
    main()
