"""Triple filter for card-stock-api: seller_id + fulfillment + price≤MSRP."""
from typing import Any, Dict
import json


def triple_filter(raw_data: bytes, item: Dict, store: str) -> Dict[str, Any]:
    """Apply the three filters to reject marketplace/scalper listings.
    
    Returns: {"reject": bool, "reason": str}
    """
    store = store.lower()
    
    if store == "target":
        return _filter_target(raw_data, item)
    elif store == "bestbuy":
        return _filter_bestbuy(raw_data, item)
    elif store == "walmart":
        return _filter_walmart(raw_data, item)
    elif store == "costco":
        return _filter_costco(raw_data, item)
    
    return {"reject": False, "reason": ""}


def _filter_target(raw_data: bytes, item: Dict) -> Dict[str, Any]:
    """Target: filter out third-party marketplace sellers.
    
    Target Redsky includes fulfillment.shipping_options and store_options.
    First-party = Target.com (seller_id == "Target" or fulfillment by Target).
    """
    try:
        data = json.loads(raw_data.decode("utf-8"))
    except Exception:
        return {"reject": False, "reason": ""}
    
    product = data.get("data", {}).get("product", {})
    fulfillment = product.get("fulfillment", {})
    
    # Check shipping options for seller info
    for opt in fulfillment.get("shipping_options", []):
        seller = opt.get("seller_id", "").lower()
        if seller and seller != "target":
            return {"reject": True, "reason": f"third-party seller: {seller}"}
    
    # Check store options - these are Target stores, always first-party
    # No additional filtering needed for store pickup
    
    return {"reject": False, "reason": ""}


def _filter_bestbuy(raw_data: bytes, item: Dict) -> Dict[str, Any]:
    """Best Buy: filter out marketplace sellers.
    
    Best Buy tcfb includes fulfillment.shipping and fulfillment.pickup.
    Marketplace items have seller info in shipping.sellerId.
    """
    try:
        data = json.loads(raw_data.decode("utf-8"))
    except Exception:
        return {"reject": False, "reason": ""}
    
    if isinstance(data, list):
        data = data[0] if data else {}
    
    fulfillment = data.get("fulfillment", {})
    shipping = fulfillment.get("shipping", {})
    
    seller_id = shipping.get("sellerId", "").lower()
    if seller_id and seller_id != "bestbuy":
        return {"reject": True, "reason": f"marketplace seller: {seller_id}"}
    
    # Pickup is always Best Buy store
    return {"reject": False, "reason": ""}


def _filter_walmart(raw_data: bytes, item: Dict) -> Dict[str, Any]:
    """Walmart: filter out third-party marketplace sellers.
    
    Walmart GraphQL/REST returns offers array with sellerId.
    sellerId == "0" = Walmart (first-party).
    """
    try:
        data = json.loads(raw_data.decode("utf-8"))
    except Exception:
        return {"reject": False, "reason": ""}
    
    # Walmart API structure varies - this is a placeholder
    # Real implementation depends on which endpoint we use
    offers = data.get("offers") or data.get("data", {}).get("offers") or []
    
    for offer in offers:
        seller_id = str(offer.get("sellerId") or offer.get("seller_id") or "").lower()
        if seller_id and seller_id != "0":
            # Check if this is the primary/winning offer
            is_primary = offer.get("isPrimary") or offer.get("primary") or False
            if is_primary:
                return {"reject": True, "reason": f"marketplace seller_id: {seller_id}"}
    
    return {"reject": False, "reason": ""}


def _filter_costco(raw_data: bytes, item: Dict) -> Dict[str, Any]:
    """Costco: first-party only (no marketplace).
    
    Costco doesn't have a marketplace, so no seller filtering needed.
    Just check price against MSRP.
    """
    return {"reject": False, "reason": ""}


def price_filter(price: float, max_price: float) -> Dict[str, Any]:
    """Price ceiling filter."""
    if max_price and price and price > max_price:
        return {"reject": True, "reason": f"price ${price:.2f} > max ${max_price:.2f}"}
    return {"reject": False, "reason": ""}