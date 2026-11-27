from . import cmc, perp

EXTREME_8H = 0.0005   # 0.05% per 8h
WIDE_BASIS_BPS = 25

def join(spot, perps):
    rows = []
    for sym, s in spot.items():
        p = perps.get(sym)
        row = {"symbol": sym, "name": s.get("name"), "cmc_spot_usd": s.get("price"), "cmc_market_cap": s.get("market_cap"),
               "cmc_volume_24h": s.get("volume_24h"), "cmc_change_24h_pct": s.get("percent_change_24h")}
        if not p or not s.get("price"):
            row.update({"perp": None, "note": "no Hyperliquid main-dex perp for this symbol" if not p else "no CMC price"})
            rows.append(row); continue
        basis = (p["mark"] - s["price"]) / s["price"] * 1e4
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
    return "; ".join(parts) + "."

def spot_vs_perp(symbols, cmc_transport=None, perp_transport=None):
    kw = {"transport": cmc_transport} if cmc_transport else {}
    spot, _raw = cmc.quotes(symbols, **kw)
    perps = perp.hyperliquid(**({"transport": perp_transport} if perp_transport else {}))
    rows = join(spot, perps)
    return {"rows": rows, "summary": [explain(r) for r in rows],
            "sources": {"spot": "CoinMarketCap Pro API " + cmc.ENDPOINTS["quotes"], "perp": "Hyperliquid public info API (metaAndAssetCtxs)"},
            "disclaimer": "Not financial advice. CMC data is shown to you under your own CMC API key and is not redistributed."}
