# finalcapital · public shadow runs

**SHADOW RUN.** Shadow runs of the finalcapital model, published every day from the start date in the day-0
announcement, win or lose. They are not the backtest. Never compare or join them with the backtest
curves.

- **FC Core**: the full model (PREMIUMS + FORCED SELLING + WEEKEND).
- **FC Perps**: FORCED SELLING alone, with all the capital. It is published twice, with the same signals and the same orders, valued at
  two order books: **FC Perps · Hyperliquid** and **FC Perps · Deribit**.

**FORCED SELLING in FC Core is valued at the Deribit order book; FC Perps at the Hyperliquid order book (and, as a second series, at the
Deribit order book).**

Each run is shown as an **index, base 100 at the close of the day before the start**, with the day's % and the total %. Each figure comes in two versions:
central and prudent. No amounts are published.

## What is published every day
| File | What it is |
|---|---|
| `diario_publico.csv` | One row per run and day: index, day %, total % (central and prudent), notices, the day hash and the previous hash |
| `cuerpos/<day>.json` | The full body of the day. `sha256` of this file **is** the day hash: it holds the previous hash, the hash of the rule and of the code, the hash of each engine's own rule, the published figures and one salted hash per part of the day's full log (orders, signals, prices, state) |
| `cadena_huellas.csv` | The chain: day, hash, previous hash |
| `huellas/<day>.txt` and `.txt.ots` | The day hash, and its OpenTimestamps proof (anchored in Bitcoin) |
| `anuncio_dia0.json` | Day-0 announcement: start date, hash of the rule, of the code and of `verificar.py`. It was published before the first day, in X and in OpenTimestamps |
| `x/<day>.txt` | The exact text posted on X (@finalcapitalhq) |

The full daily log is **not** published: it holds the recipe. It is kept off this repository, and an auditor can be shown any day,
whole or by parts, under a confidentiality agreement. Each part has its own salt, so one engine can be shown without showing the
others. When a month closes, monthly aggregates are published.

## How to check
```bash
python3 -I verificar.py --publico .        # recomputes every day hash from its body, checks the chain, the day-0 announcement and the witnesses
ots verify huellas/<day>.txt.ots           # OpenTimestamps client: the hash existed before that Bitcoin block
```
`testigos.csv` holds each hash as it appeared on X and in the `.ots` file. Build your own copy from the X posts and run
`verificar.py` with it. It fails on any of these:
- a missing day or a truncated chain;
- a missing or different witness;
- a published figure that is not the hashed one;
- a rule or code different from the day-0 announcement;
- a change in an engine's own rule without a public notice;
- an X text or a `web_sombra.json` figure that is not the hashed one;
- a `verificar.py` that is not the one in the day-0 announcement (it prints its own sha256).

## Limits (read before reading the figures)
- **PREMIUMS** is a paper account scaled linearly to its share of the run. Lot sizes are not modelled. Each order is valued at the
  real order book: at the book price if it crosses. An order that does not cross never gains from the book: it stays at the model price
  if the far side of the book (ask for buys, bid for sells) was better, and goes to that far side if it was worse.
  Costs follow the fee schedule. A paper sub-engine that is switched off in the model is removed from the run. On the
  days it is active in the paper, it is removed by reconstruction, and an automatic notice marks those days.
- **WEEKEND** is measured on the real order book at the Friday snapshot, with fee schedule costs, and sized linearly. It is booked
  only at the Sunday settlement, so a fall during the weekend does not show until Sunday. If a weekend is never measured, it counts
  as zero in the central figure (with a public notice), and the prudent figure books its maximum loss.
- **FORCED SELLING** fills are simulated: no orders are sent.
  - In FC Core and FC Perps · Deribit, every order of the FORCED SELLING shadow (entries, partial fills, exits, liquidations and the
    daily rotation) is revalued at the recorded Deribit order book:
    - The book used is the one nearest in time, which can be up to 90 s before or after the order. It is swept to the order's size.
    - If that book does not reach the size, the best bid/ask of that second plus the measured cost for the size is used. If there is no
      measured cost, only what the book holds is filled. A bare best bid/ask only counts up to the size of the first level, and not at
      all if that size is unknown.
    - On top come the Deribit taker fee and the hourly Deribit funding, each hour charged once. An hour missing from the recorded
      funding is taken from the ticker's funding rate; if it is still missing, a notice says so and the prudent figure charges it at
      the day's highest rate.
    - The size swept is the shadow's own (1×). FC Perps · Deribit, which runs at twice that size, would face a somewhat worse book.
  - An order with no Deribit book at its time is filled at the first later Deribit price, both for entries and for exits. If none
    comes while the position exists, or the coin has no Deribit perpetual, the order does not count and a public notice says so. It is
    never filled with the other exchange's prices. If the shadow's own count of orders does not match, a notice says so.
  - A liquidation is treated as a market exit at Deribit. In the prudent figure it pays Deribit's liquidation fee, which already
    includes the taker fee. When the shadow knows the time of a liquidation only to the minute, the price is taken from the end of
    that minute, and the prudent figure uses the worst bid of the minute.
  - FC Perps · Hyperliquid is valued at the Hyperliquid order book.
- The model's BULL-only leg is not included.
- **The prudent figure is never above the central one.** If on some day it would be (for example, when the −60% pause stops only
  one of the two), it is capped at the central one and a notice says so. It changes three
  things:
  - FORCED SELLING: the worst of two cost tracks each day at Hyperliquid; at Deribit, the worse of (book sweep; best bid/ask plus
    measured cost) for each order, or only the part the book could fill, plus the liquidation fee on liquidations;
  - PREMIUMS: the worst of real-book and model prices each day;
  - WEEKEND: the maximum loss when a measurement is missing.
- A run is frozen if it falls 60% from its peak.
- **The hash of each engine's own rule** is taken from the code deployed at the end of the day. If that cannot be read, it is taken
  at sealing time, after the daily code update, and then a rule change can show one day early.
- **The hash proves the log was not changed after it was sealed** (around 09:30 UTC the next day) and that no day was cherry-picked.
  It does not prove what happened before sealing, and it does not prove that these fills would have happened in live trading.
