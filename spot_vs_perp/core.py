import time
from datetime import datetime, timezone
from . import cmc, perp

EXTREME_8H = 0.0005   # 0.05% per 8h
WIDE_BASIS_BPS = 25

def _age(ts, now):
    try: return round(now - datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp())
    except (AttributeError, ValueError): return None

def join(spot, perps, now=None):
    now = now if now is not None else time.time()
    rows = []
    for sym, s in spot.items():
        p = perps.get(sym)
        row = {"symbol": sym, "name": s.get("name"), "cmc_spot_usd": s.get("price"), "cmc_market_cap": s.get("market_cap"),
               "cmc_volume_24h": s.get("volume_24h"), "cmc_change_24h_pct": s.get("percent_change_24h")}
        if not p or not s.get("price"):
            row.update({"perp": None, "note": "no Hyperliquid main-dex perp for this symbol" if not p else "no CMC price"})
            rows.append(row); continue
        basis = (p["mark"] - s["price"]) / s["price"] * 1e4
        row["cmc_quote_age_s"] = _age(s.get("last_updated"), now)
        flags = []
        if abs(p["funding_8h"]) >= EXTREME_8H: flags.append("extreme_funding_" + ("longs_pay" if p["funding_8h"] > 0 else "shorts_pay"))
        if abs(basis) >= WIDE_BASIS_BPS: flags.append("perp_premium" if basis > 0 else "perp_discount")
        row.update({"hl_mark_usd": p["mark"], "basis_bps": round(basis, 2), "funding_8h_pct": round(p["funding_8h"] * 100, 4),
                    "funding_annualised_pct": round(p["funding_1h"] * 24 * 365 * 100, 2), "hl_open_interest": p["open_interest"],
                    "flags": flags})
        rows.append(row)
    return rows

def _usd(x):
    return f"${x:,.2f}" if x >= 1 else f"${x:.6g}"

def explain(row):
    if row.get("perp", 1) is None: return f"{row['symbol']}: {row['note']}."
    parts = [f"{row['symbol']}: CMC spot {_usd(row['cmc_spot_usd'])}, Hyperliquid perp {_usd(row['hl_mark_usd'])} "
             f"({row['basis_bps']:+.1f} bps), funding {row['funding_8h_pct']:+.4f}% per 8h"]
    if "perp_premium" in row["flags"]: parts.append("perps trade above spot: leveraged longs are paying up")
    if "perp_discount" in row["flags"]: parts.append("perps trade below spot: shorts are crowded")
    if any(f.startswith("extreme_funding") for f in row["flags"]): parts.append("funding is extreme, a squeeze risk if it unwinds")
    age = row.get("cmc_quote_age_s")
    if age is not None and age > 60 and abs(row["basis_bps"]) < WIDE_BASIS_BPS:
        parts.append(f"CMC quote is {age}s old, so a basis this small is within noise")
    return "; ".join(parts) + "."

def spot_vs_perp(symbols, cmc_transport=None, perp_transport=None, **x402_kw):
    kw = {"transport": cmc_transport} if cmc_transport else {}
    spot, raw = cmc.quotes(symbols, **kw, **x402_kw)
    perps = perp.hyperliquid(**({"transport": perp_transport} if perp_transport else {}))
    rows = join(spot, perps)
    x = cmc.cmc_mode() == "x402"
    out = {"rows": rows, "summary": [explain(r) for r in rows],
           "sources": {"spot": "CoinMarketCap " + ("x402 pay-per-call " + cmc.ENDPOINTS["x402_quotes"] if x else "Pro API " + cmc.ENDPOINTS["quotes"]),
                       "perp": "Hyperliquid public info API (metaAndAssetCtxs)", "attribution": "Data provided by CoinMarketCap.com"},
           "disclaimer": "Not financial advice. CMC data is shown to you under your own " + ("x402 payment" if x else "CMC API key") + " and is not redistributed."}
    if x: out["x402_receipt"] = raw.get("_x402_receipt")
    if x and ((out["x402_receipt"] or {}).get("settlement") or {}).get("transaction") == "0xmock":
        out["mock"] = True
        out["summary"] = ["[mock mode: synthetic CMC numbers, nothing paid] " + l for l in out["summary"]]
    return out
