---
name: card-stock-api
description: "API-based stock checker for card-skill: Target Redsky, Best Buy tcfb, Walmart GraphQL, Costco GraphQL. Drop-in replacement for card-stock check with TLS fingerprinting, jittered polling, SQLite state, triple filter, Discord alerts."
version: 0.1.0
author: Banana Bart
license: MIT
dependencies:
  - curl_cffi (optional, for TLS fingerprinting)
  - httpx (optional, alternative HTTP client)
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [pokemon, tcg, stock, tracker, api, target, bestbuy, walmart, costco]
    related_skills: [card-stock, card-snipe, card-budget, card-resale]
---

# card-stock-api

API-based stock checker for the card-skill ecosystem. Replaces `card-stock check` (HTML schema.org parsing) with direct API calls to retailer endpoints, providing faster, more reliable data with store-level inventory counts.

## Scope

**Best suited for:**
- Real-time stock monitoring for Pokémon TCG products
- Store-level inventory (Target ZIP codes, Best Buy stores, Costco warehouses)
- Filtering out marketplace/scalper listings (seller_id + fulfillment + price filters)
- 2-week falsification testing before production deployment

**Not a replacement for:**
- `card-stock` HTML fallback (GameStop, local shops, Hobby Lobby, any store without API)
- `card-scout` (drop discovery), `card-price` (TCGdex prices), `card-resale` (peak detection)

## Install

```bash
# From the card-skill-fleet repo root
cd card-stock-api
pip install curl_cffi httpx  # optional, for TLS fingerprinting
python3 stock_api.py --help
```

## Commands

| command | job | what it does |
|---|---|---|
| `stock_api.py check` | API Stock Check | Polls every item in `cards/watch.json` via store APIs, writes `cards/stock.json` |
| `stock_api.py check --force` | Forced Check | Ignores `min_minutes_between_checks` |
| `stock_api.py show` | Show Results | Prints last `cards/stock.json` (no network) |
| `stock_api.py add` | Add Watch | Adds/updates a product in `cards/watch.json` |
| `stock_api.py parse` | Parse Saved Page | Reads a saved HTML/JSON file for testing |

Every command takes `--dir` (data folder, default `cards`) and `--json` (JSON output).

## Architecture

```
cards/watch.json (input)
       │
       ▼
┌─────────────────────────────────────┐
│ card-stock-api / stock_api.py       │
│  • get_client(store)                │
│  • rate limiting (min_minutes)      │
│  • jittered polling (12-28s)        │
└─────────────────────────────────────┘
       │
       ▼
┌─────────────────────────────────────┐
│ Store API Clients                   │
│  • Target: Redsky /pdp_client_v1    │
│  • Best Buy: tcfb /products/skus/   │
│  • Walmart: GraphQL/REST (medium)   │
│  • Costco: GraphQL + warehouse (high)│
└─────────────────────────────────────┘
       │
       ▼
┌─────────────────────────────────────┐
│ Post-processing                     │
│  • normalize_status()               │
│  • triple_filter()                  │
│  • StateDB (SQLite)                 │
│  • DiscordNotifier (flip alerts)    │
└─────────────────────────────────────┘
       │
       ▼
cards/stock.json (output, identical schema to card-stock)
       │
       ▼
Downstream: card-snipe, card-budget, card-resale, card-price, etc.
```

## Data Contracts

### cards/watch.json (input)
```json
{
  "items": [
    {
      "drop_id": "pokemon-day-2027-collection",
      "name": "Pokémon Day 2027 Collection",
      "store": "Target",
      "url": "https://www.target.com/p/.../A-12345678",
      "max_price": 14.99
    }
  ]
}
```

### cards/stock.json (output)
```json
{
  "checked": "2026-12-10T15:30:00+00:00",
  "results": [
    {
      "url": "https://www.target.com/p/.../A-12345678",
      "store": "target",
      "name": "Pokémon Day 2027 Collection",
      "drop_id": "pokemon-day-2027-collection",
      "status": "in_stock",
      "price": 14.99,
      "checked_at": "2026-12-10T15:30:00+00:00",
      "http": 200,
      "via": "api_target",
      "availability": "both",
      "note": "",
      "flip": "out_of_stock->in_stock"
    }
  ]
}
```

### cards/config.json (configuration)
```json
{
  "stores": {
    "check_every_minutes": 10,
    "min_minutes_between_checks": 5,
    "target_zip": "60601",
    "bestbuy_zip": "60601",
    "walmart_zip": "60601",
    "costco_warehouse_id": "123"
  },
  "discord_webhook_url": "https://discord.com/api/webhooks/...",
  "budget": {
    "monthly_limit": 300,
    "per_item_cap": 50,
    "max_per_product": 2
  }
}
```

## Store APIs

