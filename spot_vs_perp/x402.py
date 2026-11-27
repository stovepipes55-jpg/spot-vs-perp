"""Optional pay-per-call path for CoinMarketCap's x402 endpoints (x402 v2, scheme "exact", EIP-3009 USDC on Base).

Flow: GET the endpoint -> HTTP 402 with a base64 PAYMENT-REQUIRED header -> validate it against a strict local
policy -> sign a USDC transferWithAuthorization (EIP-712) through a Signer -> resend with PAYMENT-SIGNATURE.

Safety, enforced in code:
  * Modes (CMC_X402_MODE): "dry-run" (default: real unpaid GET, validate, report what would be paid, sign nothing),
    "mock" (local fake 402 server, fake signer, no network, no key), "live" (needs CMC_X402_ALLOW_PAY=yes AND a payer key).
  * Only Base (eip155:8453), only native USDC 0x8335...2913 with EIP-712 domain "USD Coin" v2, only scheme exact /
    eip3009, only the pinned payTo, only pro-api.coinmarketcap.com, only GET.
  * Caps: CMC_X402_MAX_USD_CALL (default 0.01) and CMC_X402_MAX_USD_SESSION (default 0.05), checked before signing.
  * The payer key is read from the CMC_X402_PAYER_KEY environment variable by EnvKeySigner only, held in memory,
    never printed, never written to evidence, never put in an exception message. Signatures are not logged either.
"""
import base64, json, os, secrets, time, urllib.parse, urllib.request, urllib.error

HOST = "pro-api.coinmarketcap.com"
NETWORK = "eip155:8453"; CHAIN_ID = 8453
USDC_BASE = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
USDC_DOMAIN = ("USD Coin", "2")
CMC_PAYTO = "0x3C5f3a6cE224BB89D72f5EB4232ecC27F67B3eeA"     # observed in CMC's real 402 (tests/fixtures/cmc_x402_challenge_real.json)
QUOTES_PATH = "/x402/v3/cryptocurrency/quotes/latest"
USDC_UNITS = 10 ** 6
AUTH_TYPES = {
    "EIP712Domain": [{"name": "name", "type": "string"}, {"name": "version", "type": "string"},
                     {"name": "chainId", "type": "uint256"}, {"name": "verifyingContract", "type": "address"}],
    "TransferWithAuthorization": [{"name": "from", "type": "address"}, {"name": "to", "type": "address"},
                                  {"name": "value", "type": "uint256"}, {"name": "validAfter", "type": "uint256"},
                                  {"name": "validBefore", "type": "uint256"}, {"name": "nonce", "type": "bytes32"}]}

class X402Error(RuntimeError): pass
class PolicyRefused(X402Error): pass
class DryRun(X402Error):
    def __init__(self, plan): super().__init__("dry-run: payment not signed or sent"); self.plan = plan

def _is_addr(a): return isinstance(a, str) and len(a) == 42 and a[:2] == "0x" and all(c in "0123456789abcdefABCDEF" for c in a[2:])
def _eq(a, b): return isinstance(a, str) and a.lower() == b.lower()
def mode(): return os.environ.get("CMC_X402_MODE", "dry-run").strip().lower()

class Policy:
    def __init__(self, max_usd_call=None, max_usd_session=None, pay_to=None):
        self.max_call = round(float(max_usd_call if max_usd_call is not None else os.environ.get("CMC_X402_MAX_USD_CALL", "0.01")) * USDC_UNITS)
        self.max_session = round(float(max_usd_session if max_usd_session is not None else os.environ.get("CMC_X402_MAX_USD_SESSION", "0.05")) * USDC_UNITS)
        self.pay_to = pay_to or os.environ.get("CMC_X402_PAYTO", CMC_PAYTO)
        self.spent = 0           # USDC base units authorised in this process (counted when signed, settled or not)

def decode_challenge(headers, body=None):
    """Return the PaymentRequired object from the base64 PAYMENT-REQUIRED header (header names are case-insensitive)."""
    h = {k.lower(): v for k, v in (headers or {}).items()}
    raw = h.get("payment-required")
    if not raw: raise X402Error("402 without a PAYMENT-REQUIRED header")
    try: pr = json.loads(base64.b64decode(raw + "=" * (-len(raw) % 4)))
    except ValueError: raise X402Error("PAYMENT-REQUIRED header is not base64 JSON")
    if not isinstance(pr, dict) or pr.get("x402Version") != 2: raise X402Error("unsupported x402 version (want 2)")
    if not isinstance(pr.get("accepts"), list): raise X402Error("challenge has no accepts list")
    return pr

