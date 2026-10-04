"""Immutable price snapshots.

A snapshot is a folder holding the raw, unmodified source responses plus a manifest:

    data/bt/snapshots/<id>/
        manifest.json            per-symbol status, sha256, size, fetch time
        raw/<SYM>.json.gz        Yahoo chart response, byte-for-byte
        universe/...             point-in-time membership sources used by this snapshot

Raw responses are kept (not parsed CSVs) so a parser bug can be fixed and re-run
without re-downloading, and so any number can be traced back to its source bytes.
The snapshot fingerprint is a hash over the manifest's per-file hashes; results carry
it so a run can always be matched to the exact data it saw.
"""
import gzip, hashlib, json, os, threading, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "data" / "bt" / "snapshots"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124 Safari/537.36")
HOSTS = ("query1.finance.yahoo.com", "query2.finance.yahoo.com")
START_TS = int(datetime(1989, 1, 1, tzinfo=timezone.utc).timestamp())   # warm-up before 1990

SP500_HISTORY_URL = ("https://raw.githubusercontent.com/fja05680/sp500/master/"
                     "S%26P%20500%20Historical%20Components%20%26%20Changes%20(Updated).csv")
LISTING_URLS = {
    "nasdaq": "https://raw.githubusercontent.com/rreichel3/US-Stock-Symbols/main/nasdaq/nasdaq_full_tickers.json",
    "nyse": "https://raw.githubusercontent.com/rreichel3/US-Stock-Symbols/main/nyse/nyse_full_tickers.json",
}
BENCHMARKS = ("^GSPC", "^SP500TR", "SPY")   # calendar, pre-1993 benchmark, benchmark

def yahoo_symbol(sym):
    return sym.replace(".", "-")

def _http(url, timeout=40):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

class Snapshot:
    def __init__(self, snap_id=None, root=ROOT):
        root = Path(root)
        if snap_id in (None, "latest"):
            ids = sorted(p.name for p in root.glob("*") if (p / "manifest.json").exists()) if root.exists() else []
            if not ids:
                raise FileNotFoundError(f"no snapshot under {root} — run: python -m bt fetch")
            snap_id = ids[-1]
        self.id = snap_id
        self.dir = root / snap_id
        self.raw = self.dir / "raw"
        self.manifest_path = self.dir / "manifest.json"
        self._lock = threading.Lock()
        self.manifest = (json.loads(self.manifest_path.read_text(encoding="utf-8"))
                         if self.manifest_path.exists() else
                         {"id": snap_id, "source": "yahoo-chart-v8", "created": _now(), "symbols": {}})

    @classmethod
    def create(cls, snap_id=None, root=ROOT):
        """Open (or start) a snapshot for writing; resuming an unfinished one is safe."""
        snap_id = snap_id or date.today().isoformat()
        d = Path(root) / snap_id
        (d / "raw").mkdir(parents=True, exist_ok=True)
        (d / "universe").mkdir(exist_ok=True)
        s = cls(snap_id, root)
        s.save()
        return s

    # ---------- manifest ----------
    def save(self):
        with self._lock:
            tmp = self.manifest_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.manifest, indent=1, sort_keys=True), encoding="utf-8")
            os.replace(tmp, self.manifest_path)

    def fingerprint(self):
        """sha256 over every stored file's hash, in symbol order."""
        h = hashlib.sha256()
        for sym, m in sorted(self.manifest["symbols"].items()):
            h.update(f'{sym}:{m.get("status")}:{m.get("sha256", "")}\n'.encode())
        for p in sorted((self.dir / "universe").glob("*")):
            h.update(f"{p.name}:{_sha256(p.read_bytes())}\n".encode())
        return h.hexdigest()[:16]

    def status(self, sym):
        return self.manifest["symbols"].get(sym, {}).get("status")

    def symbols(self, status="ok"):
        return sorted(s for s, m in self.manifest["symbols"].items() if m.get("status") == status)

    # ---------- fetching ----------
    def fetch_one(self, sym):
        """Download full daily history for one symbol. 404 -> status 'missing'."""
        ys = yahoo_symbol(sym)
        end = int(time.time())
        last = None
        for attempt in range(4):
            host = HOSTS[attempt % 2]
            url = (f"https://{host}/v8/finance/chart/{urllib.request.quote(ys)}?period1={START_TS}"
                   f"&period2={end}&interval=1d&events=div%2Csplits&includeAdjustedClose=true")
            try:
                raw = _http(url)
                j = json.loads(raw)
                if not j.get("chart", {}).get("result"):
                    raise ValueError(f"empty result: {j.get('chart', {}).get('error')}")
                path = self.raw / f"{sym}.json.gz"
                path.write_bytes(gzip.compress(raw, mtime=0))
                return sym, {"status": "ok", "sha256": _sha256(raw), "bytes": len(raw), "fetched": _now()}
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return sym, {"status": "missing", "fetched": _now()}
                last = e
                time.sleep(2 ** attempt)
            except Exception as e:          # network hiccup, throttling, malformed JSON
                last = e
                time.sleep(2 ** attempt)
        return sym, {"status": "error", "error": repr(last)[:200], "fetched": _now()}

    def fetch(self, symbols, workers=8, refetch=False, log_every=100):
        todo = [s for s in symbols if refetch or self.status(s) not in ("ok", "missing")]
        done = 0
        print(f"snapshot {self.id}: fetching {len(todo)} of {len(symbols)} symbols ({workers} workers)", flush=True)
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(self.fetch_one, s) for s in todo]
            for f in as_completed(futs):
                sym, meta = f.result()
                with self._lock:
                    self.manifest["symbols"][sym] = meta
                done += 1
                if done % log_every == 0 or done == len(todo):
                    self.save()
                    st = [m["status"] for m in self.manifest["symbols"].values()]
                    print(f"  {done}/{len(todo)}  ok={st.count('ok')} missing={st.count('missing')} "
                          f"error={st.count('error')}", flush=True)
        self.save()

    def fetch_universe_sources(self):
        u = self.dir / "universe"
        (u / "sp500_history.csv").write_bytes(_http(SP500_HISTORY_URL))
        for name, url in LISTING_URLS.items():
            (u / f"listing_{name}.json").write_bytes(_http(url))
        self.manifest["universe_fetched"] = _now()
        self.save()

    # ---------- reading ----------
    def read_raw(self, sym):
        """Raw chart JSON for sym, after verifying it still matches the manifest hash."""
        meta = self.manifest["symbols"].get(sym)
        if not meta or meta.get("status") != "ok":
            return None
        raw = gzip.decompress((self.raw / f"{sym}.json.gz").read_bytes())
        if _sha256(raw) != meta["sha256"]:
            raise ValueError(f"{sym}: stored file does not match manifest hash — snapshot corrupted")
        return json.loads(raw)

def _sha256(b):
    return hashlib.sha256(b).hexdigest()

def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
