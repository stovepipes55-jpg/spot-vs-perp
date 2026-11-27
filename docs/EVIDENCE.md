# Evidence of real calls (Nov 27, 2026)

Made from the operator's box with a Basic-plan CMC key. The key came from the environment and was sent only as the `X-CMC_PRO_API_KEY` header. It is not in any file, which `run-key-evidence.sh` checks with grep. Raw responses stay local in `evidence/` (git-ignored) and are not redistributed. Only request lines, status blocks and the tool's own output are reproduced here.

Times are UTC (Pacific = UTC−8).

## `GET https://pro-api.coinmarketcap.com/v2/cryptocurrency/quotes/latest?symbol=BTC,ETH,SOL,HYPE,DOGE&convert=USD&aux=cmc_rank`

```json
{"timestamp": "2026-11-27T22:46:54.768Z", "error_code": 0, "error_message": null, "elapsed": 6, "credit_count": 1, "notice": null}
```
Assets returned per ticker: {"BTC": 14, "ETH": 6, "SOL": 8, "DOGE": 23, "HYPE": 5}. Size: 44 KB.

## `GET https://pro-api.coinmarketcap.com/v2/cryptocurrency/quotes/latest?symbol=BTC,ETH,SOL,HYPE,DOGE&convert=USD`

```json
{"timestamp": "2026-11-27T22:45:36.675Z", "error_code": 0, "error_message": null, "elapsed": 41, "credit_count": 1, "notice": null}
```
Assets returned per ticker: {"BTC": 14, "ETH": 6, "SOL": 8, "DOGE": 23, "HYPE": 5}. Size: 80 KB.

## Tool output (key mode, 22:46:54 UTC)

```
BTC: CMC spot $59,699.88, Hyperliquid perp $59,749.00 (+8.2 bps), funding +0.0048% per 8h.
ETH: CMC spot $1,656.00, Hyperliquid perp $1,657.70 (+10.2 bps), funding +0.0064% per 8h.
SOL: CMC spot $71.50, Hyperliquid perp $71.55 (+7.7 bps), funding -0.0067% per 8h.
DOGE: CMC spot $0.057367, Hyperliquid perp $0.0574 (+5.8 bps), funding -0.0038% per 8h.
HYPE: CMC spot $63.60, Hyperliquid perp $63.61 (+2.3 bps), funding +0.0002% per 8h.
Data provided by CoinMarketCap.com. Not financial advice. CMC data is shown to you under your own CMC API key and is not redistributed.
```

Also run: `GET /v1/cryptocurrency/listings/latest?limit=20` (1 credit). It returned BTC, ETH, USDT, BNB, USDC, XRP, SOL, TRX, HYPE, ZEC, DOGE, LEO, XMR, LINK, ADA, USDe, XLM, DAI, BCH and NEAR. `GET /v1/key/info` (free) showed a 15,000-credit monthly limit and 50 calls per minute.

## x402 (unpaid GET only, nothing signed)

`GET /x402/v3/cryptocurrency/quotes/latest?id=1` returned HTTP 402 with a base64 `payment-required` header (x402 v2) offering 7 options. The only Base one: `exact`, `eip155:8453`, USDC `0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913`, `eip3009`, amount `10000` ($0.01), 30 s. Full capture: `tests/fixtures/cmc_x402_challenge_real.json`. Live payment is untested with real funds.
