#!/usr/bin/env python3
"""test_harness.py — 2-week falsification test for card-stock-api.

Usage:
    python3 test_harness.py --tier low --days 14 --sku target:<url> --sku bestbuy:<url>
    python3 test_harness.py --tier medium --days 14 --sku walmart:<url> --sku costco:<url>
    python3 test_harness.py --benchmark --days 14 --discord-webhook <url>

Logs per-poll metrics to SQLite for analysis. Falsifiers are evaluated at the end.
"""

import argparse
import json
import os
import random
import sqlite3
import sys
import time
from datetime import datetime, timezone
from typing import Dict, List, Optional

# Add parent to path for imports
sys.path.insert(0, os.path.dirname(__file__))

from stock_api import read_json, write_json, now_iso
from clients import get_client
from state import StateDB
from filters import triple_filter


class TestHarness:
    """Runs the 2-week falsification test and logs everything."""
    
    def __init__(self, db_path: str, config_path: str):
        self.db_path = db_path
        self.config_path = config_path
        self._init_db()
        self.webhook_url = self._load_webhook()
    
    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS test_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT,          -- ISO
                    tier TEXT,               -- low/medium/benchmark
                    store TEXT,              -- target/bestbuy/walmart/costco
                    sku_url TEXT,
                    http_code INTEGER,
                    response_bytes INTEGER,
                    latency_ms INTEGER,
                    schema_hash TEXT,
                    status TEXT,             -- in_stock/out_of_stock/preorder/backorder/unknown
                    price REAL,
                    availability TEXT,
                    seller_id TEXT,
                    fulfillment TEXT,
                    filter_reject BOOLEAN,
                    filter_reason TEXT,
                    state_flip TEXT,         -- e.g., out_of_stock->in_stock
                    discord_alert BOOLEAN DEFAULT 0,
                    benchmark_latency_ms INTEGER,  -- for benchmark tier
                    benchmark_caught BOOLEAN DEFAULT 0  -- for benchmark tier
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_tier ON test_log(tier)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_store ON test_log(store)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_timestamp ON test_log(timestamp)")
            conn.commit()
    
    def _load_webhook(self) -> Optional[str]:
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, encoding="utf-8") as fh:
                    config = json.load(fh)
                return config.get("discord_webhook_url")
            except Exception:
                pass
        return None
    
    def log_poll(self, tier: str, store: str, sku_url: str, http_code: int, 
                 response_bytes: int, latency_ms: int, schema_hash: str,
                 status: str, price: Optional[float], availability: str,
                 seller_id: str = "", fulfillment: str = "",
                 filter_reject: bool = False, filter_reason: str = "",
                 state_flip: str = "", discord_alert: bool = False,
                 benchmark_latency_ms: int = None, benchmark_caught: bool = False):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                INSERT INTO test_log (
                    timestamp, tier, store, sku_url, http_code, response_bytes,
                    latency_ms, schema_hash, status, price, availability,
                    seller_id, fulfillment, filter_reject, filter_reason,
                    state_flip, discord_alert, benchmark_latency_ms, benchmark_caught
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (now_iso(), tier, store, sku_url, http_code, response_bytes,
                  latency_ms, schema_hash, status, price, availability,
                  seller_id, fulfillment, filter_reject, filter_reason,
                  state_flip, discord_alert, benchmark_latency_ms, benchmark_caught))
            conn.commit()
    
    def run_tier(self, tier: str, sku_items: List[Dict], days: int, 
                 poll_interval: tuple = (12, 28)):
        """Run the test for a specific tier."""
        print(f"Starting {tier} tier test for {days} days...")
        print(f"SKUs: {[item['url'] for item in sku_items]}")
        
        end_time = time.time() + days * 86400
        state_db = StateDB(os.path.join(os.path.dirname(self.db_path), "test_state.sqlite"))
        
        while time.time() < end_time:
            for item in sku_items:
                store = item["store"].lower()
                client = get_client(store)
                if not client:
                    print(f"  No client for {store}, skipping")
                    continue
                
                start = time.time()
                try:
                    raw_data, http_code = client.fetch(item)
                    latency_ms = int((time.time() - start) * 1000)
                    response_bytes = len(raw_data)
                    
                    # Parse
                    status, price, availability = client.parse(raw_data, item)
                    
                    # Schema hash
                    schema_hash = ""
                    try:
                        data = json.loads(raw_data.decode("utf-8"))
                        schema_hash = self._hash_schema(data)
                    except Exception:
                        schema_hash = "parse_error"
                    
                    # Triple filter
                    filtered = triple_filter(raw_data, item, store)
                    
                    # State flip detection
                    last_status = state_db.get_last_status(item["url"])
                    state_flip = f"{last_status}->{status}" if last_status and last_status != status else ""
                    
                    # Update state
                    state_db.update(item["url"], status, price, http_code, raw_data, store)
                    
                    # Log
                    self.log_poll(
                        tier=tier, store=store, sku_url=item["url"],
                        http_code=http_code, response_bytes=response_bytes,
                        latency_ms=latency_ms, schema_hash=schema_hash,
                        status=status, price=price, availability=availability,
                        filter_reject=filtered["reject"], filter_reason=filtered["reason"],
                        state_flip=state_flip
                    )
                    
                    print(f"  [{tier}] {store}: {status} ${price if price else 'N/A'} "
                          f"HTTP {http_code} {latency_ms}ms {response_bytes}B "
                          f"{'FILTERED' if filtered['reject'] else ''}")
                    
                except Exception as e:
                    latency_ms = int((time.time() - start) * 1000)
                    self.log_poll(
                        tier=tier, store=store, sku_url=item["url"],
                        http_code=0, response_bytes=0, latency_ms=latency_ms,
                        schema_hash="error", status="error", price=None,
                        availability="", filter_reject=False, filter_reason=str(e)
                    )
                    print(f"  [{tier}] {store}: ERROR - {e}")
            
            # Jittered sleep
            if time.time() < end_time:
                sleep_s = random.uniform(*poll_interval)
                print(f"  Sleeping {sleep_s:.1f}s...")
                time.sleep(sleep_s)
        
        print(f"{tier} tier test completed.")
        self._evaluate_falsifiers(tier)
    
    def run_benchmark(self, days: int, poll_interval: tuple = (12, 28)):
        """Run benchmark against public Discord feed."""
        print(f"Starting benchmark tier for {days} days...")
        if not self.webhook_url:
            print("  No Discord webhook configured, skipping benchmark")
            return
        
        # This would fetch from a public Discord channel (e.g., pkmnalerts)
        # For now, placeholder - would need a Discord bot token to read messages
        print("  Benchmark requires Discord bot token to read public feed")
        print("  Skipping - implement Discord message fetching for full benchmark")
    
    def _hash_schema(self, obj) -> str:
        import hashlib
        if isinstance(obj, dict):
            parts = []
            for k in sorted(obj.keys()):
                parts.append(k)
                parts.append(self._hash_schema(obj[k]))
            return hashlib.md5("".join(parts).encode()).hexdigest()[:16]
        elif isinstance(obj, list) and obj:
            return self._hash_schema(obj[0])
        else:
            return hashlib.md5(type(obj).__name__.encode()).hexdigest()[:16]
    
    def _evaluate_falsifiers(self, tier: str):
        """Evaluate falsifiers for the completed tier."""
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute("""
                SELECT 
                    COUNT(*) as total_polls,
                    SUM(CASE WHEN http_code = 200 THEN 1 ELSE 0 END) as http_200,
                    SUM(CASE WHEN http_code = 429 THEN 1 ELSE 0 END) as http_429,
                    SUM(CASE WHEN http_code = 403 THEN 1 ELSE 0 END) as http_403,
                    SUM(CASE WHEN response_bytes = 0 AND http_code = 200 THEN 1 ELSE 0 END) as empty_200,
                    SUM(CASE WHEN filter_reject = 1 THEN 1 ELSE 0 END) as false_positives,
                    SUM(CASE WHEN status IN ('in_stock','preorder') AND filter_reject = 0 THEN 1 ELSE 0 END) as true_alerts,
                    COUNT(DISTINCT schema_hash) as schema_changes,
                    AVG(latency_ms) as avg_latency
                FROM test_log
                WHERE tier = ?
            """, (tier,))
            row = cur.fetchone()
            
            if not row or row[0] == 0:
                print(f"  No data for {tier} tier")
                return
            
            total, http_200, http_429, http_403, empty_200, false_positives, true_alerts, schema_changes, avg_latency = row
            
            print(f"\n=== {tier.upper()} TIER FALSIFIER EVALUATION ===")
            print(f"Total polls: {total}")
            print(f"HTTP 200: {http_200}, 429: {http_429}, 403: {http_403}")
            print(f"Empty 200s: {empty_200}")
            print(f"False positives (filtered): {false_positives}")
            print(f"True alerts (in_stock/preorder, not filtered): {true_alerts}")
            print(f"Schema changes: {schema_changes}")
            print(f"Avg latency: {avg_latency:.0f}ms")
            
            # Falsifier thresholds
            falsifiers = []
            
            if tier == "low":
                if schema_changes > 2:
                    falsifiers.append(f"FAIL: Schema changes ({schema_changes}) > 2")
                else:
                    falsifiers.append(f"PASS: Schema changes ({schema_changes}) <= 2")
                
                if total > 0 and false_positives / total > 0.05:
                    falsifiers.append(f"FAIL: False+ rate ({false_positives/total:.1%}) > 5%")
                else:
                    falsifiers.append(f"PASS: False+ rate ({false_positives/total:.1%}) <= 5%")
                
                if empty_200 > total * 0.1:
                    falsifiers.append(f"FAIL: Empty 200s ({empty_200}) > 10% of polls")
                else:
                    falsifiers.append(f"PASS: Empty 200s ({empty_200}) <= 10%")
            
            elif tier == "medium":
                # For medium, we'd need Costco-specific metrics
                # Placeholder: check if we have Costco data
                cur = conn.execute("""
                    SELECT COUNT(*) FROM test_log WHERE tier = ? AND store = 'costco'
                """, (tier,))
                costco_polls = cur.fetchone()[0]
                if costco_polls > 0:
                    falsifiers.append(f"Costco polls: {costco_polls} (cookie lifespan analysis needed)")
                else:
                    falsifiers.append("No Costco data collected")
            
            for f in falsifiers:
                print(f"  {f}")
            
            # Overall verdict
            fail_count = sum(1 for f in falsifiers if f.startswith("FAIL"))
            if fail_count == 0:
                print(f"\n  >>> {tier.upper()} TIER: PASS (no falsifiers triggered) <<<")
            else:
                print(f"\n  >>> {tier.upper()} TIER: NO-EVIDENCE ({fail_count} falsifier(s) triggered) <<<")


