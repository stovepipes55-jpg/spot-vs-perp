import json, urllib.request, urllib.error

class HTTPError(Exception):
    def __init__(self, status, body):
        super().__init__(f"HTTP {status}: {body[:200]}"); self.status = status; self.body = body

def request(method, url, headers=None, body=None, timeout=20):
    data = json.dumps(body).encode() if body is not None else None
    h = {"User-Agent": "spot-vs-perp/0.1", "Accept": "application/json", **(headers or {})}
    if data is not None: h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise HTTPError(e.code, e.read().decode("utf-8", "replace"))
