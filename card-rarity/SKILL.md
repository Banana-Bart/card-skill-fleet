---
name: card-rarity
description: >-
  Rarity Checker. Spots the chase cards in any Pokémon TCG set: finds the rare
  tiers on TCGdex (special illustration rares, hyper rares, ultra rares and
  the rest), prices every card in them from TCGplayer market data, flags the
  secret rares numbered above the set count, ranks the top chase cards, and
  works out the expected value of a pack from published pull-rate estimates.
  Use when the user says "what are the chase cards", "most valuable cards in
  Prismatic Evolutions", "is this set worth opening", "pull rates", "what's a
  pack worth", "which cards should I hunt", or when /card-scout needs chase_usd.
argument-hint: "[set id, e.g. sv08.5]"
---

# card-rarity

The Rarity Checker answers two questions about a set: which cards are the
chase, and what an average pack is worth in those cards. It reads public price
data and does arithmetic. It does not open packs, predict pulls or buy anything.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/chase.py" tiers sv08.5                # cards per rare tier, no prices
python3 "${CLAUDE_SKILL_DIR}/chase.py" set sv08.5 --top 10         # the chase cards, ranked
python3 "${CLAUDE_SKILL_DIR}/chase.py" set me06 --tiers "Special illustration rare" "Mega Hyper Rare"
python3 "${CLAUDE_SKILL_DIR}/chase.py" ev sv08.5 --rates "${CLAUDE_SKILL_DIR}/rates.example.json" --pack-price 4.99
```

Every command takes `--dir` (default `cards`), `--json` and `--refresh`.

## What it reads and writes

| file | what |
| --- | --- |
| TCGdex `/v2/en/sets/{id}` | the set: name, release date, official card count |
| TCGdex `/v2/en/cards?set.id=eq:{id}&rarity=eq:{tier}` | the cards in one rarity tier |
| TCGdex `/v2/en/cards/{id}` | each card's prices: TCGplayer (USD) and Cardmarket (EUR) |
| `rates.example.json` (this folder) | pull-rate ESTIMATES for Prismatic Evolutions, with the source |
| `cards/cache/tcgdex/` | set and tier lists kept 7 days, card prices 24 hours |

It writes nothing else. Pricing a set costs one request per rare card the first
time (about 80 for Prismatic Evolutions, half a minute), then comes from the cache.

## Step 1: find the set id

Set ids are TCGdex's: `sv08.5` is Prismatic Evolutions, `me06` is Delta Reign.
`/card-scout` (`scout.py sets`) lists the newest ones, and
`https://api.tcgdex.net/v2/en/sets` lists them all. TCGdex knows released sets
only. For a set that is not out yet, check the comparable previous set and say
that is what you did.

## Step 2: the chase cards

Run `set`. It looks at every tier above Rare by default (TCGdex's own names:
"Mega Hyper Rare", "Hyper rare", "Special illustration rare", "Illustration
rare", "Ultra Rare", "ACE SPEC Rare", "Double rare" and the rest) and ranks
the cards by TCGplayer market price. The price is the holofoil print if there
is one, else normal, else reverse holo. SECRET marks a card numbered above the
set's official count (161/131). For older sets with other tier names, pass
`--tiers` (the list is at `https://api.tcgdex.net/v2/en/rarities`).

Show the top cards with their price, number and tier, the date the prices are
from, and say that market price is a recent sales average, not what the user
would net after fees.

## Step 3: what a pack is worth

```bash
python3 "${CLAUDE_SKILL_DIR}/chase.py" ev sv08.5 --rates rates.json --pack-price 4.99
```

Expected value per pack = the sum over tiers of (chance of that tier in a pack) x
(average market price of the cards in it). Nobody publishes official pull rates.
`rates.example.json` holds community ESTIMATES for Prismatic Evolutions from a
1,200-pack count, with the source URL. Rates are set-specific: for another set,
copy the file, find a published count for that set (name the source and the
sample size), and use `null` for any tier with no published rate. The tool
leaves those tiers out and says so.

## Worked example (real output, 2 December 2026)

`set sv08.5 --top 10`:

```
Prismatic Evolutions (sv08.5), released 2025-01-17: 131 official cards + 49 numbered above (180 in all)
Rare tiers on TCGdex: Hyper rare 5, Special illustration rare 32, Ultra Rare 12, ACE SPEC Rare 6, Double rare 25
Top 10 by TCGplayer market price (USD), via TCGdex, prices updated 2026-12-02

   #  card          name                       rarity                     number     market $
   1  sv08.5-161    Umbreon ex                 Special illustration rare  161/131    1,077.81  SECRET
   2  sv08.5-156    Sylveon ex                 Special illustration rare  156/131      340.32  SECRET
   3  sv08.5-144    Leafeon ex                 Special illustration rare  144/131      236.42  SECRET
   4  sv08.5-150    Glaceon ex                 Special illustration rare  150/131      206.79  SECRET
   5  sv08.5-155    Espeon ex                  Special illustration rare  155/131      206.00  SECRET
   6  sv08.5-149    Vaporeon ex                Special illustration rare  149/131      184.33  SECRET
   7  sv08.5-146    Flareon ex                 Special illustration rare  146/131      156.89  SECRET
   8  sv08.5-167    Eevee ex                   Special illustration rare  167/131      140.20  SECRET
   9  sv08.5-153    Jolteon ex                 Special illustration rare  153/131      137.77  SECRET
  10  sv08.5-162    Roaring Moon ex            Special illustration rare  162/131      130.71  SECRET
```

`ev sv08.5 --rates rates.example.json --pack-price 4.99`:

```
  tier                       cards priced      avg $    1 in  EV $/pack
  Special illustration rare     32     32     107.53      45      2.389
  Hyper rare                     5      5      13.09     180      0.073
  Ultra Rare                    12     12       0.66      13      0.051
  ACE SPEC Rare                  6      6       0.37      21      0.018
  Double rare                   25     25       1.89       ?   left out
  total (these tiers only)                                        2.53

Pack price $4.99: the hits average $2.53 a pack, 51% of what you pay.
Left out: Double rare (no published rate)
```

Read it plainly: on these estimates, the hits in an average Prismatic
Evolutions pack are worth about half its price, and almost all of that is the
1-in-45 special illustration rare, mostly the one Umbreon ex. Most packs hold
no hit at all.

Delta Reign (`set me06 --top 5`) for comparison: Mega Rayquaza ex special
illustration rare $302.85, Mega Rayquaza ex Mega Hyper Rare $210.92, Raikou ex
special illustration rare $100.66. That $302.85 is the `chase_usd` signal
`/card-scout` uses for the next set.

## What it never does

- It never calls pull-rate estimates official, and never promises a pack, a box or a case holds a
  given card.
- It never invents a price: a card TCGdex cannot price is listed as "no price" and left out of
  the averages.
- It never buys anything and never works around a 403 or 429 from TCGdex.

## Fine print

- Expected value is an average over many packs. The typical pack is worth far less than the
  average, and in the example above the average itself is about half the pack price. Not
  financial advice.
- Market price is TCGplayer's recent sales average via TCGdex (Cardmarket in euros is there too).
  It is not what you net after marketplace fees, postage and grading. Check the live listing.
- Pull rates in `rates.example.json` are community ESTIMATES from January 2025; bigger samples
  can move them. Check the source before relying on them.
- Not affiliated with The Pokémon Company, Nintendo, TCGdex, TCGplayer or Cardmarket. Pokémon and
  the Pokémon TCG are trademarks of their owners, named here only to say what the data is about.
