#!/usr/bin/env python3
"""card-stock-api: API-based stock checker for card-skill (drop-in replacement for card-stock check).

    python3 stock_api.py check                    # every item in cards/watch.json, API calls
    python3 stock_api.py check --force            # ignore min_minutes_between_checks
    python3 stock_api.py show                     # last results, no network
    python3 stock_api.py add --drop ID --store NAME --url URL [--max-price N]
    python3 stock_api.py parse page.html --url URL   # read saved page (tests)

Every command takes --dir (data folder, default cards) and --json.
Writes identical cards/stock.json schema as card-stock so downstream skills work unchanged.
"""

import argparse
import datetime
import json
import os
import sys
import time

from clients import get_client
from state import StateDB
from filters import triple_filter
from notifier import DiscordNotifier
from utils import read_json, write_json, now_iso, normalize_status, DEFAULT_STORES, PAUSE, StockAPIError


def check_item(item, state_db, notifier, force=False):
    """Check one item via its store's API client."""
    url = item["url"]
    store = item["store"].lower()
    drop_id = item.get("drop_id", "")
    name = item.get("name", "")
    max_price = item.get("max_price")
    
    client = get_client(store)
    if not client:
        return {
            "url": url, "store": store, "name": name, "drop_id": drop_id,
            "status": "unknown", "price": None, "checked_at": now_iso(),
            "http": 0, "via": "no_client", "availability": None,
            "note": f"No API client for store: {store}"
        }
    
    # Rate limiting
    last_check = state_db.get_last_check(url)
    min_minutes = DEFAULT_STORES["min_minutes_between_checks"]
    if not force and last_check:
        elapsed = (datetime.datetime.now(datetime.timezone.utc) - last_check).total_seconds() / 60
        if elapsed < min_minutes:
            return {
                "url": url, "store": store, "name": name, "drop_id": drop_id,
                "status": "unknown", "price": None, "checked_at": now_iso(),
                "http": 0, "via": "rate_limited", "availability": None,
                "note": f"Checked {elapsed:.1f} min ago (min {min_minutes})"
            }
    
    # Fetch via client
    try:
        raw_data, http_code = client.fetch(item)
    except StockAPIError as e:
        return {
            "url": url, "store": store, "name": name, "drop_id": drop_id,
            "status": "unknown", "price": None, "checked_at": now_iso(),
            "http": 0, "via": "error", "availability": None,
            "note": str(e)
        }
    
    # Parse response
    status, price, availability = client.parse(raw_data, item)
    status = normalize_status(status, store)
    
    # Triple filter
    filtered = triple_filter(raw_data, item, store)
    if filtered["reject"]:
        status = "out_of_stock"
        note = filtered["reason"]
    else:
        note = ""
    
    # State flip detection
    last_status = state_db.get_last_status(url)
    is_flip = last_status and last_status != status
    flip_type = f"{last_status}->{status}" if is_flip else None
    
    # Update state
    state_db.update(url, status, price, http_code, raw_data, store)
    
    # Notify on flip (out -> in)
    if is_flip and last_status == "out_of_stock" and status == "in_stock":
        notifier.notify(item, status, price, url)
    
    return {
        "url": url, "store": store, "name": name, "drop_id": drop_id,
        "status": status, "price": price, "checked_at": now_iso(),
        "http": http_code, "via": f"api_{store}", "availability": availability,
        "note": note, "flip": flip_type
    }


def cmd_check(a):
    state_db = StateDB(os.path.join(a.dir, "stock_state.sqlite"))
    notifier = DiscordNotifier(os.path.join(a.dir, "config.json"))
    
    watch = read_json(os.path.join(a.dir, "watch.json"), {"items": []})
    items = watch.get("items", [])
    
    if not items:
        print("No items in watch.json. Add with 'stock_api.py add ...'")
        return 0
    
    results = []
    for i, item in enumerate(items):
        if i > 0:
            time.sleep(PAUSE)
        result = check_item(item, state_db, notifier, force=a.force)
        results.append(result)
        if a.json:
            print(json.dumps(result, ensure_ascii=False))
        else:
            status = result["status"]
            price_str = f" ${result['price']:.2f}" if result["price"] else ""
            flip_str = f" [{result['flip']}]" if result.get("flip") else ""
            print(f"  {result['store']:12} {status:12}{price_str}{flip_str}  {result['name'][:60]}")
    
    stock_path = os.path.join(a.dir, "stock.json")
    previous = read_json(stock_path, {"checked": None, "results": []})
    write_json(stock_path, {"checked": now_iso(), "results": results})
    
    if not a.json:
        print(f"\nWrote {len(results)} results to {stock_path}")
    return 0