def main():
    ap = argparse.ArgumentParser(description="2-week falsification test for card-stock-api")
    ap.add_argument("--tier", choices=["low", "medium", "benchmark", "all"], default="low")
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--sku", action="append", help="SKU in format store:url (e.g., target:https://...)")
    ap.add_argument("--dir", default="cards", help="Data directory")
    ap.add_argument("--interval", nargs=2, type=float, default=[12, 28], help="Poll interval range (min max)")
    
    args = ap.parse_args()
    
    db_path = os.path.join(args.dir, "test_harness.sqlite")
    config_path = os.path.join(args.dir, "config.json")
    
    harness = TestHarness(db_path, config_path)
    
    # Parse SKU items
    sku_items = []
    if args.sku:
        for s in args.sku:
            if ":" in s:
                store, url = s.split(":", 1)
                sku_items.append({"store": store, "url": url})
    
    if not sku_items:
        print("No SKUs provided. Use --sku store:url")
        return 1
    
    if args.tier in ("low", "all"):
        harness.run_tier("low", [s for s in sku_items if s["store"] in ("target", "bestbuy")], args.days, tuple(args.interval))
    
    if args.tier in ("medium", "all"):
        harness.run_tier("medium", [s for s in sku_items if s["store"] in ("walmart", "costco")], args.days, tuple(args.interval))
    
    if args.tier in ("benchmark", "all"):
        harness.run_benchmark(args.days, tuple(args.interval))
    
    return 0


if __name__ == "__main__":
    sys.exit(main())