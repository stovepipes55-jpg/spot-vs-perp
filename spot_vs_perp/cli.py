"""Usage: python -m spot_vs_perp.cli BTC ETH SOL [--evidence evidence/]  (needs CMC_API_KEY)"""
import json, os, sys, time
from . import core, cmc, perp, http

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
    try:
        out = core.spot_vs_perp(syms, cmc_transport=logged, perp_transport=logged)
    except cmc.MissingKey as e:
        print(e, file=sys.stderr); return 2
    for line in out["summary"]: print(line)
    print(out["disclaimer"])
    return 0

if __name__ == "__main__": sys.exit(main())
