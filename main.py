# BTC Ledger bot: trend-following paper trader for ETH, SOL and RAY quoted in BTC.
#
# How it reads the market
# ------------------------
# The replay sends one closed 15-minute candle per line, each asset quoted in
# BTC (prices are integer strings in pBTC per whole unit; volume is always
# "0"). The bot keeps, per asset, the history of closes and two exponential
# moving averages of the close: a fast one and a slow one. It also keeps its
# own books, mirroring the replay's ledger in exact integers, so it knows its
# BTC balance, its quantities, and what total holdings (E) are worth at every
# decision: a buy's spend is a percent of E, and a buy the replay would reject
# for lack of BTC is never sent.
#
# Strategy, in one paragraph
# --------------------------
# Ride the trend, cut the loss. The bot only buys an asset whose fast average
# sits above its slow average while its recent momentum is positive, and only
# while it holds none of that asset; it buys a fixed share of total holdings.
# Once long it stays long while the trend holds, but it sells everything the
# moment the fast average falls back below the slow one, the close drops a set
# percentage under the best close seen since entry (a trailing stop), or the
# close falls a set percentage under the entry price (a hard stop). After an
# exit it waits a short cooldown before it may buy the same asset again, so a
# choppy stretch cannot make it buy and sell on every bar: each round trip
# costs 0.3% a side, and the score is the final BTC times one minus the worst
# drawdown, so churn and deep dips are both punished directly.
#
# Protocol (agent-fun/btc-ledger/v1)
# ----------------------------------
# One JSON line in per candle, exactly one JSON decision line out before the
# next line is read: {"action":"hold"} or {"action":"buy","pct":N} or
# {"action":"sell","pct":N} with N a whole number from 20 to 100. Read stdin
# until it closes, then exit. Nothing else is written to stdout; nothing is
# read from anywhere else (no network, no files, no environment).
#
# Laid out like an entrant's repository: the grader runs
# `python3 -P -s /bot/main.py` with this directory mounted at /bot.

import json
import math
import sys

# ---------------------------------------------------------------- parameters
PARAMS = {
    "fast_span": 12,      # bars in the fast EMA of the close (~3 h)
    "slow_span": 24,      # bars in the slow EMA of the close (~6 h)
    "mom_bars": 4,        # bars of recent momentum checked before buying
    "mom_min": 0.01,      # buy only if close is this far above the close mom_bars ago
    "buy_pct": 30,        # percent of total holdings spent on each entry
    "trail_pct": 0.05,    # trailing stop: sell if close falls this far under the peak since entry
    "stop_pct": 0.02,     # hard stop: sell if close falls this far under the entry price
    "cooldown_bars": 4,   # bars to wait after an exit before buying the same asset again
}

STEP_MS = 15 * 60_000
PBTC = 10 ** 12
START_PBTC = PBTC
FEE_BPS = 30
BPS = 10_000
HOLD = {"action": "hold"}
UNIVERSE = ("ETH", "SOL", "RAY")


def _after_fee(x):
    return (x * (BPS - FEE_BPS)) // BPS


def _value(qty, price):
    return (qty * price) // PBTC


class AssetState:
    """One asset's price history, trend averages, position and pending order."""

    __slots__ = ("closes", "ema_fast", "ema_slow", "qty", "pending",
                 "entry_close", "peak_close", "last_exit_bar", "bar")

    def __init__(self):
        self.closes = []          # closes, oldest first, as floats (signal only)
        self.ema_fast = None
        self.ema_slow = None
        self.qty = 0              # filled quantity, in 10^-12 units
        self.pending = None       # None or ("buy", spend_pbtc, t) / ("sell", qty, t)
        self.entry_close = 0      # close at the bar the position was entered (fill bar)
        self.peak_close = 0       # best close since entry
        self.last_exit_bar = -10 ** 9
        self.bar = -1             # index of the latest bar seen

    def pending_sell_qty(self):
        if self.pending is not None and self.pending[0] == "sell":
            return self.pending[1]
        return 0

    def is_long(self):
        return self.qty - self.pending_sell_qty() > 0

    def has_pending_buy(self):
        return self.pending is not None and self.pending[0] == "buy"