### Target (LOW friction)
- **Endpoint**: `https://redsky.target.com/redsky_aggregations/v1/web/pdp_client_v1`
- **Key**: Public key `eb2551e4accc14f38cc42d32fbc2b2ea`
- **Params**: `tcin`, `zip`, `state`, `latitude`, `longitude`
- **Returns**: Product info, price, `fulfillment.shipping_options[]`, `fulfillment.store_options[]`
- **Store-level**: Exact quantity per `location_id` (Target store)
- **Filter**: `seller_id == "target"` on shipping options

### Best Buy (LOW friction)
- **Endpoint**: `https://www.bestbuy.com/api/tcfb/v2/products/skus/{sku}`
- **Params**: `zip`, `include=fulfillment,pricing,availability,details`
- **Returns**: Pricing, `fulfillment.shipping`, `fulfillment.pickup`
- **Store-level**: Pickup availability per store
- **Filter**: `shipping.sellerId == "bestbuy"`

### Walmart (MEDIUM friction)
- **Endpoint**: GraphQL `https://www.walmart.com/api/graphql` or REST
- **Auth**: Session cookies may be needed
- **Returns**: Offers array with `sellerId` ("0" = Walmart first-party)
- **Filter**: `sellerId == "0"` on primary offer
- **Challenge**: Endpoint stability, authentication

### Costco (HIGH friction)
- **Endpoint**: Internal GraphQL API (requires logged-in session)
- **Auth**: Cookie jar + token refresh, `warehouse_id` mapped from ZIP
- **Returns**: Item availability per warehouse
- **Monitor**: 401/429 → Discord alert for auth expiry
- **Challenge**: Session management, warehouse ID mapping

## Triple Filter

Every API response passes through `triple_filter(raw_data, item, store)`:

1. **Seller filter**: First-party only (`target`, `bestbuy`, `walmart:0`, `costco`)
2. **Fulfillment filter**: `ship_to_home` or `pickup` (not marketplace shipping)
3. **Price filter**: `price <= max_price` (from `watch.json` or MSRP)

If any filter rejects, status becomes `out_of_stock` with reason logged.

## State Database (SQLite)

`cards/stock_state.sqlite` tracks per-URL:
- `last_status`, `last_price`, `last_check`, `last_flip` (timestamp of status change)
- `schema_hash` (hash of JSON structure keys — detects endpoint rot)
- `last_http_code`, `last_response_bytes` (detects empty 200s, soft bans)
- `store`

## Discord Notifications

Only on **state flip**: `out_of_stock` → `in_stock` (or `preorder`).
Reads webhook from `cards/config.json` → `discord_webhook_url`.
Sends embed with product name, store, price, direct link.

## Falsification Test (test_harness.py)

```bash
# Low friction tier (Target + Best Buy)
python3 test_harness.py --tier low --days 14 \
  --sku target:https://www.target.com/p/.../A-12345678 \
  --sku bestbuy:https://www.bestbuy.com/site/.../6543212.p

# Medium friction tier (Walmart + Costco)
python3 test_harness.py --tier medium --days 14 \
  --sku walmart:https://www.walmart.com/ip/.../123456789 \
  --sku costco:https://www.costco.com/.../123456.html
```

**Logs per poll to SQLite**: HTTP code, bytes, latency, schema hash, status, price, filter result, state flip.

**Falsifiers (any = NO-EVIDENCE):**
| Tier | Falsifier | Threshold |
|------|-----------|-----------|
| Low | Schema changes | >2 in 14 days |
| Low | False+ rate | >5% of polls |
| Low | Empty 200s / soft bans | >10% of polls |
| Medium | Costco cookie lifespan | <7 days |
| Medium | Warehouse ID stability | Rotates for same ZIP |
| Benchmark | Latency vs public Discord | Median > public +30s |
| Benchmark | Missed-drop rate | > public feed |

**PASS gate**: All three tiers falsifier=NO → build v1 framework.

## Testing

```bash
# Run unit tests (offline fixtures)
python3 -m unittest discover -s tests -v

# Parse a saved response
python3 stock_api.py parse tests/fixtures/target_response.json --url "https://www.target.com/p/.../A-12345678"
```

## Integration with card-skill

1. **Drop-in replacement**: `card-stock check` → `card-stock-api check` (same `watch.json` → `stock.json`)
2. **Downstream unchanged**: `card-snipe`, `card-budget`, `card-resale` read `stock.json` identically
3. **Fallback**: Stores without APIs (GameStop, Hobby Lobby) still use `card-stock` HTML parsing
4. **CLI compatibility**: Same `--dir`, `--json`, `--force` flags

## Files

```
card-stock-api/
├── SKILL.md              # this file
├── stock_api.py          # main entry point
├── clients/
│   ├── __init__.py       # get_client(store)
│   ├── target.py         # Target Redsky client
│   ├── bestbuy.py        # Best Buy tcfb client
│   ├── walmart.py        # Walmart client (placeholder)
│   └── costco.py         # Costco client (placeholder)
├── state.py              # StateDB (SQLite)
├── filters.py            # triple_filter()
├── notifier.py           # DiscordNotifier
└── test_harness.py       # 2-week falsification runner
```

## License

MIT. Forked from Jakeschincariol/card-skill (MIT).