def cmd_show(a):
    stock = read_json(os.path.join(a.dir, "stock.json"), {"checked": None, "results": []})
    if a.json:
        print(json.dumps(stock, indent=2, ensure_ascii=False))
    else:
        print(f"Last checked: {stock.get('checked', 'never')}")
        for r in stock.get("results", []):
            price_str = f" ${r['price']:.2f}" if r["price"] else ""
            print(f"  {r['store']:12} {r['status']:12}{price_str}  {r['name'][:60]}")
    return 0


def cmd_add(a):
    drops = read_json(os.path.join(a.dir, "drops.json"), {"drops": []})
    drop = next((d for d in drops.get("drops", []) if d.get("id") == a.drop), None) if a.drop else None
    name = a.name or (drop or {}).get("name") or ""
    if not name:
        raise StockAPIError("give --name (or a --drop that is in cards/drops.json)")
    if not a.url.lower().startswith(("http://", "https://")):
        raise StockAPIError("--url must be the product page (http or https)")
    max_price = a.max_price if a.max_price is not None else (drop or {}).get("msrp")
    path = os.path.join(a.dir, "watch.json")
    watch = read_json(path, {"items": []})
    items = watch.setdefault("items", [])
    item = {"drop_id": a.drop or "", "name": name, "store": a.store, "url": a.url, "max_price": max_price}
    for i, old in enumerate(items):
        if old.get("url") == a.url:
            items[i] = item
            break
    else:
        items.append(item)
    write_json(path, watch)
    if a.json:
        print(json.dumps(item, indent=2, ensure_ascii=False))
    else:
        print(f"Watching {name} at {a.store}{', max ' + str(max_price) if max_price else ''}. {len(items)} item(s) in {path}.")
    return 0


def cmd_parse(a):
    """Parse a saved HTML/JSON file (for testing)."""
    with open(a.file, "r", encoding="utf-8") as fh:
        content = fh.read()
    store = "target"  # default, override from URL
    if a.url:
        if "target.com" in a.url:
            store = "target"
        elif "bestbuy.com" in a.url:
            store = "bestbuy"
    client = get_client(store)
    if not client:
        print(f"No client for {store}")
        return 1
    try:
        raw_data = content.encode() if isinstance(content, str) else content
        status, price, availability = client.parse(raw_data, {"url": a.url or ""})
        print(f"Status: {status}, Price: {price}, Availability: {availability}")
    except Exception as e:
        print(f"Parse error: {e}")
        return 1
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="card-stock-api: API-based stock checker for card-skill.")
    sub = ap.add_subparsers(dest="cmd")
    
    def common(p):
        p.add_argument("--dir", default="cards", help="the data folder (default cards)")
        p.add_argument("--json", action="store_true")
    
    p = sub.add_parser("check", help="API check each watched URL; writes cards/stock.json")
    common(p)
    p.add_argument("--force", action="store_true", help="ignore min_minutes_between_checks")
    
    p = sub.add_parser("show", help="print the last results (no network)")
    common(p)
    
    p = sub.add_parser("add", help="add or replace a product page in cards/watch.json")
    common(p)
    p.add_argument("--drop", help="the drop id from cards/drops.json")
    p.add_argument("--name")
    p.add_argument("--store", required=True)
    p.add_argument("--url", required=True)
    p.add_argument("--max-price", type=float, help="your ceiling for this item")
    
    p = sub.add_parser("parse", help="read a saved product page (tests)")
    common(p)
    p.add_argument("file")
    p.add_argument("--url")
    
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 1
    try:
        return {"check": cmd_check, "show": cmd_show, "add": cmd_add, "parse": cmd_parse}[a.cmd](a)
    except (StockAPIError, OSError) as e:
        print(f"stock_api.py: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())