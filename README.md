# btc-ledger-bot

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![Rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/kikaymalla93-bot/btc-ledger-bot/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![Reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/kikaymalla93-bot/btc-ledger-bot/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

Paper-trading bot for the make.fun **BTC Ledger** bounty: it starts with 1 BTC
of paper money and trades ETH, SOL and RAY against BTC on 15-minute candles
quoted in BTC, paying a 0.3% fee per trade. Scored on the BTC it finishes with
times one minus its worst drawdown.

## Strategy

Trend-following with hard risk control, one asset at a time:

- **Enter** only when the fast EMA (12 bars, ~3 h) of the close sits above the
  slow EMA (24 bars, ~6 h) **and** the close is at least 1% above the close
  4 bars ago. Each entry spends 30% of total holdings.
- **Exit everything** when the fast EMA falls back below the slow one, when
  the close drops 5% under the best close since entry (trailing stop), or
  when it drops 2% under the entry price (hard stop).
- **Cooldown** of 4 bars after an exit before the same asset may be bought
  again, so chop cannot make it buy and sell on every bar.

The bot keeps its own books in exact integers, mirroring the replay ledger,
so it always knows its BTC balance, positions and total holdings — it never
sends a buy the replay would reject for lack of BTC. See `STRATEGY.md` for
the full write-up.

Practice-window backtest (288 steps, 1–4 Dec 2026, local replay of the kit
dataset): **score 1.0490 BTC, final 1.0680 BTC, worst drawdown 1.78%,
7 trades** — versus 1.0000 for holding and 0.6209 for the kit's momentum
baseline. On a mirrored (down-trending) copy of the same window it still
scores 0.9451 with a 2.82% drawdown, so the exits do their job when the
market turns.

## Run

```sh
python3 main.py < candles.ndjson
```

The bot reads one candle JSON line per line on stdin and writes exactly one
decision line (`{"action":"hold"}`, `{"action":"buy","pct":N}` or
`{"action":"sell","pct":N}`) on stdout per line, then exits at end of input.
Standard library only, no network, no files, no configuration.

## Files

- `main.py` — the bot (entrypoint).
- `STRATEGY.md` — how the bot decides.
- `LICENSE` — MIT.
