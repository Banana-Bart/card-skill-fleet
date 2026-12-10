"""Client registry for card-stock-api."""
from clients.target import TargetClient
from clients.bestbuy import BestBuyClient

_CLIENTS = {
    "target": TargetClient(),
    "bestbuy": BestBuyClient(),
    # "walmart": WalmartClient(),  # medium friction, later
    # "costco": CostcoClient(),    # high friction, later
}

def get_client(store: str):
    """Return client instance for store, or None if not supported."""
    return _CLIENTS.get(store.lower())