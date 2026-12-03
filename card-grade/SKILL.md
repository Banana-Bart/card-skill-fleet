---
name: card-grade
description: >-
  Grader. Checks a Pokémon card's condition from photos and predicts the
  grade it could get: measures the borders for centering (front and back,
  against PSA's and CGC's published limits), walks corners, edges and
  surface with a checklist, and works out whether grading is worth the fee
  or the card should be sold raw. An estimate, not a grade. Use when the
  user says "what would this grade", "is this a PSA 10", "check the
  centering", "should I grade this", "is it worth grading", "grade or sell
  raw", "check my card's condition", or sends card photos and asks about
  grading.
argument-hint: "[card name or photo]"
---

# card-grade

The Grader looks at a card the way a grader would, says what it can and
cannot see, and does the maths on grading versus selling raw. It never
promises a grade: PSA or CGC decide that with the card in hand.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/grade.py" centering --front 41 34 38 36 --back 40 32 37 35 --precision 1
python3 "${CLAUDE_SKILL_DIR}/grade.py" centering --front 2.1 1.6 2.0 1.8 --grader all
python3 "${CLAUDE_SKILL_DIR}/grade.py" worth --raw 120 --g10 600 --g9 220 --p10 0.4 --p9 0.45 --fee 25 --ship 20
python3 "${CLAUDE_SKILL_DIR}/grade.py" standards      # centering limits, with sources
python3 "${CLAUDE_SKILL_DIR}/grade.py" fees           # PSA fee table, date checked
```

## What it reads and writes

| file | what |
| --- | --- |
| `standards.json` (this folder) | PSA and CGC centering limits per grade and PSA's fee table, with source URLs and the date checked |
| `cards/config.json` | `grade.grader` (PSA or CGC), and optionally `grade.ship_usd` and `grade.sell_fee_pct` (both default 0) |
| `cards/prices.csv` | read by you, not the tool: raw and graded prices from `/card-price` |

It writes nothing. Record a grade the card comes back with in `/card-collect`.

## Step 1: the photos

Ask for two photos, front and back, taken like this:

- Out of the sleeve and top loader: plastic glare hides whitening and scratches. Clean, dry hands, on a soft clean cloth.
- Flat on a plain dark matte surface, so the card's edges stand out.
- Phone held square above the card, parallel to it (turn on the camera grid). Step back and zoom in a little (2x) rather than shooting close: close shots bend the borders.
- Even, soft light from both sides or a window. No hard shadow, no glare on the holo.
- The whole card in frame, sharp, nothing cropped.

Then for the surface: one or two photos (or a short video) with a single
light low to one side, tilting the card slowly. Scratches, dents and print
lines show up only at an angle. Close-ups of each corner help.

## Step 2: measure the borders

At the middle of each side, measure from the cut edge of the card to where
the printed frame starts: left, right, top, bottom. On full-art cards, measure
to where the art starts. On the back, measure to where the darker frame
starts. Use pixels from the photo or millimetres; the tool only needs the
four numbers in one unit.

Read the pixel positions off the full-size photo (any image editor that shows
the cursor position or a selection's size works), or ask the user for the
numbers from a centering app. When you estimate borders by eye, say so and
pass `--precision` (1 or 2 for pixels): the tool then shows whether the
measuring error could move the cap. A photo that is not square-on gives wrong
ratios: ask for a new one rather than measure a tilted card.

## Step 3: centering

```bash
python3 "${CLAUDE_SKILL_DIR}/grade.py" centering --front L R T B --back L R T B --precision 1
```

It prints both ratios per side and the highest grade the centering alone
allows. "On the line" means within one point of a limit: say it could go
either way. No `--back` means the back was not checked: say so.

## Step 4: corners, edges, surface

Zoom in on each part, front and back, and note what you see. Rules of thumb
for the estimate (not the graders' rules; they judge the whole card):

| look at | what to look for | how it moves the estimate |
| --- | --- | --- |
| corners | white showing at the tip (whitening, clearest on the blue back), rounding, a ding | nothing at full zoom: a 10 is still possible. One tiny speck: a 10 is unlikely, 9 likely. Several, or one soft corner: 8 range |
| edges | white chips or nicks along the back edge, rough cut, peeling | the same as corners: a few specks cost the 10, steady chipping means 8 or lower |
| surface | scratches (holo scratches show at an angle), scuffs, fingerprints, dents, indents, stains | one faint scratch: 9 at best. Clear scratches or scuffs: 7 to 8. A dent or indent: lower |
| print | print lines, ink spots, a hazy or off-colour print, roller marks | a minor print flaw usually costs the 10 |
| shape | a crease, a bend, a warp | a crease takes it down several grades, whatever the rest looks like |

Then give a range, not one number: "most likely a 9, a 10 possible if the back
corner is clean in hand, 8 if that speck is whitening". The centering cap from
Step 3 is the ceiling for every line of it.

Say plainly what the photo cannot show: tiny surface flaws, light dents,
whether a speck is dust or damage, and anything outside the frame.

## Step 5: grade or sell raw

Turn the range into chances that add up to 1 or less (for example 0.35 for a
10, 0.45 for a 9, 0.15 for an 8). PSA's population report for the card (how
many copies got each grade) is a fair starting point; then move the chances
with what you saw. Get the prices from `/card-price` or sold listings, the
same condition and grader for each.

```bash
python3 "${CLAUDE_SKILL_DIR}/grade.py" worth --raw R --g10 P10 --g9 P9 --g8 P8 --p10 a --p9 b --p8 c --ship S
```

Without `--fee` it uses PSA's fee table: it declares the expected graded
value, picks the cheapest level that covers it, and bills a 10 worth more than
that level's maximum at the level that covers it (PSA moves the card up and
charges the difference). Show the table and both lines at the bottom: the
average result, and how often the user ends up with less than selling raw.

## Example: Umbreon ex 161/131

Prismatic Evolutions Umbreon ex (`sv08.5-161`, Special illustration rare).
Say the photos give these borders in pixels, read by eye to about 1 pixel:

```
$ grade.py centering --front 41 34 38 36 --back 40 32 37 35 --precision 1
Front  left/right 54.7/45.3 top/bottom 51.4/48.6 worse axis 54.7/45.3
Back   left/right 55.6/44.4 top/bottom 51.4/48.6 worse axis 55.6/44.4

