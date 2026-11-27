# spot-vs-perp

An MCP tool for LLM agents that puts **CoinMarketCap spot data** next to **Hyperliquid perpetual futures** and explains the gap: basis in basis points, funding per 8 hours, annualised funding, and plain-English flags (perp premium or discount, extreme funding).

Built for **Build with CMC: API Hackathon, Round 2** — track: *AI Agents and Automation*.

## What the CMC API makes possible
CMC gives one trusted spot reference price, market cap and 24h volume per asset across all venues. Perp venues only know their own mark. Joining the two lets an agent answer "are perp traders paying up versus the real spot market, and how crowded is it?" in one call.

## CMC endpoints used
- `GET /v2/cryptocurrency/quotes/latest?symbol=BTC,ETH&convert=USD`: spot price, market cap, 24h volume, 24h change (used by the `spot_vs_perp` tool)
- `GET /v1/cryptocurrency/listings/latest?limit=N`: top-N symbols by market cap (`cmc.top_symbols`)

Perp side (free, no key): Hyperliquid public info API (`POST https://api.hyperliquid.xyz/info {"type":"metaAndAssetCtxs"}`).

## Run it (5 minutes, Python 3.10+, no dependencies)
```bash
cp .env.example .env            # add your own CMC_API_KEY
python3 -m spot_vs_perp.cli BTC ETH SOL HYPE --evidence evidence/
```
`--evidence` saves each raw API response (never the key) so you can show a real call.

### As an MCP server (stdio)
```json
{"mcpServers": {"spot-vs-perp": {"command": "python3", "args": ["-m", "spot_vs_perp.mcp_server"], "cwd": "/path/to/spot-vs-perp", "env": {"CMC_API_KEY": "..."}}}}
```
Tool: `spot_vs_perp(symbols: string[])` returns rows plus a summary, for example:
`SOL: CMC spot $71.64, Hyperliquid perp $71.99 (+50.0 bps), funding +0.0033% per 8h; perps trade above spot: leveraged longs are paying up.` (from the test fixture)

## Tests
```bash
pip install pytest && pytest -q
```
Tests use fixtures: a **synthetic** CMC response in the documented v2 shape, plus a trimmed real Hyperliquid snapshot. They need no key and no network.

## Data use
- CMC data is fetched with **your own key** and shown to **you**. This tool does not store, resell or forward it to any other service. (It is kept out of the operator's separate paid feed, cryptofeed402.)
- Attribution: *Data provided by CoinMarketCap.com.*
- Not financial advice.

## Where the API got in the way
_To fill in after real calls with a key (e.g. ticker collisions in `quotes/latest`, which return lists per symbol; the tool picks the highest market-cap entry)._

## License
MIT
