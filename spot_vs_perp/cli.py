"""Usage: python -m spot_vs_perp.cli BTC ETH SOL [--evidence evidence/]
Key mode needs CMC_API_KEY. x402 mode: CMC_MODE=x402 (CMC_X402_MODE=dry-run|mock|live; dry-run is the default)."""
import json, os, sys, time
from . import core, cmc, perp, http, x402

def main(argv=None):
    argv = argv or sys.argv[1:]
    ev = None
    if "--evidence" in argv:
        i = argv.index("--evidence"); ev = argv[i + 1]; argv = argv[:i] + argv[i + 2:]
    syms = argv or ["BTC", "ETH", "SOL", "HYPE"]
    def logged(method, url, **kw):
        res = http.request(method, url, **kw)
        if ev:
            os.makedirs(ev, exist_ok=True)
            safe = url.split("?")[0].replace("https://", "").replace("/", "_")
            with open(os.path.join(ev, f"{int(time.time())}_{safe}.json"), "w") as f:   # response only; the key is a header and never written
                json.dump({"request": f"{method} {url}", "response": res}, f, indent=1)
        return res
    def event(kind, **kw):
        print(json.dumps({"event": kind, **kw}), file=sys.stderr)
        if ev:
            os.makedirs(ev, exist_ok=True)
            with open(os.path.join(ev, "x402_events.jsonl"), "a") as f:          # terms and receipts only: no key, no signature
                f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "event": kind, **kw}) + "\n")
    try:
        out = core.spot_vs_perp(syms, cmc_transport=logged, perp_transport=logged, log=event)
    except cmc.MissingKey as e:
        print(e, file=sys.stderr); return 2
    except x402.DryRun as e:
        event("x402_dry_run", **e.plan)
        print(f"x402 dry-run: CMC asks {e.plan['would_pay_usdc']} USDC on {e.plan['network']} to {e.plan['payTo']}. "
              "Nothing was signed or paid. Set CMC_X402_MODE=mock to see the full flow offline.")
        return 3
    except x402.X402Error as e:
        print(f"x402: {e}", file=sys.stderr); return 4
    for line in out["summary"]: print(line)
    if out.get("x402_receipt"): print("x402 receipt:", json.dumps(out["x402_receipt"]))
    print(out["sources"]["attribution"] + ". " + out["disclaimer"])
    return 0

if __name__ == "__main__": sys.exit(main())
