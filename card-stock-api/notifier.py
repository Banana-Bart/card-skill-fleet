"""Discord notifier for card-stock-api.

Reads webhook URL from cards/config.json, sends state-flip alerts (out_of_stock -> in_stock).
"""
import json
import os
import urllib.request
from typing import Dict, Optional
import datetime


class DiscordNotifier:
    """Sends Discord webhook notifications for stock flips."""
    
    def __init__(self, config_path: str):
        self.webhook_url = None
        if os.path.exists(config_path):
            try:
                with open(config_path, encoding="utf-8") as fh:
                    config = json.load(fh)
                self.webhook_url = config.get("discord_webhook_url")
            except Exception:
                pass
    
    def notify(self, item: Dict, status: str, price: Optional[float], url: str):
        """Send notification for a status flip."""
        if not self.webhook_url:
            return
        if status != "in_stock":
            return
        
        name = item.get("name", "Unknown")
        store = item.get("store", "Unknown")
        price_str = f"${price:.2f}" if price else "Price unknown"
        max_price = item.get("max_price")
        max_str = f" (max ${max_price:.2f})" if max_price else ""
        
        embed = {
            "title": f"🎯 IN STOCK: {name}",
            "description": f"**Store:** {store}\n**Price:** {price_str}{max_str}\n**Link:** {url}",
            "color": 0x00ff00,
            "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
        
        payload = json.dumps({"embeds": [embed]}).encode("utf-8")
        
        try:
            req = urllib.request.Request(
                self.webhook_url,
                data=payload,
                headers={"Content-Type": "application/json"}
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.getcode() != 204:
                    print(f"Discord webhook returned {resp.getcode()}")
        except Exception as e:
            print(f"Discord notification failed: {e}")