def choose(pr, url, policy):
    """Pick the one requirement our policy allows, or refuse. Never trusts the server's choice of chain/asset/payee."""
    want = urllib.parse.urlsplit(url)
    res = urllib.parse.urlsplit((pr.get("resource") or {}).get("url", ""))
    if res.scheme != "https" or res.hostname != HOST or res.path != want.path:
        raise PolicyRefused(f"challenge resource {res.geturl()!r} does not match the requested endpoint")
    reasons = []
    for r in pr["accepts"]:
        ex = r.get("extra") or {}
        why = (r.get("scheme") != "exact" and "scheme") or (r.get("network") != NETWORK and "network") \
            or (not _eq(r.get("asset"), USDC_BASE) and "asset") \
            or (ex.get("assetTransferMethod", "eip3009") != "eip3009" and "transfer method") \
            or ((ex.get("name"), ex.get("version")) != USDC_DOMAIN and "EIP-712 domain") \
            or (not _is_addr(r.get("payTo")) and "payTo malformed") or (not _eq(r.get("payTo"), policy.pay_to) and "payTo not pinned") \
            or (not str(r.get("amount", "")).isdigit() and "amount malformed") \
            or (not 0 < int(r.get("maxTimeoutSeconds") or 0) <= 600 and "timeout")
        if why: reasons.append(why); continue
        amt = int(r["amount"])
        if amt <= 0 or amt > policy.max_call:
            raise PolicyRefused(f"price {amt / USDC_UNITS:.6f} USDC is above the per-call cap {policy.max_call / USDC_UNITS:.6f}")
        if policy.spent + amt > policy.max_session:
            raise PolicyRefused(f"session cap {policy.max_session / USDC_UNITS:.2f} USDC would be exceeded")
        return r
    raise PolicyRefused("no acceptable payment option (need exact/EIP-3009 USDC on Base to the pinned payTo); rejected: " + ", ".join(sorted(set(reasons))))

def typed_data(req, payer, now=None, nonce=None):
    now = int(now if now is not None else time.time())
    auth = {"from": payer, "to": req["payTo"], "value": str(int(req["amount"])), "validAfter": "0",
            "validBefore": str(now + int(req["maxTimeoutSeconds"])), "nonce": nonce or "0x" + secrets.token_hex(32)}
    name, version = USDC_DOMAIN
    td = {"types": AUTH_TYPES, "primaryType": "TransferWithAuthorization",
          "domain": {"name": name, "version": version, "chainId": CHAIN_ID, "verifyingContract": req["asset"]},
          "message": {**auth, "value": int(auth["value"]), "validAfter": 0, "validBefore": int(auth["validBefore"]),
                      "nonce": bytes.fromhex(auth["nonce"][2:])}}
    return auth, td

def payment_header(pr, req, auth, signature):
    payload = {"x402Version": 2, "resource": pr.get("resource"), "accepted": req,
               "payload": {"signature": signature, "authorization": auth}}
    return base64.b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode()

# ---- signers -----------------------------------------------------------------------------------------------
class Signer:
    """Interface: .address (0x...) and .sign_typed_data(full_typed_data) -> 0x-hex 65-byte signature."""
    address = None
    def sign_typed_data(self, td): raise NotImplementedError

class MockSigner(Signer):
    """No key at all. Produces an obviously fake signature; only the local mock server accepts it."""
    address = "0x000000000000000000000000000000000000a11c"
    def sign_typed_data(self, td): return "0x" + "11" * 65

class EnvKeySigner(Signer):
    """Signs locally on this machine with the key in CMC_X402_PAYER_KEY (needs `pip install eth-account`).
    The key never leaves process memory: not logged, not in repr, not in errors."""
    ENV = "CMC_X402_PAYER_KEY"
    def __init__(self):
        k = os.environ.get(self.ENV, "").strip()
        if not k: raise X402Error(f"{self.ENV} is not set (live x402 mode needs a dedicated payer key on this machine)")
        try: from eth_account import Account
        except ImportError: raise X402Error("live x402 signing needs: pip install eth-account") from None
        try: self._acct = Account.from_key(k)
        except Exception: raise X402Error(f"{self.ENV} is not a valid private key") from None   # never echo the value
        del k
        self.address = self._acct.address
    def sign_typed_data(self, td):
        return "0x" + self._acct.sign_typed_data(full_message=td).signature.hex().removeprefix("0x")
    def __repr__(self): return f"EnvKeySigner(address={self.address}, key=<redacted>)"

