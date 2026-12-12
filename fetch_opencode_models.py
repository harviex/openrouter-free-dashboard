#!/usr/bin/env python3
"""Fetch OpenCode free models for the daily merged report.

Authority: GET https://opencode.ai/inference/v1/models (no auth).
  - Public catalog, deprecated/private models are already excluded by OpenCode.
  - A model counts as "usable free" only when cost.text.input.price == 0 AND
    cost.text.output.price == 0.  The `:free` / `-free` name is NOT sufficient
    (e.g. `tidepool-alpha-free` is documented but absent from the API = retired).

Usage: GET https://opencode.ai/data/ rendered leaderboard cards (7-day view).
  Real token usage per model, parsed from the SSR'd HTML.

Output: data/opencode_models.json  (shape mirrors data/models.json)
"""
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone

REPO = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(REPO, "data", "opencode_models.json")
MODELS_API = "https://opencode.ai/inference/v1/models"
DATA_URL = "https://opencode.ai/data/"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"


def curl(url, timeout=60, retries=3):
    last = ""
    for attempt in range(retries):
        r = subprocess.run(
            ["curl", "-s", "-L", "--connect-timeout", "20", "--max-time", str(timeout),
             "-H", "User-Agent: " + UA, url],
            capture_output=True, text=True, timeout=timeout + 15,
        )
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout
        last = "rc=%s stderr=%s" % (r.returncode, r.stderr.strip())
        if attempt < retries - 1:
            time.sleep(2 * (attempt + 1))
    raise RuntimeError("curl failed for %s after %d tries: %s" % (url, retries, last))


def price(cost, path):
    try:
        return cost["text"][path]["price"]
    except (KeyError, TypeError):
        return None


def fetch_api_models():
    raw = curl(MODELS_API)
    payload = json.loads(raw)
    rows = payload.get("data", [])
    free = []
    for m in rows:
        mid = m.get("id", "")
        inp = price(m.get("cost", {}), "input")
        out = price(m.get("cost", {}), "output")
        # Free = both directions priced 0. Name suffix alone is not trusted.
        is_free = (inp == 0 and out == 0)
        named_free = mid.lower().endswith("-free") or mid.lower().endswith(":free")
        if not is_free and not named_free:
            continue
        if not is_free:
            # named free but priced >0 -> inconsistent, skip and flag
            print("  ⚠️ skip (name says free but priced): %s in=%s out=%s" % (mid, inp, out),
                  file=sys.stderr)
            continue
        limit = m.get("limit") or {}
        free.append({
            "id": mid,
            "name": m.get("name") or mid,
            "family": m.get("family", ""),
            "owned_by": m.get("owned_by", ""),
            "release_date": m.get("release_date", ""),
            "context_length": limit.get("context", 0),
            "capabilities": m.get("capabilities", {}),
            "source": "opencode",
            "usable": True,  # present in authoritative public API = usable
            "usage_volume": "0B",
            "usage_raw": 0.0,
        })
    return free, len(rows)


def fetch_usage():
    html = curl(DATA_URL)
    # SSR leaderboard cards: <strong>model-id</strong><span><!--$-->202T<!--/-->
    pat = re.compile(r"<strong>([^<]+)</strong><span><!--\$-->([\d.]+[TBMK])<!--\/-->")
    usage = {}
    for m in pat.finditer(html):
        name, val = m.group(1), m.group(2)
        if name not in usage:  # first occurrence = "7 Days" (active view)
            usage[name] = val
    return usage


def parse_tokens(v):
    mt = re.match(r"([\d.]+)\s*([TBMK])", str(v), re.I)
    if not mt:
        return 0.0
    mult = {"T": 1e12, "B": 1e9, "M": 1e6, "K": 1e3}.get(mt.group(2).upper(), 1)
    return float(mt.group(1)) * mult


def base_id(mid):
    return re.sub(r"-free$|:free$", "", mid)


def main():
    print("Fetching OpenCode free models from authoritative API ...")
    models, total_api = fetch_api_models()
    print("  API models: %d, usable free: %d" % (total_api, len(models)))

    print("Fetching usage leaderboard ...")
    usage = fetch_usage()
    print("  usage cards: %d" % len(usage))

    ukeys = {k: parse_tokens(v) for k, v in usage.items()}
    # Attach usage: match API id with -free stripped against leaderboard id.
    for m in models:
        key = base_id(m["id"])
        # leaderboard may use dots or dashes interchangeably for the same model
        candidates = [key, key.replace(".", "-"), key.replace("-", ".")]
        for c in candidates:
            if c in ukeys:
                tok = ukeys[c]
                m["usage_raw"] = tok
                m["usage_volume"] = usage[c]
                break

    out = {
        "last_updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "source": MODELS_API,
        "usage_source": DATA_URL,
        "criteria": "cost.text.input.price==0 AND cost.text.output.price==0 in public inference/v1/models (deprecated/private already excluded by OpenCode)",
        "models": models,
    }
    with open(OUT, "w") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
    print("✅ wrote %s (%d models)" % (OUT, len(models)))


if __name__ == "__main__":
    main()
