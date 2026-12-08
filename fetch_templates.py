#!/usr/bin/env python3
"""Fetch raw n8n workflow JSONs listed in manifest.json into raw/."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
import urllib.request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MANIFEST_PATH = os.path.join(BASE_DIR, "manifest.json")
RAW_DIR = os.path.join(BASE_DIR, "raw")
API_URL = "https://api.n8n.io/api/templates/workflows/{id}"


def fetch_template(item: dict, refresh: bool = False) -> tuple[int, str]:
    """Download a single template JSON if not already cached (or when refresh=True)."""
    wid = item["id"]
    out_path = os.path.join(RAW_DIR, f"{wid}.json")
    if not refresh and os.path.exists(out_path) and os.path.getsize(out_path) > 0:
        return wid, "cached"

    url = API_URL.format(id=wid)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = resp.read()
    with open(out_path, "wb") as f:
        f.write(data)
    return wid, "downloaded"


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch raw n8n workflow JSONs listed in manifest.json.")
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Re-download cached JSONs so git diff can show upstream template changes.",
    )
    args = parser.parse_args()

    with open(MANIFEST_PATH, encoding="utf-8") as f:
        manifest = json.load(f)

    os.makedirs(RAW_DIR, exist_ok=True)
    ok, fail = 0, 0
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(fetch_template, item, args.refresh) for item in manifest]
        for fut in as_completed(futures):
            try:
                fut.result()
                ok += 1
            except Exception as exc:
                print(f"Error: {exc}")
                fail += 1

    print(f"Done: ok={ok}, fail={fail} (total={len(manifest)})")


if __name__ == "__main__":
    main()
