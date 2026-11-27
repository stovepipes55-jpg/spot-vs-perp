"""x402 pay-per-call path. No network, no real key, nothing paid. A throwaway key is generated in memory per test."""
import base64, copy, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pytest
from spot_vs_perp import cmc, core, cli, x402

FX = os.path.join(os.path.dirname(__file__), "fixtures")
REAL = json.load(open(os.path.join(FX, "cmc_x402_challenge_real.json")))
V3 = json.load(open(os.path.join(FX, "cmc_v3_quotes_synthetic.json")))
HL = json.load(open(os.path.join(FX, "hyperliquid_metaAndAssetCtxs.json")))
URL = "https://pro-api.coinmarketcap.com/x402/v3/cryptocurrency/quotes/latest?symbol=BTC,SOL&convert=USD"

@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for k in list(os.environ):
        if k.startswith("CMC_"): monkeypatch.delenv(k)

def hl(method, url, **kw):
    assert "hyperliquid" in url; return HL

def challenge_with(**changes):
    body = copy.deepcopy(REAL["body"])
    base = next(a for a in body["accepts"] if a["network"] == "eip155:8453")
    base.update(changes)
    body["accepts"] = [base]
    return {"payment-required": base64.b64encode(json.dumps(body).encode()).decode()}, body

def test_real_challenge_shape_is_parsed():
    pr = x402.decode_challenge(REAL["headers"])
    assert pr == REAL["body"] and pr["x402Version"] == 2 and len(pr["accepts"]) == 7
    req = x402.choose(pr, URL, x402.Policy())
    assert req["network"] == "eip155:8453" and req["asset"] == x402.USDC_BASE and req["amount"] == "10000"
    assert req["extra"]["assetTransferMethod"] == "eip3009" and (req["extra"]["name"], req["extra"]["version"]) == ("USD Coin", "2")

@pytest.mark.parametrize("change,why", [
    ({"network": "eip155:56"}, "network"), ({"asset": "0x036CbD53842c5426634e7929541eC2318f3dCF7e"}, "asset"),
    ({"payTo": "0x000000000000000000000000000000000000dEaD"}, "payTo"), ({"scheme": "upto"}, "scheme"),
    ({"extra": {"name": "USD Coin", "version": "2", "assetTransferMethod": "permit2-exact"}}, "transfer method"),
    ({"extra": {"name": "Fake USD", "version": "2", "assetTransferMethod": "eip3009"}}, "EIP-712 domain")])
def test_policy_refuses_other_chains_assets_payees(change, why):
    h, _ = challenge_with(**change)
    with pytest.raises(x402.PolicyRefused, match=why): x402.choose(x402.decode_challenge(h), URL, x402.Policy())

def test_per_call_and_session_caps():
    h, _ = challenge_with(amount="20000")                      # $0.02 > $0.01 default cap
    with pytest.raises(x402.PolicyRefused, match="per-call cap"): x402.choose(x402.decode_challenge(h), URL, x402.Policy())
    pol = x402.Policy(); pol.spent = 50000                     # $0.05 already authorised this session
    with pytest.raises(x402.PolicyRefused, match="session cap"): x402.choose(x402.decode_challenge(REAL["headers"]), URL, pol)

def test_resource_must_match_request():
    with pytest.raises(x402.PolicyRefused, match="does not match"):
        x402.choose(x402.decode_challenge(REAL["headers"]), "https://pro-api.coinmarketcap.com/x402/v3/other", x402.Policy())

def test_only_cmc_host_and_get(monkeypatch):
    with pytest.raises(x402.PolicyRefused): x402.http_get("https://evil.example/x402/v3/cryptocurrency/quotes/latest")
    with pytest.raises(x402.PolicyRefused): x402.http_get("http://pro-api.coinmarketcap.com/x")

def test_dry_run_is_default_and_never_signs():
    class Boom(x402.Signer):
        address = "0x" + "1" * 40
        def sign_typed_data(self, td): raise AssertionError("signed in dry-run")
    get = x402.MockServer(REAL, V3)
    with pytest.raises(x402.DryRun) as e: x402.paid_get(URL, signer=Boom(), get=get)
    assert e.value.plan["would_pay_usdc"] == 0.01 and e.value.plan["signed"] is False
    assert get.seen == [{"url": URL, "paid": False}]

