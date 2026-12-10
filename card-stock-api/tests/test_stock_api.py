#!/usr/bin/env python3
"""Unit tests for card-stock-api (offline fixtures)."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from clients.target import TargetClient
from clients.bestbuy import BestBuyClient
from state import StateDB
from filters import triple_filter, price_filter


class TestTargetClient(unittest.TestCase):
    def setUp(self):
        self.client = TargetClient(zip_code="60601")
    
    def test_extract_tcin_from_url(self):
        url = "https://www.target.com/p/pokemon-tcg-elite-trainer-box/-/A-12345678"
        tcin = self.client._extract_tcin(url)
        self.assertEqual(tcin, "12345678")
    
    def test_build_url(self):
        item = {"url": "https://www.target.com/p/test/-/A-87654321"}
        url = self.client.build_url(item)
        self.assertIn("tcins=87654321", url)  # plural!
        self.assertIn("zip=60601", url)
        self.assertIn("key=9f36aeafbe60771e321a7cc95a78140772ab3e96", url)
    
    def test_parse_in_stock(self):
        # New format: product_summary_with_fulfillment_v1 response
        raw = json.dumps({
            "data": {
                "product_summaries": [{
                    "tcin": "12345678",
                    "item": {
                        "product_description": {"title": "Test Product"}
                    },
                    "fulfillment": {
                        "is_out_of_stock_in_all_store_locations": False,
                        "sold_out": False,
                        "shipping_options": {
                            "availability_status": "IN_STOCK",
                            "loyalty_availability_status": "IN_STOCK"
                        },
                        "store_options": [{
                            "location_id": "1234",
                            "location_available_to_promise_quantity": 5,
                            "order_pickup": {"availability_status": "IN_STOCK"},
                            "in_store_only": {"availability_status": "IN_STOCK"}
                        }]
                    }
                }]
            }
        }).encode()
        status, price, availability = self.client.parse(raw, {})
        self.assertEqual(status, "InStock")
        self.assertEqual(availability, "both")
    
    def test_parse_out_of_stock(self):
        raw = json.dumps({
            "data": {
                "product_summaries": [{
                    "tcin": "12345678",
                    "fulfillment": {
                        "is_out_of_stock_in_all_store_locations": True,
                        "sold_out": True,
                        "shipping_options": {
                            "availability_status": "OUT_OF_STOCK",
                            "loyalty_availability_status": "OUT_OF_STOCK"
                        },
                        "store_options": [{
                            "location_id": "1234",
                            "location_available_to_promise_quantity": 0,
                            "order_pickup": {"availability_status": "OUT_OF_STOCK"},
                            "in_store_only": {"availability_status": "OUT_OF_STOCK"}
                        }]
                    }
                }]
            }
        }).encode()
        status, price, availability = self.client.parse(raw, {})
        self.assertEqual(status, "OutOfStock")
        self.assertEqual(availability, "out_of_stock_all_locations")


class TestBestBuyClient(unittest.TestCase):
    def setUp(self):
        self.client = BestBuyClient(zip_code="60601")
    
    def test_extract_sku_from_url(self):
        url = "https://www.bestbuy.com/site/pokemon-tcg-etb/6543212.p"
        sku = self.client._extract_sku(url)
        self.assertEqual(sku, "6543212")
    
    def test_build_url(self):
        item = {"url": "https://www.bestbuy.com/site/test/1234567.p"}
        url = self.client.build_url(item)
        self.assertIn("/skus/1234567?", url)
        self.assertIn("zip=60601", url)
    
    def test_parse_in_stock(self):
        raw = json.dumps([{
            "pricing": {"currentPrice": 14.99},
            "fulfillment": {
                "shipping": {"available": True, "sellerId": "BestBuy"},
                "pickup": {"available": True}
            },
            "isPreOrder": False
        }]).encode()
        status, price, availability = self.client.parse(raw, {})
        self.assertEqual(status, "InStock")
        self.assertEqual(price, 14.99)
        self.assertEqual(availability, "both")
    
    def test_parse_marketplace_seller(self):
        raw = json.dumps([{
            "pricing": {"currentPrice": 25.99},
            "fulfillment": {
                "shipping": {"available": True, "sellerId": "ThirdPartySeller"},
                "pickup": {"available": False}
            }
        }]).encode()
        status, price, availability = self.client.parse(raw, {})
        self.assertEqual(status, "InStock")
        self.assertEqual(price, 25.99)


class TestStateDB(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False)
        self.tmp.close()
        self.db = StateDB(self.tmp.name)
    
    def tearDown(self):
        os.unlink(self.tmp.name)
    
    def test_update_and_get(self):
        self.db.update("http://test.com", "in_stock", 14.99, 200, b'{"data":{}}', "target")
        status = self.db.get_last_status("http://test.com")
        price = self.db.get_last_price("http://test.com")
        self.assertEqual(status, "in_stock")
        self.assertEqual(price, 14.99)
    
    def test_flip_timestamp(self):
        self.db.update("http://test.com", "out_of_stock", None, 200, b'{}', "target")
        self.db.update("http://test.com", "in_stock", 14.99, 200, b'{}', "target")
        # flip timestamp should be updated on status change
        import sqlite3
        with sqlite3.connect(self.tmp.name) as conn:
            cur = conn.execute("SELECT last_flip FROM stock_state WHERE url = ?", ("http://test.com",))
            row = cur.fetchone()
            self.assertIsNotNone(row[0])


class TestFilters(unittest.TestCase):
    def test_target_third_party_seller(self):
        raw = json.dumps({
            "data": {
                "product": {
                    "fulfillment": {
                        "shipping_options": [{"seller_id": "ThirdPartySeller", "availability_status": "IN_STOCK"}]
                    }
                }
            }
        }).encode()
        result = triple_filter(raw, {}, "target")
        self.assertTrue(result["reject"])
        self.assertIn("third-party seller", result["reason"])
    
    def test_target_first_party(self):
        raw = json.dumps({
            "data": {
                "product": {
                    "fulfillment": {
                        "shipping_options": [{"seller_id": "Target", "availability_status": "IN_STOCK"}]
                    }
                }
            }
        }).encode()
        result = triple_filter(raw, {}, "target")
        self.assertFalse(result["reject"])
    
    def test_bestbuy_marketplace(self):
        raw = json.dumps([{
            "fulfillment": {
                "shipping": {"sellerId": "MarketplaceSeller", "available": True}
            }
        }]).encode()
        result = triple_filter(raw, {}, "bestbuy")
        self.assertTrue(result["reject"])
        self.assertIn("marketplace seller", result["reason"])
    
    def test_price_filter(self):
        result = price_filter(25.99, 14.99)
        self.assertTrue(result["reject"])
        self.assertIn(">", result["reason"])
        
        result = price_filter(14.99, 14.99)
        self.assertFalse(result["reject"])
        
        result = price_filter(10.00, 14.99)
        self.assertFalse(result["reject"])


if __name__ == "__main__":
    unittest.main()