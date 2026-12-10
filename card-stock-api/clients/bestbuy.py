"""Best Buy API client for card-stock-api.

Endpoint: https://api.bestbuy.com/v1/products/{sku}.json?apiKey=...&show=...
Or: https://www.bestbuy.com/api/tcfb/v2/products/skus/{sku} (tcfb = "The Consumer Friendly Bestbuy")
"""
import json
import re
import urllib.parse
from typing import Any, Dict, Tuple

from utils import http_get, StockAPIError, normalize_status


class BestBuyClient:
    """Best Buy tcfb API client - fetches online + store inventory by SKU."""
    
    # tcfb endpoint (used by bestbuy.com frontend)
    TCFB_BASE = "https://www.bestbuy.com/api/tcfb/v2/products/skus"
    
    def __init__(self, zip_code: str = None):
        self.zip_code = zip_code or "60601"
    
    def _extract_sku(self, url: str) -> str:
        """Extract SKU from Best Buy product URL."""
        # URLs like: https://www.bestbuy.com/product/pokemon-tcg-.../JJG2TL8S5Q
        # SKU is the alphanumeric code at the end
        m = re.search(r'/([A-Z0-9]{8,})\?', url)
        if m:
            return m.group(1)
        # Try without query params
        m = re.search(r'/([A-Z0-9]{8,})$', url)
        if m:
            return m.group(1)
        # Try query param
        m = re.search(r'skuId=([A-Z0-9]{8,})', url)
        if m:
            return m.group(1)
        # Try the old numeric pattern (for .p URLs)
        m = re.search(r'/(\d{7,})\.p', url)
        if m:
            return m.group(1)
        # Fallback: any 7+ alphanumeric
        m = re.search(r'([A-Z0-9]{7,})', url)
        if m:
            return m.group(1)
        raise StockAPIError(f"Could not extract SKU from Best Buy URL: {url}")
    
    def build_url(self, item: Dict) -> str:
        """Build tcfb API URL for the item."""
        sku = self._extract_sku(item["url"])
        params = {
            "zip": self.zip_code,
            "include": "fulfillment,pricing,availability,details",
        }
        return f"{self.TCFB_BASE}/{sku}?{urllib.parse.urlencode(params)}"
    
    def fetch(self, item: Dict) -> Tuple[bytes, int]:
        """Fetch raw JSON from Best Buy tcfb API."""
        url = self.build_url(item)
        headers = {
            "Referer": "https://www.bestbuy.com/",
            "Origin": "https://www.bestbuy.com",
        }
        return http_get(url, headers)
    
    def parse(self, raw_data: bytes, item: Dict) -> Tuple[str, float, str]:
        """Parse Best Buy tcfb response.
        
        Returns: (status, price, availability_raw)
        """
        try:
            data = json.loads(raw_data.decode("utf-8"))
        except json.JSONDecodeError:
            return "unknown", None, "invalid_json"
        
        # tcfb returns array or object
        if isinstance(data, list):
            if not data:
                return "unknown", None, "empty_array"
            data = data[0]
        
        price = None
        pricing = data.get("pricing", {})
        if pricing:
            current = pricing.get("currentPrice") or pricing.get("salePrice") or pricing.get("regularPrice")
            if current:
                price = float(current)
        
        # Fulfillment
        fulfillment = data.get("fulfillment", {})
        shipping = fulfillment.get("shipping", {})
        pickup = fulfillment.get("pickup", {})
        
        online_available = shipping.get("available", False)
        local_available = pickup.get("available", False)
        
        if online_available or local_available:
            status = "InStock"
            availability = "online" if online_available else "local"
            if online_available and local_available:
                availability = "both"
        else:
            status = "OutOfStock"
            availability = "none"
        
        # Pre-order
        if data.get("isPreOrder") or data.get("preOrder"):
            status = "PreOrder"
            availability = "preorder"
        
        return status, price, availability


def get_bestbuy_client(zip_code: str = None) -> BestBuyClient:
    """Factory function for bestbuy client."""
    return BestBuyClient(zip_code)