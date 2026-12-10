"""Target Redsky API client for card-stock-api.

Endpoint: https://redsky.target.com/redsky_aggregations/v1/web/pdp_client_v1?key=...&tcin=...&zip=...
Or simpler: https://api.target.com/fulfillment/v1/store?zip=...&sku=... (store inventory)
"""
import json
import re
import urllib.parse
from typing import Any, Dict, Tuple

from utils import http_get, StockAPIError, normalize_status


class TargetClient:
    """Target Redsky API client - fetches store-level inventory by ZIP + TCIN/SKU."""
    
    # Redsky API key (public, used by target.com frontend)
    REDSKY_KEY = "eb2551e4accc14f38cc42d32fbc2b2ea"
    REDSKY_BASE = "https://redsky.target.com/redsky_aggregations/v1/web/pdp_client_v1"
    
    def __init__(self, zip_code: str = None, store_id: str = None):
        self.zip_code = zip_code or "60601"  # default to Chicago loop
        self.store_id = store_id or "1234"  # default store for pricing/inventory
    
    def _extract_tcin(self, url: str) -> str:
        """Extract TCIN (Target's product ID) from product URL."""
        # URLs like: https://www.target.com/p/pokemon-tcg-scarlet-violet-elite-trainer-box/-/A-89123456
        # TCIN is the number after A-
        m = re.search(r'/A-(\d+)', url)
        if m:
            return m.group(1)
        # Try other patterns
        m = re.search(r'tcin=(\d+)', url)
        if m:
            return m.group(1)
        # Fallback: last numeric segment
        m = re.search(r'(\d{8,})', url)
        if m:
            return m.group(1)
        raise StockAPIError(f"Could not extract TCIN from Target URL: {url}")
    
    def build_url(self, item: Dict) -> str:
        """Build Redsky API URL for the item."""
        tcin = self._extract_tcin(item["url"])
        params = {
            "key": self.REDSKY_KEY,
            "tcin": tcin,
            "zip": self.zip_code,
            "state": "IL",
            "latitude": "41.8781",
            "longitude": "-87.6298",
            "pricing_store_id": self.store_id,
            "scheduled_delivery_store_id": self.store_id,
            "fulfillment_test_mode": "grocery_opu_team_member_test",
        }
        return f"{self.REDSKY_BASE}?{urllib.parse.urlencode(params)}"
    
    def fetch(self, item: Dict) -> Tuple[bytes, int]:
        """Fetch raw JSON from Target Redsky API."""
        url = self.build_url(item)
        headers = {
            "Referer": "https://www.target.com/",
            "Origin": "https://www.target.com",
        }
        return http_get(url, headers)
    
    def parse(self, raw_data: bytes, item: Dict) -> Tuple[str, float, str]:
        """Parse Target Redsky response.
        
        Returns: (status, price, availability_raw)
        
        Note: The current pdp_client_v1 endpoint returns price but not inventory.
        This method handles both the old format (with fulfillment.shipping_options)
        and the new format (price only, no inventory).
        """
        try:
            data = json.loads(raw_data.decode("utf-8"))
        except json.JSONDecodeError:
            return "unknown", None, "invalid_json"
        
        product = data.get("data", {}).get("product", {})
        if not product:
            return "unknown", None, "no_product_data"
        
        price = None
        price_obj = product.get("price", {})
        if price_obj:
            current = price_obj.get("current_retail")
            if current:
                price = float(current)
        
        # Check for old format: product.fulfillment with shipping_options/store_options
        fulfillment = product.get("fulfillment", {})
        shipping_options = fulfillment.get("shipping_options", [])
        store_options = fulfillment.get("store_options", [])
        
        if shipping_options or store_options:
            # Old format - parse inventory
            online_available = False
            for opt in shipping_options:
                if opt.get("availability_status") == "IN_STOCK":
                    online_available = True
                    break
            
            local_available = False
            store_counts = {}
            for opt in store_options:
                loc_id = opt.get("location_id")
                qty = opt.get("quantity", 0)
                avail = opt.get("availability_status")
                if avail == "IN_STOCK" and qty > 0:
                    local_available = True
                    store_counts[loc_id] = qty
            
            if online_available or local_available:
                status = "InStock"
                availability = "online" if online_available else "local"
                if online_available and local_available:
                    availability = "both"
            else:
                status = "OutOfStock"
                availability = "none"
        else:
            # New format - no inventory data in this endpoint
            # Check item.fulfillment (also doesn't have inventory)
            item_data = product.get("item", {})
            item_fulfillment = item_data.get("fulfillment", {})
            
            # Check for preorder
            is_preorder = product.get("is_preorder")
            if is_preorder is True:
                return "PreOrder", price, "preorder"
            
            # Can't determine inventory from current API
            status = "unknown"
            availability = "no_inventory_data"
        
        return status, price, availability


def get_target_client(zip_code: str = None, store_id: str = None) -> TargetClient:
    """Factory function for target client."""
    return TargetClient(zip_code, store_id)