"""CoinMarketCap Pro API client. The key comes only from the CMC_API_KEY environment variable."""
import os
from . import http

BASE = os.environ.get("CMC_BASE_URL", "https://pro-api.coinmarketcap.com")
ENDPOINTS = {
    "quotes": "/v2/cryptocurrency/quotes/latest",      # spot price, volume, market cap per symbol
    "listings": "/v1/cryptocurrency/listings/latest",  # top-N by market cap
}

class MissingKey(RuntimeError): pass

def _dotenv(path=".env"):
    """Tiny .env reader (KEY=VALUE lines). Never logs values."""
    try:
        for line in open(path):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1); os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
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

def quotes(symbols, transport=http.request):
    """Returns {SYMBOL: {price, volume_24h, market_cap, percent_change_24h, cmc_id, name, last_updated}}."""
    raw = _get(ENDPOINTS["quotes"], {"symbol": ",".join(s.upper() for s in symbols), "convert": "USD"}, transport)
    out = {}
    for sym, entries in (raw.get("data") or {}).items():
        if isinstance(entries, dict): entries = [entries]
        if not entries: continue
        e = max(entries, key=lambda x: (x.get("quote", {}).get("USD", {}).get("market_cap") or 0))  # pick the main asset if a ticker is shared
        usd = e.get("quote", {}).get("USD", {})
        out[sym.upper()] = {"price": usd.get("price"), "volume_24h": usd.get("volume_24h"), "market_cap": usd.get("market_cap"),
                            "percent_change_24h": usd.get("percent_change_24h"), "cmc_id": e.get("id"), "name": e.get("name"),
                            "last_updated": usd.get("last_updated")}
    return out, raw

def top_symbols(limit=20, transport=http.request):
    raw = _get(ENDPOINTS["listings"], {"limit": int(limit), "convert": "USD"}, transport)
    return [e["symbol"] for e in raw.get("data", [])], raw