class Bot:
    """The trader: exact-integer books plus a per-asset trend state."""

    def __init__(self, params=None):
        p = dict(PARAMS)
        if params:
            p.update(params)
        self.p = p
        self.btc = START_PBTC
        self.latest = {}          # asset -> latest close, integer pBTC
        self.assets = {a: AssetState() for a in UNIVERSE}
        self.step_t0 = None

    # -- books -----------------------------------------------------------
    def total_holdings(self):
        """E: BTC balance plus every filled position at its latest close."""
        e = self.btc
        for a, st in self.assets.items():
            if st.qty > 0:
                e += _value(st.qty, self.latest[a])
        return e

    def available_btc(self):
        """BTC free for a new buy: balance less the spend of buys still waiting."""
        reserved = 0
        for st in self.assets.values():
            if st.pending is not None and st.pending[0] == "buy":
                reserved += st.pending[1]
        return self.btc - reserved

    def _resolve_pending(self, asset, t, open_):
        """A pending order for this asset filled at this candle's open when this
        is the very next step; otherwise it was rejected (no candle) and lapses."""
        st = self.assets[asset]
        if st.pending is None:
            return
        side, amount, decided_t = st.pending
        st.pending = None
        if t != decided_t + STEP_MS:
            return  # rejected: the asset had no candle at the next step
        if side == "buy":
            qty = (_after_fee(amount) * PBTC) // open_
            if qty > 0:
                self.btc -= amount
                st.qty += qty
                st.entry_close = open_
                st.peak_close = open_
        else:
            gross = _value(amount, open_)
            self.btc += _after_fee(gross)
            st.qty -= amount
            if st.qty <= 0:
                st.qty = 0
                st.last_exit_bar = st.bar

    # -- signal ----------------------------------------------------------
    def _update_trend(self, st, close):
        """Feed one close into the EMAs; returns (fast, slow) or (None, None)."""
        p = self.p
        st.closes.append(float(close))
        kf = 2.0 / (p["fast_span"] + 1)
        ks = 2.0 / (p["slow_span"] + 1)
        if st.ema_fast is None:
            st.ema_fast = float(close)
            st.ema_slow = float(close)
        else:
            st.ema_fast += kf * (float(close) - st.ema_fast)
            st.ema_slow += ks * (float(close) - st.ema_slow)
        if len(st.closes) < p["slow_span"]:
            return None, None
        return st.ema_fast, st.ema_slow

    def decide(self, line):
        """One candle line in, one decision dict out."""
        try:
            c = json.loads(line)
        except (ValueError, RecursionError):
            return HOLD
        if not isinstance(c, dict):
            return HOLD
        asset, t = c.get("asset"), c.get("t")
        open_, close = c.get("open"), c.get("close")
        if asset not in self.assets or type(t) is not int:
            return HOLD
        if not (isinstance(open_, str) and open_.isdigit()
                and isinstance(close, str) and close.isdigit()):
            return HOLD
        if len(open_) > 20 or len(close) > 20:
            return HOLD
        o, k = int(open_), int(close)
        if o <= 0 or k <= 0:
            return HOLD

        st = self.assets[asset]
        st.bar += 1
        self.latest[asset] = k
        self._resolve_pending(asset, t, o)
        fast, slow = self._update_trend(st, k)
        p = self.p

        if fast is None:
            return HOLD

        # While long, keep the trailing peak fresh.
        if st.is_long():
            if k > st.peak_close:
                st.peak_close = k

        # --- exit: trend flipped, trailing stop, or hard stop -------------
        if st.is_long() and st.pending is None:
            fell_from_peak = st.peak_close > 0 and k < st.peak_close * (1.0 - p["trail_pct"])
            fell_from_entry = st.entry_close > 0 and k < st.entry_close * (1.0 - p["stop_pct"])
            if fast < slow or fell_from_peak or fell_from_entry:
                qty = st.qty
                st.pending = ("sell", qty, t)
                return {"action": "sell", "pct": 100}

        # --- entry: uptrend plus positive recent momentum -----------------
        if not st.is_long() and not st.has_pending_buy() and st.pending is None:
            if fast > slow and st.bar - st.last_exit_bar >= p["cooldown_bars"]:
                n = p["mom_bars"]
                if len(st.closes) > n:
                    mom = st.closes[-1] / st.closes[-1 - n] - 1.0
                    if mom >= p["mom_min"]:
                        want = (self.total_holdings() * p["buy_pct"]) // 100
                        if 0 < want <= self.available_btc():
                            st.pending = ("buy", want, t)
                            return {"action": "buy", "pct": p["buy_pct"]}
        return HOLD


def main():
    """Answer every line on stdin with one decision line on stdout, flushed at
    once, until end of input."""
    bot = Bot()
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(bot.decide(line), separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
