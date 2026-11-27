"""Minimal MCP server over stdio (JSON-RPC 2.0, newline-delimited). No SDK needed.
Tool: spot_vs_perp(symbols: list[str]) -> CMC spot vs Hyperliquid perp basis and funding."""
import json, sys
from . import core, cmc, x402, __version__

TOOLS = [{"name": "spot_vs_perp",
          "description": "Compare CoinMarketCap spot price/market cap with Hyperliquid perp mark and funding for given symbols; returns basis in bps, funding per 8h, flags and a plain-English summary.",
          "inputSchema": {"type": "object", "properties": {"symbols": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 20}},
                          "required": ["symbols"]}}]

def handle(msg, impl=core.spot_vs_perp):
    mid, method = msg.get("id"), msg.get("method")
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}},
                "serverInfo": {"name": "spot-vs-perp", "version": __version__}}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        p = msg.get("params", {})
        if p.get("name") != "spot_vs_perp":
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": "unknown tool"}}
        syms = [str(s).upper()[:20] for s in (p.get("arguments", {}).get("symbols") or [])][:20]
        try:
            res = impl(syms); text = json.dumps(res, indent=1); err = False
        except cmc.MissingKey as e:
            text, err = str(e), True
        except x402.DryRun as e:
            text, err = "x402 dry-run, nothing signed or paid: " + json.dumps(e.plan), True
        except Exception as e:
            text, err = f"upstream error: {e}", True
        return {"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": text}], "isError": err}}
    if mid is None: return None   # notification
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "method not found"}}

def main():
    for line in sys.stdin:
        if not line.strip(): continue
        try: out = handle(json.loads(line))
        except ValueError: out = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        if out is not None: sys.stdout.write(json.dumps(out) + "\n"); sys.stdout.flush()

if __name__ == "__main__": main()
