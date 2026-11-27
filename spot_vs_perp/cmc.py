"""CoinMarketCap Pro API client.
Key mode (default, CMC_MODE=key): the key comes only from the CMC_API_KEY environment variable.
x402 mode (CMC_MODE=x402): pay per call in USDC on Base, see x402.py (dry-run by default: nothing is signed or paid)."""
import json, os
from . import http, x402

BASE = os.environ.get("CMC_BASE_URL", "https://pro-api.coinmarketcap.com")
ENDPOINTS = {
    "quotes": "/v2/cryptocurrency/quotes/latest",      # spot price, volume, market cap per symbol
    "listings": "/v1/cryptocurrency/listings/latest",  # top-N by market cap
    "x402_quotes": x402.QUOTES_PATH,                   # same data, v3 shape, $0.01 USDC per call on Base
}
FX = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests", "fixtures")

def cmc_mode(): return os.environ.get("CMC_MODE", "key").strip().lower()

class MissingKey(RuntimeError): pass
NEVER_FROM_FILE = {"CMC_X402_PAYER_KEY", "CMC_X402_ALLOW_PAY"}   # gitleaks:allow (env var names, not secrets)

def _dotenv(path=".env"):
    """Tiny .env reader (KEY=VALUE lines). Never logs values."""
    try:
        for line in open(path):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1); k = k.strip()
                if k in NEVER_FROM_FILE: continue     # the payer key and the pay switch must come from the real environment
                os.environ.setdefault(k, v.split(" #")[0].strip().strip('"').strip("'"))
    except FileNotFoundError:
        pass

def _key():
    if not os.environ.get("CMC_API_KEY"): _dotenv()
    k = os.environ.get("CMC_API_KEY", "").strip()
    if not k: raise MissingKey("CMC_API_KEY is not set. Copy .env.example to .env and add your own CoinMarketCap key.")
    return k

def _get(path, params, transport=http.request):
    q = "&".join(f"{k}={v}" for k, v in params.items())
    return transport("GET", f"{BASE}{path}?{q}", headers={"X-CMC_PRO_API_KEY": _key()})

def _usd(e):
    """USD quote from either shape: v2 {"quote": {"USD": {...}}} or v3 {"quote": [{"symbol": "USD", ...}]}."""
    q = e.get("quote") or {}
    if isinstance(q, list): return next((x for x in q if x.get("symbol") == "USD" or x.get("id") == 2781), q[0] if q else {})
    return q.get("USD", {})

def _entries_by_symbol(raw):
    data = raw.get("data") or {}
    if isinstance(data, dict): items = [e for v in data.values() for e in (v if isinstance(v, list) else [v])]   # v2, or v3 keyed by id
    else: items = list(data)                                                                                    # v3: array
    by = {}
    for e in items:
        if isinstance(e, dict) and e.get("symbol"): by.setdefault(e["symbol"].upper(), []).append(e)
    return by

def _x402_raw(symbols, get=None, signer=None, policy=None, log=None):
    url = f"https://{x402.HOST}{x402.QUOTES_PATH}?symbol={','.join(s.upper() for s in symbols)}&convert=USD&aux=cmc_rank"
    if get is None and x402.mode() == "mock":
        get = x402.MockServer(json.load(open(os.path.join(FX, "cmc_x402_challenge_real.json"))),
                              json.load(open(os.path.join(FX, "cmc_v3_quotes_synthetic.json"))))
    raw, receipt = x402.paid_get(url, signer=signer, policy=policy, get=get or x402.http_get, log=log)
    raw["_x402_receipt"] = receipt
    return raw

def quotes(symbols, transport=http.request, x402_get=None, signer=None, policy=None, log=None):
    """Returns {SYMBOL: {price, volume_24h, market_cap, percent_change_24h, cmc_id, name, last_updated}}."""
    _dotenv()
    if cmc_mode() == "x402":
        raw = _x402_raw(symbols, get=x402_get, signer=signer, policy=policy, log=log)
    else:
        raw = _get(ENDPOINTS["quotes"], {"symbol": ",".join(s.upper() for s in symbols), "convert": "USD",
                   "aux": "cmc_rank"}, transport)   # skip tags/platform/supply blobs: a 5-ticker lookup was 104 KB with the defaults
    out = {}
    for sym, entries in _entries_by_symbol(raw).items():
        if not entries: continue
        e = max(entries, key=lambda x: (_usd(x).get("market_cap") or 0))  # pick the main asset if a ticker is shared
        usd = _usd(e)
        out[sym.upper()] = {"price": usd.get("price"), "volume_24h": usd.get("volume_24h"), "market_cap": usd.get("market_cap"),
                            "percent_change_24h": usd.get("percent_change_24h"), "cmc_id": e.get("id"), "name": e.get("name"),
                            "last_updated": usd.get("last_updated")}
    return out, raw

def top_symbols(limit=20, transport=http.request):
    raw = _get(ENDPOINTS["listings"], {"limit": int(limit), "convert": "USD"}, transport)
    return [e["symbol"] for e in raw.get("data", [])], raw
