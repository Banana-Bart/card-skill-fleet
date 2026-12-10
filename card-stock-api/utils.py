"""Shared utilities for card-stock-api (breaks circular imports)."""
import datetime
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


UA = "card-skill/1.0 (+https://github.com/Banana-Bart/card-skill-fleet)"
TIMEOUT = 20
PAUSE = 2.0
STATUSES = ("in_stock", "out_of_stock", "preorder", "backorder", "unknown")
RANK = {"in_stock": 0, "preorder": 1, "backorder": 2, "out_of_stock": 3}
DEFAULT_STORES = {"check_every_minutes": 10, "min_minutes_between_checks": 5}


class StockAPIError(Exception):
    pass


def read_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (json.JSONDecodeError, OSError):
        return default


def write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def http_get(url, headers=None):
    h = {"User-Agent": UA, "Accept": "application/json, text/html"}
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.read(), r.getcode()
    except urllib.error.HTTPError as e:
        try:
            body = e.read()
        except Exception:
            body = b""
        return body, e.code
    except Exception as e:
        raise StockAPIError(str(e))


def normalize_status(raw_status, store):
    """Map store-specific status to standard STATUSES."""
    if store == "target":
        mapping = {
            "instock": "in_stock", "limitedavailability": "in_stock",
            "outofstock": "out_of_stock", "preorder": "preorder",
        }
        key = raw_status.lower().replace("_", "").replace("-", "")
        return mapping.get(key, "unknown")
    elif store == "bestbuy":
        mapping = {
            "instock": "in_stock", "outofstock": "out_of_stock",
            "preorder": "preorder", "backorder": "backorder",
        }
        key = raw_status.lower().replace("_", "").replace("-", "")
        return mapping.get(key, "unknown")
    return "unknown"