"""Target Redsky API client for card-stock-api.

Correct endpoint: product_summary_with_fulfillment_v1 (for inventory) + pdp_client_v1 (for price)
Key: 9f36aeafbe60771e321a7cc95a78140772ab3e96 (from scrape.do article)
Requires: tcins (plural), store_id, zip, state, latitude, longitude, pricing_store_id
Returns: fulfillment.store_options[] with location_available_to_promise_quantity, availability_status
"""
import json
import re
import urllib.parse
from typing import Any, Dict, Tuple

from utils import http_get, StockAPIError, normalize_status


class TargetClient:
    """Target Redsky API client - fetches store-level inventory by ZIP + TCIN + store_id."""
    
    # Redsky API key for product_summary_with_fulfillment_v1 endpoint (from scrape.do article)
    REDSKY_KEY = "9f36aeafbe60771e321a7cc95a78140772ab3e96"
    FULFILLMENT_BASE = "https://redsky.target.com/redsky_aggregations/v1/web/product_summary_with_fulfillment_v1"
    PRICE_BASE = "https://redsky.target.com/redsky_aggregations/v1/web/pdp_client_v1"
    
    def __init__(self, zip_code: str = None, store_id: str = None):
        self.zip_code = zip_code or "60601"  # default to Chicago loop
        self.store_id = store_id or "1234"  # default store for inventory
        # Chicago coordinates
        self.latitude = "41.8781"
        self.longitude = "-87.6298"
        self.state = "IL"
    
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
        """Build Redsky product_summary_with_fulfillment_v1 API URL (for compatibility with tests)."""
        return self._build_fulfillment_url(self._extract_tcin(item["url"]))
    
    def _build_fulfillment_url(self, tcin: str) -> str:
        """Build Redsky product_summary_with_fulfillment_v1 API URL."""
        params = {
            "key": self.REDSKY_KEY,
            "tcins": tcin,  # plural!
            "store_id": self.store_id,
            "pricing_store_id": self.store_id,
            "zip": self.zip_code,
            "state": self.state,
            "latitude": self.latitude,
            "longitude": self.longitude,
        }
        return f"{self.FULFILLMENT_BASE}?{urllib.parse.urlencode(params)}"
    
    def _build_price_url(self, tcin: str) -> str:
        """Build Redsky pdp_client_v1 API URL for price."""
        params = {
            "key": self.REDSKY_KEY,
            "tcin": tcin,
            "store_id": self.store_id,
            "pricing_store_id": self.store_id,
            "zip": self.zip_code,
            "state": self.state,
            "latitude": self.latitude,
            "longitude": self.longitude,
        }
        return f"{self.PRICE_BASE}?{urllib.parse.urlencode(params)}"
    
    def fetch(self, item: Dict) -> Tuple[bytes, int]:
        """Fetch raw JSON from Target Redsky fulfillment API."""
        tcin = self._extract_tcin(item["url"])
        url = self._build_fulfillment_url(tcin)
        headers = {
            "Referer": "https://www.target.com/",
            "Origin": "https://www.target.com",
        }
        return http_get(url, headers)
    
    def fetch_price(self, tcin: str) -> Tuple[bytes, int]:
        """Fetch price data from pdp_client_v1."""
        url = self._build_price_url(tcin)
        headers = {
            "Referer": "https://www.target.com/",
            "Origin": "https://www.target.com",
        }
        return http_get(url, headers)
    
    def parse(self, raw_data: bytes, item: Dict) -> Tuple[str, float, str]:
        """Parse Target Redsky product_summary_with_fulfillment_v1 response.
        
        Returns: (status, price, availability_raw)
        
        Response structure (from scrape.do article + testing):
        {
          "data": {
            "product_summaries": [
              {
                "tcin": "1012850573",
                "item": {
                  "product_description": {"title": "Pokémon TCG 30th Celebration..."},
                  "fulfillment": {}
                },
                "fulfillment": {
                  "product_id": "1012850573",
                  "is_out_of_stock_in_all_store_locations": true,
                  "sold_out": true,
                  "shipping_options": {
                    "availability_status": "OUT_OF_STOCK",
                    "loyalty_availability_status": "OUT_OF_STOCK",
                    "services": []
                  },
                  "store_options": [
                    {
                      "search_response_store_type": "PRIMARY",
                      "location_available_to_promise_quantity": 0.0,
                      "pre_order_location_available_to_promise_quantity": 0.0,
                      "location_id": "1234",
                      "store": {"location_name": "Winchester"},
                      "order_pickup": {"availability_status": "OUT_OF_STOCK"},
                      "ship_to_store": {"availability_status": "OUT_OF_STOCK"},
                      "in_store_only": {"availability_status": "OUT_OF_STOCK"}
                    }
                  ]
                }
              }
            ]
          }
        }
        """
        try:
            data = json.loads(raw_data.decode("utf-8"))
        except json.JSONDecodeError:
            return "unknown", None, "invalid_json"
        
        # Response has product_summaries array
        summaries = data.get("data", {}).get("product_summaries", [])
        if not summaries:
            return "unknown", None, "no_product_summaries"
        
        summary = summaries[0]  # first (and only) TCIN
        
        # Fetch price from pdp_client_v1 if item has URL
        price = None
        if item and item.get("url"):
            tcin = self._extract_tcin(item["url"])
            try:
                price_raw, price_code = self.fetch_price(tcin)
                if price_code == 200:
                    price_data = json.loads(price_raw.decode("utf-8"))
                    product = price_data.get("data", {}).get("product", {})
                    price_obj = product.get("price", {})
                    if price_obj:
                        current = price_obj.get("current_retail")
                        if current:
                            price = float(current)
            except Exception:
                # If price fetch fails, continue without price
                pass
        
        fulfillment = summary.get("fulfillment", {})
        
        # Check if out of stock everywhere
        if fulfillment.get("is_out_of_stock_in_all_store_locations") is True:
            return "OutOfStock", price, "out_of_stock_all_locations"
        
        if fulfillment.get("sold_out") is True:
            return "OutOfStock", price, "sold_out"
        
        # Check store options (pickup/in-store/ship-to-store)
        store_options = fulfillment.get("store_options", [])
        local_available = False
        total_local_qty = 0
        for opt in store_options:
            qty = opt.get("location_available_to_promise_quantity", 0)
            preorder_qty = opt.get("pre_order_location_available_to_promise_quantity", 0)
            pickup_status = opt.get("order_pickup", {}).get("availability_status")
            ship_to_store_status = opt.get("ship_to_store", {}).get("availability_status")
            instore_status = opt.get("in_store_only", {}).get("availability_status")
            if (pickup_status == "IN_STOCK" or ship_to_store_status == "IN_STOCK" or instore_status == "IN_STOCK") and qty > 0:
                local_available = True
                total_local_qty += qty
            if preorder_qty > 0:
                # Pre-order available
                pass
        
        # Check shipping options (online delivery)
        shipping = fulfillment.get("shipping_options", {})
        shipping_status = shipping.get("availability_status")
        shipping_loyalty_status = shipping.get("loyalty_availability_status")
        online_available = shipping_status == "IN_STOCK" or shipping_loyalty_status == "IN_STOCK"
        
        if online_available or local_available:
            status = "InStock"
            if online_available and local_available:
                availability = "both"
            elif online_available:
                availability = "online"
            else:
                availability = "local"
        else:
            status = "OutOfStock"
            availability = "none"
        
        # Check for preorder
        # Could also check pre_order_location_available_to_promise_quantity > 0
        is_preorder = summary.get("is_preorder")
        if is_preorder is True:
            return "PreOrder", price, "preorder"
        
        return status, price, availability


def get_target_client(zip_code: str = None, store_id: str = None) -> TargetClient:
    """Factory function for target client."""
    return TargetClient(zip_code, store_id)