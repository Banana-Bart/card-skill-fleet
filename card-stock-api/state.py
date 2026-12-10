"""SQLite state database for card-stock-api.

Tracks per-URL: last_status, last_price, last_check, flip_timestamp, schema_hash, http_code, response_bytes.
"""
import hashlib
import json
import os
import sqlite3
import datetime
from typing import Optional, Dict, Any


class StateDB:
    """Persistent state for stock checks."""
    
    def __init__(self, path: str):
        self.path = path
        self._init_db()
    
    def _init_db(self):
        with sqlite3.connect(self.path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS stock_state (
                    url TEXT PRIMARY KEY,
                    last_status TEXT,
                    last_price REAL,
                    last_check TEXT,           -- ISO timestamp
                    last_flip TEXT,            -- ISO timestamp of last status change
                    schema_hash TEXT,          -- hash of response structure
                    last_http_code INTEGER,
                    last_response_bytes INTEGER,
                    store TEXT,
                    updated_at TEXT            -- ISO timestamp of this row update
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_store ON stock_state(store)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_last_check ON stock_state(last_check)
            """)
            conn.commit()
    
    def get_last_status(self, url: str) -> Optional[str]:
        with sqlite3.connect(self.path) as conn:
            cur = conn.execute("SELECT last_status FROM stock_state WHERE url = ?", (url,))
            row = cur.fetchone()
            return row[0] if row else None
    
    def get_last_price(self, url: str) -> Optional[float]:
        with sqlite3.connect(self.path) as conn:
            cur = conn.execute("SELECT last_price FROM stock_state WHERE url = ?", (url,))
            row = cur.fetchone()
            return row[0] if row and row[0] is not None else None
    
    def get_last_check(self, url: str) -> Optional[datetime.datetime]:
        with sqlite3.connect(self.path) as conn:
            cur = conn.execute("SELECT last_check FROM stock_state WHERE url = ?", (url,))
            row = cur.fetchone()
            if row and row[0]:
                return datetime.datetime.fromisoformat(row[0].replace("Z", "+00:00"))
            return None
    
    def get_schema_hash(self, url: str) -> Optional[str]:
        with sqlite3.connect(self.path) as conn:
            cur = conn.execute("SELECT schema_hash FROM stock_state WHERE url = ?", (url,))
            row = cur.fetchone()
            return row[0] if row else None
    
    def update(self, url: str, status: str, price: Optional[float], http_code: int, 
               raw_data: bytes, store: str):
        """Update state for a URL after a check."""
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        
        # Compute schema hash from raw JSON structure (keys only, not values)
        schema_hash = None
        try:
            data = json.loads(raw_data.decode("utf-8"))
            schema_hash = self._hash_schema(data)
        except Exception:
            schema_hash = hashlib.md5(raw_data[:1024]).hexdigest()[:16]
        
        with sqlite3.connect(self.path) as conn:
            # Check if status changed
            cur = conn.execute("SELECT last_status, last_flip FROM stock_state WHERE url = ?", (url,))
            row = cur.fetchone()
            last_flip = now
            if row and row[0] and row[0] != status:
                last_flip = now  # new flip timestamp
            elif row and row[1]:
                last_flip = row[1]  # keep previous flip time
            
            conn.execute("""
                INSERT INTO stock_state (url, last_status, last_price, last_check, last_flip, 
                                         schema_hash, last_http_code, last_response_bytes, store, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(url) DO UPDATE SET
                    last_status = excluded.last_status,
                    last_price = excluded.last_price,
                    last_check = excluded.last_check,
                    last_flip = excluded.last_flip,
                    schema_hash = excluded.schema_hash,
                    last_http_code = excluded.last_http_code,
                    last_response_bytes = excluded.last_response_bytes,
                    store = excluded.store,
                    updated_at = excluded.updated_at
            """, (url, status, price, now, last_flip, schema_hash, http_code, len(raw_data), store, now))
            conn.commit()
    
    def _hash_schema(self, obj: Any, prefix: str = "") -> str:
        """Compute a hash of the JSON structure (keys only)."""
        if isinstance(obj, dict):
            parts = []
            for k in sorted(obj.keys()):
                parts.append(f"{prefix}.{k}")
                parts.append(self._hash_schema(obj[k], f"{prefix}.{k}"))
            return hashlib.md5("".join(parts).encode()).hexdigest()[:16]
        elif isinstance(obj, list) and obj:
            return self._hash_schema(obj[0], prefix)
        else:
            return hashlib.md5(f"{prefix}:{type(obj).__name__}".encode()).hexdigest()[:16]
    
    def get_stats(self) -> Dict[str, Any]:
        """Get aggregate stats for monitoring."""
        with sqlite3.connect(self.path) as conn:
            cur = conn.execute("""
                SELECT 
                    COUNT(*) as total,
                    SUM(CASE WHEN last_status = 'in_stock' THEN 1 ELSE 0 END) as in_stock,
                    SUM(CASE WHEN last_http_code = 200 THEN 1 ELSE 0 END) as http_200,
                    SUM(CASE WHEN last_http_code = 429 THEN 1 ELSE 0 END) as http_429,
                    SUM(CASE WHEN last_http_code = 403 THEN 1 ELSE 0 END) as http_403,
                    AVG(last_response_bytes) as avg_bytes
                FROM stock_state
            """)
            row = cur.fetchone()
            return {
                "total_tracked": row[0] or 0,
                "currently_in_stock": row[1] or 0,
                "http_200": row[2] or 0,
                "http_429": row[3] or 0,
                "http_403": row[4] or 0,
                "avg_response_bytes": row[5] or 0,
            }