def test_live_needs_explicit_allow(monkeypatch):
    monkeypatch.setenv("CMC_X402_MODE", "live")
    with pytest.raises(x402.PolicyRefused, match="CMC_X402_ALLOW_PAY"): x402.paid_get(URL, get=x402.MockServer(REAL, V3))
    monkeypatch.setenv("CMC_X402_ALLOW_PAY", "yes")
    with pytest.raises(x402.X402Error, match="CMC_X402_PAYER_KEY is not set"): x402.paid_get(URL, get=x402.MockServer(REAL, V3))
    with pytest.raises(x402.PolicyRefused, match="mock signer"): x402.paid_get(URL, signer=x402.MockSigner(), get=x402.MockServer(REAL, V3))

def test_mock_mode_end_to_end_through_the_tool(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("CMC_MODE", "x402"); monkeypatch.setenv("CMC_X402_MODE", "mock")
    out = core.spot_vs_perp(["BTC", "SOL"], perp_transport=hl)
    rows = {r["symbol"]: r for r in out["rows"]}
    assert rows["SOL"]["cmc_spot_usd"] == 71.64                 # the real SOL beats the low-cap ticker clash
    assert out["x402_receipt"]["paid"] and out["x402_receipt"]["amount_usdc"] == 0.01
    assert out["mock"] and all(l.startswith("[mock mode") for l in out["summary"])
    assert "x402" in out["sources"]["spot"] and out["sources"]["attribution"] == "Data provided by CoinMarketCap.com"
    monkeypatch.setattr(cli.http, "request", lambda m, u, **kw: hl(m, u, **kw))
    assert cli.main(["BTC", "SOL", "--evidence", str(tmp_path)]) == 0
    ev = (tmp_path / "x402_events.jsonl").read_text()
    assert "x402_challenge" in ev and "x402_result" in ev and "signature" not in ev

def test_session_cap_stops_repeated_calls(monkeypatch):
    monkeypatch.setenv("CMC_X402_MODE", "mock")
    pol, get = x402.Policy(), x402.MockServer(REAL, V3)
    for _ in range(5): x402.paid_get(URL, policy=pol, get=get)
    with pytest.raises(x402.PolicyRefused, match="session cap"): x402.paid_get(URL, policy=pol, get=get)
    assert pol.spent == 50000

def test_real_eip3009_signature_recovers_and_matches_official_x402_hash(monkeypatch, capsys):
    eth_account = pytest.importorskip("eth_account")
    acct = eth_account.Account.create()                         # throwaway, in memory only
    monkeypatch.setenv("CMC_X402_PAYER_KEY", acct.key.hex())
    s = x402.EnvKeySigner()
    assert s.address == acct.address and "redacted" in repr(s) and acct.key.hex() not in repr(s)
    req = x402.choose(x402.decode_challenge(REAL["headers"]), URL, x402.Policy())
    auth, td = x402.typed_data(req, s.address, now=1_800_000_000, nonce="0x" + "ab" * 32)
    sig = s.sign_typed_data(td)
    assert len(sig) == 132
    from eth_account.messages import encode_typed_data
    assert eth_account.Account.recover_message(encode_typed_data(full_message=td), signature=sig) == acct.address
    off = pytest.importorskip("x402.mechanisms.evm.eip712")    # official x402 SDK, if installed: same digest
    from x402.mechanisms.evm.types import ExactEIP3009Authorization
    a = ExactEIP3009Authorization(from_address=auth["from"], to=auth["to"], value=auth["value"], valid_after=auth["validAfter"],
                                  valid_before=auth["validBefore"], nonce=auth["nonce"])
    digest = off.hash_eip3009_authorization(a, 8453, x402.USDC_BASE, "USD Coin", "2")
    assert eth_account.Account._recover_hash(digest, signature=sig) == acct.address
    payload = json.loads(base64.b64decode(x402.payment_header(x402.decode_challenge(REAL["headers"]), req, auth, sig)))
    assert payload["x402Version"] == 2 and payload["accepted"] == req and payload["payload"]["authorization"]["to"] == x402.CMC_PAYTO
    assert acct.key.hex() not in capsys.readouterr().out

def test_bad_key_error_never_echoes_value(monkeypatch):
    pytest.importorskip("eth_account")
    monkeypatch.setenv("CMC_X402_PAYER_KEY", "not-a-key-SECRETVALUE")
    with pytest.raises(x402.X402Error) as e: x402.EnvKeySigner()
    assert "SECRETVALUE" not in str(e.value) and e.value.__cause__ is None

def test_dotenv_cannot_supply_payer_key_or_pay_switch(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("CMC_MODE=x402\nCMC_X402_PAYER_KEY=0xabc\nCMC_X402_ALLOW_PAY=yes\n")
    monkeypatch.chdir(tmp_path); cmc._dotenv()
    assert os.environ.get("CMC_MODE") == "x402"
    assert "CMC_X402_PAYER_KEY" not in os.environ and "CMC_X402_ALLOW_PAY" not in os.environ