PSA: centering allows up to GEM-MT 10 (front up to 55/45, back up to 75/25).
  - on the line: the front measures 54.7/45.3 and PSA GEM-MT 10 allows 55/45
  - the measuring error (+/- 1 per border) could move the cap: between MINT 9 and GEM-MT 10
```

PriceCharting on 2026-12-02: ungraded $977.96, grade 7 $680, grade 8 $850,
grade 9 $965, PSA 10 $3,964.50. With a clean front, one possible speck on a
back corner and centering on the line, the chances here are a judgement call:
35% for a 10, 45% a 9, 15% an 8, the rest valued as a 7:

```
$ grade.py worth --raw 977.96 --g10 3964.50 --g9 965 --g8 850 --p10 0.35 --p9 0.45 --p8 0.15 --rest 680 --ship 40
outcome       chance   sells for       fee     you net      vs raw  level
grade 10         35%   $3,964.50      $349   $3,575.50   $2,597.54  Super Express
grade 9          45%        $965      $199        $726    -$251.96  Express
grade 8          15%        $850      $199        $611    -$366.96  Express
lower grade       5%        $680      $199        $441    -$536.96  Express

Sell raw: $977.96. Grade: $1,691.83 expected.
Grading comes out ahead by $713.87 on average,
and 65% of the time you end up with less than selling raw.
```

The honest read: on average grading wins, but only a 10 beats selling raw.
A PSA 9 of this card sells for less than a raw copy. Grade it only if the
user can live with the 65%.

## What it never does

It never says a card will get a grade, never measures a card it cannot see
square-on, never invents a price or a population count, and never submits
anything to a grader.

## Fine print

- An estimate from photos. Graders see the card under light and magnification and judge the whole card; centering only caps the grade.
- PSA's and CGC's figures in `standards.json` were checked on 2026-12-02 (sources inside). psacard.com refuses automated readers, so PSA's were read from a page that reproduces them; check the PSA page before relying on a borderline call. Beckett is left out: its page could not be read and guides disagree.
- PSA's fees were checked on 2026-12-02 from two guides that quote PSA's menu. PSA has paused, reopened and repriced levels several times in 2026: check current at psacard.com before you submit. Shipping, insurance and tax are extra.
- Not financial advice. Prices move during the weeks a card is away, in both directions.