# ---- transport ---------------------------------------------------------------------------------------------
def http_get(url, headers=None, timeout=20):
    """GET only, to pro-api.coinmarketcap.com only. Returns (status, headers, body_bytes); no redirects followed."""
    u = urllib.parse.urlsplit(url)
    if u.scheme != "https" or u.hostname != HOST: raise PolicyRefused(f"x402 calls are limited to https://{HOST}")
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k): return None
    req = urllib.request.Request(url, headers={"User-Agent": "spot-vs-perp/0.2", "Accept": "application/json", **(headers or {})}, method="GET")
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=timeout) as r: return r.status, dict(r.headers), r.read(2_000_000)
    except urllib.error.HTTPError as e: return e.code, dict(e.headers), e.read(2_000_000)

class MockServer:
    """Local stand-in for CMC's x402 endpoint: answers the real captured 402, then a synthetic 200 when a
    well-formed PAYMENT-SIGNATURE for exactly the challenged terms arrives. No network."""
    def __init__(self, challenge_fixture, data_fixture):
        self.challenge, self.data, self.seen = challenge_fixture, data_fixture, []
    def __call__(self, url, headers=None, timeout=20):
        u = urllib.parse.urlsplit(url)
        if u.hostname != HOST: raise PolicyRefused("mock only serves " + HOST)
        sig = {k.lower(): v for k, v in (headers or {}).items()}.get("payment-signature")
        self.seen.append({"url": url, "paid": bool(sig)})
        if not sig: return 402, dict(self.challenge["headers"]), json.dumps(self.challenge["body"]).encode()
        p = json.loads(base64.b64decode(sig)); a = p["payload"]["authorization"]; acc = p["accepted"]
        ok = (p["x402Version"] == 2 and acc in self.challenge["body"]["accepts"] and a["to"] == acc["payTo"]
              and a["value"] == acc["amount"] and int(a["validBefore"]) > time.time() and len(p["payload"]["signature"]) == 132)
        if not ok: return 402, dict(self.challenge["headers"]), b'{"error":"invalid payment"}'
        settle = base64.b64encode(json.dumps({"success": True, "transaction": "0xmock", "network": NETWORK, "payer": a["from"]}).encode()).decode()
        return 200, {"PAYMENT-RESPONSE": settle, "content-type": "application/json"}, json.dumps(self.data).encode()

# ---- client ------------------------------------------------------------------------------------------------
def paid_get(url, signer=None, policy=None, get=http_get, log=None):
    """GET url; on 402, validate and (unless dry-run) pay once and retry. Returns (json_body, receipt)."""
    policy = policy or Policy(); log = log or (lambda *a, **k: None); m = mode()
    st, hd, body = get(url)
    if st != 402:
        if st != 200: raise X402Error(f"HTTP {st}: {body[:200]!r}")
        return json.loads(body), {"paid": False}
    pr = decode_challenge(hd, body)
    req = choose(pr, url, policy)
    log("x402_challenge", resource=pr["resource"]["url"], network=req["network"], asset=req["asset"], payTo=req["payTo"],
        amount_usdc=int(req["amount"]) / USDC_UNITS, options_offered=len(pr["accepts"]))
    if m == "dry-run":                                   # default: never signs, whatever signer is passed
        raise DryRun({"would_pay_usdc": int(req["amount"]) / USDC_UNITS, "network": req["network"], "asset": req["asset"],
                      "payTo": req["payTo"], "valid_for_s": int(req["maxTimeoutSeconds"]), "signed": False})
    if m == "live" and os.environ.get("CMC_X402_ALLOW_PAY", "").strip().lower() != "yes":
        raise PolicyRefused("live payments need CMC_X402_ALLOW_PAY=yes (set only after the owner approves funding)")
    if m not in ("dry-run", "mock", "live"): raise PolicyRefused(f"unknown CMC_X402_MODE {m!r}")
    signer = signer or (MockSigner() if m == "mock" else EnvKeySigner())
    if m == "live" and isinstance(signer, MockSigner): raise PolicyRefused("the mock signer cannot be used in live mode")
    auth, td = typed_data(req, signer.address)
    policy.spent += int(req["amount"])                  # counted before sending: a signed authorisation is money at risk
    sig = signer.sign_typed_data(td)
    st, hd, body = get(url, headers={"PAYMENT-SIGNATURE": payment_header(pr, req, auth, sig)})
    h = {k.lower(): v for k, v in hd.items()}
    receipt = {"paid": st == 200, "amount_usdc": int(req["amount"]) / USDC_UNITS, "payer": signer.address, "payTo": req["payTo"],
               "network": req["network"], "session_spent_usdc": policy.spent / USDC_UNITS}
    if h.get("payment-response"):
        try: receipt["settlement"] = json.loads(base64.b64decode(h["payment-response"]))
        except ValueError: receipt["settlement"] = "unparseable"
    log("x402_result", **{k: v for k, v in receipt.items()})
    if st != 200: raise X402Error(f"payment not accepted: HTTP {st}: {body[:200]!r}")
    return json.loads(body), receipt
