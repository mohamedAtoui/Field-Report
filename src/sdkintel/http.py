"""HTTP with an on-disk cache, so re-runs during rule development are offline."""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import httpx

USER_AGENT = "sdkintel/0.1 (SDK usage analytics; +https://github.com/)"


class Http:
    def __init__(self, cache_dir: Path, frozen: bool = False, timeout: float = 30.0):
        self.dir = cache_dir / "http"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.frozen = frozen
        self.client = httpx.Client(
            timeout=timeout, follow_redirects=True, headers={"User-Agent": USER_AGENT}
        )

    def _key(self, url: str, params: dict | None) -> Path:
        raw = url + "?" + json.dumps(params or {}, sort_keys=True)
        return self.dir / (hashlib.sha256(raw.encode()).hexdigest()[:32] + ".json")

    def get(self, url: str, params: dict | None = None, retries: int = 3) -> dict | None:
        """Return {'status', 'text'} or None when unreachable. Never raises."""
        path = self._key(url, params)
        if path.exists():
            return json.loads(path.read_text())
        if self.frozen:
            return None
        last = None
        for attempt in range(retries):
            try:
                r = self.client.get(url, params=params)
                if r.status_code == 429 or 500 <= r.status_code < 600:
                    time.sleep(2 ** attempt)
                    last = f"HTTP {r.status_code}"
                    continue
                payload = {"status": r.status_code, "text": r.text, "url": str(r.url)}
                if r.status_code == 200:
                    path.write_text(json.dumps(payload))
                return payload
            except Exception as exc:
                last = str(exc)
                time.sleep(2 ** attempt)
        return {"status": 0, "text": "", "error": last or "unreachable"}

    def get_json(self, url: str, params: dict | None = None):
        res = self.get(url, params)
        if not res or res.get("status") != 200:
            return None
        try:
            return json.loads(res["text"])
        except json.JSONDecodeError:
            return None

    def download(self, url: str, dest: Path) -> bool:
        if dest.exists():
            return True
        if self.frozen:
            return False
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            with self.client.stream("GET", url) as r:
                if r.status_code != 200:
                    return False
                tmp = dest.with_suffix(dest.suffix + ".part")
                with open(tmp, "wb") as fh:
                    for chunk in r.iter_bytes():
                        fh.write(chunk)
                tmp.rename(dest)
            return True
        except Exception:
            return False
