import io, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pytest
from spot_vs_perp import cmc, core, perp, mcp_server, cli

FX = os.path.join(os.path.dirname(__file__), "fixtures")
CMC = json.load(open(os.path.join(FX, "cmc_quotes_latest.json")))
HL = json.load(open(os.path.join(FX, "hyperliquid_metaAndAssetCtxs.json")))
calls = []

def fake_transport(method, url, headers=None, body=None, **kw):
    calls.append({"method": method, "url": url, "headers": headers or {}, "body": body})
    if "coinmarketcap" in url: return CMC
    if "hyperliquid" in url: return HL
    raise AssertionError("unexpected URL " + url)

@pytest.fixture(autouse=True)
def key(monkeypatch):
    calls.clear(); monkeypatch.setenv("CMC_API_KEY", "test-key-not-real")

def test_missing_key(monkeypatch):
    monkeypatch.delenv("CMC_API_KEY")
    with pytest.raises(cmc.MissingKey): cmc.quotes(["BTC"], transport=fake_transport)

def test_key_sent_as_header_not_in_url():
    cmc.quotes(["btc", "eth"], transport=fake_transport)
    c = calls[0]
    assert c["headers"]["X-CMC_PRO_API_KEY"] == "test-key-not-real"
    assert "test-key" not in c["url"] and "symbol=BTC,ETH" in c["url"] and "/v2/cryptocurrency/quotes/latest" in c["url"]

def test_join_math_and_flags():
    out = core.spot_vs_perp(["BTC", "ETH", "SOL", "DOGE"], cmc_transport=fake_transport, perp_transport=fake_transport)
    rows = {r["symbol"]: r for r in out["rows"]}
    sol = rows["SOL"]
    assert sol["basis_bps"] == pytest.approx(50, abs=0.5) and "perp_premium" in sol["flags"]
    assert abs(rows["BTC"]["basis_bps"]) < 5 and "perp_premium" not in rows["BTC"]["flags"]
    assert rows["DOGE"]["perp"] is None              # not in the HL fixture
    assert len(out["summary"]) == 4 and "Not financial advice" in out["disclaimer"]

def test_cmc_data_never_sent_to_perp_or_cryptofeed402():
    core.spot_vs_perp(["BTC", "SOL"], cmc_transport=fake_transport, perp_transport=fake_transport)
    for c in calls:
        if "coinmarketcap" in c["url"]: continue
        assert "cryptofeed402" not in c["url"] or c["method"] == "GET"
        assert c["body"] in (None, {"type": "metaAndAssetCtxs"})   # no CMC values leave the tool

def test_mcp_list_and_call():
    r = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert r["result"]["tools"][0]["name"] == "spot_vs_perp"
    impl = lambda syms: core.spot_vs_perp(syms, cmc_transport=fake_transport, perp_transport=fake_transport)
    r = mcp_server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "spot_vs_perp", "arguments": {"symbols": ["sol"]}}}, impl=impl)
    assert r["result"]["isError"] is False and "basis_bps" in r["result"]["content"][0]["text"]

def test_mcp_missing_key_is_tool_error(monkeypatch):
    monkeypatch.delenv("CMC_API_KEY")
    r = mcp_server.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "spot_vs_perp", "arguments": {"symbols": ["BTC"]}}},
                          impl=lambda s: core.spot_vs_perp(s, cmc_transport=fake_transport, perp_transport=fake_transport))
    assert r["result"]["isError"] is True and "CMC_API_KEY" in r["result"]["content"][0]["text"]

def test_cli_evidence_never_contains_key(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.http, "request", fake_transport)
    assert cli.main(["BTC", "SOL", "--evidence", str(tmp_path)]) == 0
    files = list(tmp_path.iterdir()); assert files
    for f in files: assert "test-key-not-real" not in f.read_text()

def test_quote_age_reported_and_small_basis_called_noise():
    spot = {"BTC": {"price": 100.0, "last_updated": "2026-11-27T22:44:00.000Z"}}
    perps = {"BTC": {"mark": 100.03, "funding_8h": 0.0, "funding_1h": 0.0, "open_interest": 1.0}}
    from datetime import datetime
    now = datetime.fromisoformat("2026-11-27T22:45:30+00:00").timestamp()
    row = core.join(spot, perps, now=now)[0]
    assert row["cmc_quote_age_s"] == 90 and "within noise" in core.explain(row)
