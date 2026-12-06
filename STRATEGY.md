# STRATEGY.md — btc-ledger-bot

## What the bot trades

ETH, SOL and RAY against BTC, on the replay's 15-minute candles quoted in BTC
(prices are integer strings in pBTC per whole unit; volume is always "0";
only open and close ever fill or mark). It starts with 1 BTC of paper money,
pays 0.3% per trade, and every trade is at least 20% of total holdings. The
score is final BTC × (1 − worst drawdown), so both giving back gains and
churning fees are punished directly.

## The idea

Alts drift against BTC in multi-hour trends, and a 15-minute bar moves only
~0.3% on average, so the bot trades the trend, not the noise: it gets in
only when the trend is already established and strong, rides it while it
lasts, and gets out whole the moment the trend breaks or the position slips
too far from its best. It never averages down and never re-enters a choppy
asset immediately after being stopped out.

## Entry (per asset, independently)

All three must hold, and the bot must hold none of the asset and have no buy
waiting for it:

1. **Trend:** fast EMA of the close (12 bars, ~3 h) above slow EMA (24 bars,
   ~6 h).
2. **Momentum:** close at least 1% above the close 4 bars ago.
3. **Cooldown:** at least 4 bars since this asset's last exit.

Then it buys **30% of total holdings** (E = BTC balance + positions at latest
close). Thirty percent keeps at most three positions affordable from 1 BTC
while leaving enough BTC free that a buy is never rejected for lack of funds.

## Exit (per asset)

While long, it sells **100%** (the whole position) on the first of:

1. **Trend flip:** fast EMA falls below slow EMA.
2. **Trailing stop:** close 5% under the best close seen since entry.
3. **Hard stop:** close 2% under the entry price.

A sell decided on a bar fills at the next bar's open, so the exit is always
one bar behind the signal — the stops are sized with that lag in mind.

## Books

The bot mirrors the replay's ledger in exact integers: BTC balance,
quantities, latest closes, and pending orders (a buy decided on a bar fills
at the next bar's open; if the asset's next line is later than one step, the
order lapsed and nothing changed). It computes total holdings itself and
checks a buy's spend against free BTC before sending it, so it never sends
an order the replay would reject for insufficient BTC. Prices are compared
as integers; only the EMA/momentum signal uses floats, and it is fully
deterministic — the bot gives the same answer on every run.

## Why this shape

- **Few trades, on purpose.** Each round trip costs ~0.6% in fees. On the
  practice window the bot trades 7 times in 288 steps; the kit's
  candle-momentum baseline trades 440 times and scores 0.62.
- **Drawdown is half the score.** The trailing and hard stops cap how far a
  losing position can drag the equity curve; the trend filter keeps the bot
  in BTC while alts fall.
- **No fitted magic.** The parameters (12/24-bar EMAs, 1% momentum over
  4 bars, 30% sizing, 5%/2% stops) sit in the middle of a broad plateau
  that scores 1.04–1.05 on the practice window and stays above 0.94 on a
  mirrored down-trending copy of it, rather than at a sharp peak tuned to
  one window.

## Practice-window result (local replay of the kit dataset, 288 steps)

Score **1.0490 BTC** (final 1.0680 BTC, worst drawdown 1.78%, 7 trades).
Hold scores 1.0000; the kit momentum baseline 0.6209.
