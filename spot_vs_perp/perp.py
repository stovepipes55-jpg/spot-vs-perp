"""Perp side: Hyperliquid public info API (free, no key) and the free cryptofeed402 teaser.
This tool only READS from these sources. It never sends CMC data anywhere."""
from . import http

HL_INFO = "https://api.hyperliquid.xyz/info"
CF402_TEASER = "https://cryptofeed402.site/brief/teaser"

def hyperliquid(transport=http.request):
    """Returns {SYMBOL: {mark, oracle, funding_1h, funding_8h, open_interest, day_ntl_vlm}} for main-dex perps."""
    meta, ctxs = transport("POST", HL_INFO, body={"type": "metaAndAssetCtxs"})
    out = {}
    for asset, c in zip(meta["universe"], ctxs):
        try:
            f1 = float(c["funding"])
            out[asset["name"].upper()] = {"mark": float(c["markPx"]), "oracle": float(c["oraclePx"]), "funding_1h": f1,
                                          "funding_8h": f1 * 8, "open_interest": float(c["openInterest"]),
                                          "day_ntl_vlm": float(c.get("dayNtlVlm", 0))}
        except (KeyError, TypeError, ValueError):
            continue
    return out

def cryptofeed402_teaser(transport=http.request):
    """Free route, no payment. Used only for the 'extreme funding' context line."""
    return transport("GET", CF402_TEASER)
