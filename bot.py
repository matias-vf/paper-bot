#!/usr/bin/env python3
"""Paper-trading bot. Simulated money only: it never talks to a broker.

It reads free Yahoo prices, opens and closes positions in its own ledger
(state.json), and reinvests: every trade is sized from the current equity.

  python bot.py tick                 # one pass: manage open positions, then look for entries
  python bot.py loop --every 300     # tick every 5 minutes until stopped
  python bot.py report               # write report.md from the ledger
  python bot.py selftest             # check the exit logic offline

Markets:
  crypto  BTC, ETH, SOL (24/7): 15-minute trend breakout, stop under the last 8 bars, target 2R
  stocks  liquid US names: 15-minute opening-range breakout, stop at the range midpoint,
          target 2R, flat by 15:55 New York

Risk: RISK_PCT of equity per trade, at most MAX_OPEN positions, no new entries once the
day is down DAILY_LOSS_PCT, no leverage (notional never exceeds cash).
"""
import argparse
import datetime as dt
import json
import os
import sys
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "state.json")
TRADES = os.path.join(HERE, "trades.jsonl")
REPORT = os.path.join(HERE, "report.md")
NEWS = os.path.join(HERE, "news.md")
OVERRIDES = os.path.join(HERE, "overrides.json")

CFG = {
    "start_cash": 110.0,
    # what to trade and the risk per trade come from validation/selection.json (the validator's pick)
    "max_open": 3,
    "daily_loss_pct": 0.20,    # no new entries once equity is 20% under the day's start
    "min_notional": 5.0,
    "flat_by": "15:55",        # only for positions opened by the old stock rule
}
cfg_path = os.path.join(HERE, "config.json")
if os.path.exists(cfg_path):
    with open(cfg_path, encoding="utf-8") as fh:
        CFG.update(json.load(fh))


# ---------------------------------------------------------------- time

def ny_offset(utc):
    """Hours from UTC to New York: -4 in summer time, -5 otherwise (US rules since 2007)."""
    y = utc.year
    march = dt.datetime(y, 3, 8 + (6 - dt.date(y, 3, 8).weekday()) % 7, 7)   # 2nd Sunday, 2:00 EST
    nov = dt.datetime(y, 11, 1 + (6 - dt.date(y, 11, 1).weekday()) % 7, 6)   # 1st Sunday, 2:00 EDT
    return -4 if march <= utc.replace(tzinfo=None) < nov else -5


def ny_now(utc=None):
    utc = utc or dt.datetime.now(dt.timezone.utc)
    return utc.replace(tzinfo=None) + dt.timedelta(hours=ny_offset(utc))


def hm(s):
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def stock_session_open(ny):
    # shortcut: weekends only, no NYSE holiday calendar; add one before trading near holidays
    return ny.weekday() < 5 and hm("09:30") <= ny.hour * 60 + ny.minute < hm("16:00")


# ---------------------------------------------------------------- data

def bars(sym, interval, rng):
    # query2 first, query1 if Yahoo refuses (cloud runners sometimes get a 429)
    for attempt, host in enumerate(["query2", "query1", "query1"]):
        url = "https://%s.finance.yahoo.com/v8/finance/chart/%s?interval=%s&range=%s" % (host, sym, interval, rng)
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 paper-bot"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                res = json.load(r)["chart"]["result"][0]
            break
        except Exception:
            if attempt == 2:
                raise
            time.sleep(3)
    q = res["indicators"]["quote"][0]
    out = []
    for i, t in enumerate(res.get("timestamp") or []):
        o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
        if None not in (o, h, l, c):
            out.append({"t": t, "o": o, "h": h, "l": l, "c": c})
    return out


def completed(bs, seconds, now_ts):
    return [b for b in bs if b["t"] + seconds <= now_ts]


# ---------------------------------------------------------------- ledger

def load():
    if os.path.exists(STATE):
        with open(STATE, encoding="utf-8") as fh:
            return json.load(fh)
    return {"cash": CFG["start_cash"], "positions": [], "closed": [], "day": {}, "last_signal": {}}


def save(st):
    with open(STATE, "w", encoding="utf-8") as fh:
        json.dump(st, fh, indent=2)


def log(event):
    event["at"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")
    with open(TRADES, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(event) + "\n")
    print("  %s" % json.dumps(event))


def value(pos, price):
    """What the position is worth in cash. A short keeps its notional as collateral (no leverage)."""
    if pos.get("side", 1) > 0:
        return pos["qty"] * price
    return pos["qty"] * (2 * pos["entry"] - price)


def equity(st, prices):
    return st["cash"] + sum(value(p, prices.get(p["sym"], p["entry"])) for p in st["positions"])


# ---------------------------------------------------------------- exits

def walk_exit(pos, bs):
    """First bar after entry that hits the stop or the target. Stop wins a tie (conservative);
    a gap through a level fills at the bar's open."""
    long = pos.get("side", 1) > 0
    for b in bs:
        if b["t"] < pos["entry_bar_t"]:
            continue
        if long and b["l"] <= pos["stop"]:
            return min(b["o"], pos["stop"]), "stop", b["t"]
        if not long and b["h"] >= pos["stop"]:
            return max(b["o"], pos["stop"]), "stop", b["t"]
        if long and b["h"] >= pos["target"]:
            return max(b["o"], pos["target"]), "target", b["t"]
        if not long and b["l"] <= pos["target"]:
            return min(b["o"], pos["target"]), "target", b["t"]
    return None


def close(st, pos, price, why):
    st["cash"] += value(pos, price)
    pnl = pos["qty"] * (price - pos["entry"]) * pos.get("side", 1)
    st["positions"].remove(pos)
    rec = dict(pos, exit=round(price, 6), exit_why=why, pnl=round(pnl, 4))   # keeps the entry reason in "why"
    st["closed"].append(rec)
    log({"event": "close", "sym": pos["sym"], "exit": round(price, 6), "why": why, "pnl": round(pnl, 4)})


def held_bars(pos, now_ts):
    """Completed 1h bars since entry. Positions opened before this fix have no entry_ts: calendar hours (exact for 24/7 markets)."""
    if "entry_ts" not in pos:
        return (now_ts - (pos["expires"] - 48 * 3600)) // 3600 if "expires" in pos else 0
    try:
        return sum(1 for b in completed(bars(pos["sym"], "1h", "30d"), 3600, now_ts) if b["t"] >= pos["entry_ts"])
    except Exception:
        return 0                                         # no data: keep the position, retry next tick


def manage(st, now_ts, ny, prices):
    for pos in list(st["positions"]):
        try:
            bs = bars(pos["sym"], "5m", "1d" if pos["market"] == "stock" else "5d")
        except Exception as e:
            print("  %s: no data (%s), position kept" % (pos["sym"], e))
            continue
        if not bs:
            continue
        prices[pos["sym"]] = bs[-1]["c"]
        hit = walk_exit(pos, bs)  # the live bar counts too: a stop that traded is a stop
        if hit:
            close(st, pos, hit[0], hit[1])
        elif held_bars(pos, now_ts) >= 48:   # the validated max_hold is 48 hourly BARS, not 48 calendar hours
            close(st, pos, bs[-1]["c"], "max hold (48 bars)")
        elif pos["market"] == "stock" and (ny.hour * 60 + ny.minute >= hm(CFG["flat_by"]) or not stock_session_open(ny)):
            close(st, pos, bs[-1]["c"], "flat by close")


# ---------------------------------------------------------------- entries

SELECTION = os.path.join(HERE, "validation", "selection.json")


def signals(now_ts):
    """Yields (pick, signal) for every strategy in the validator's ranking (validation/selection.json,
    best first) whose market is open now (a completed hourly bar in the last 3 hours) and whose causal
    signal function fires on the latest completed bar. A closed or silent market never hides the
    next one. Nothing outside the ranking is traded."""
    if not os.path.exists(SELECTION):
        return
    with open(SELECTION, encoding="utf-8") as fh:
        sel = json.load(fh)
    if not sel.get("pick"):      # no pick = validator log broken or nothing tradeable
        return
    from quant import generator
    for pick in sel.get("ranking") or [sel["pick"]]:
        st = next((s for s in generator.STRATEGIES if s["name"] == pick["strategy"]), None)
        if st is None or generator.version(st) != pick["version"]:   # code changed since it was judged: blocked
            print("  %s changed since validation: blocked" % pick["strategy"])
            continue
        try:
            bs = completed(bars(pick["market"], "1h", "730d"), 3600, now_ts)
        except Exception as e:                               # one failed download must not hide the rest
            print("  %s: no data (%s)" % (pick["market"], e))
            continue
        if not bs or now_ts - bs[-1]["t"] > 3 * 3600:        # last bar started over 3 h ago: market closed
            print("  %s %s: market closed" % (pick["strategy"], pick["market"]))
            continue
        sig = st["fn"](bs, pick["params"])[-1] if len(bs) > 300 else None
        if sig:
            side, stop, target = sig
            yield pick, {"signal_t": bs[-1]["t"], "side": side, "stop": stop, "target": target,
                         "why": "%s %s (%s, %s) on the 1h close %.4f" % (pick["strategy"], json.dumps(pick["params"], sort_keys=True),
                                                                      pick["verdict"], pick["version"], bs[-1]["c"])}


def try_entries(st, now_ts, ny, prices):
    today = ny.date().isoformat()
    eq = equity(st, prices)
    if st["day"].get("date") != today:
        st["day"] = {"date": today, "start_equity": round(eq, 4)}
    if eq < st["day"]["start_equity"] * (1 - CFG["daily_loss_pct"]):
        print("  daily loss limit reached: no new entries today")
        return
    if len(st["positions"]) >= CFG["max_open"]:
        return
    ov = {}
    if os.path.exists(OVERRIDES):   # written by review.py after every 5 closed trades
        with open(OVERRIDES, encoding="utf-8") as fh:
            ov = json.load(fh)
    for pick, sig in signals(now_ts):                # best-ranked first; the first one that can be taken is taken
        sym, name = pick["market"], pick["strategy"]
        if name in ov.get("paused", []) or sym in {p["sym"] for p in st["positions"]} or st["last_signal"].get(sym) == sig["signal_t"]:
            continue
        side = sig["side"]
        price = bars(sym, "1m", "1d")[-1]["c"]          # fill at the latest price
        risk_per_unit = (price - sig["stop"]) * side
        if risk_per_unit <= 0 or (sig["target"] - price) * side <= 0:   # price already past a level
            continue
        qty = (eq * pick["risk_pct"] * ov.get("risk_scale", {}).get(name, 1.0)) / risk_per_unit
        qty = min(qty, st["cash"] * 0.98 / price)        # no leverage
        if qty * price < CFG["min_notional"]:
            continue
        st["cash"] -= qty * price
        pos = {"sym": sym, "market": name, "version": pick["version"], "verdict": pick["verdict"], "side": side,
               "qty": round(qty, 8), "entry": price, "stop": round(sig["stop"], 6), "target": round(sig["target"], 6),
               "entry_bar_t": int(now_ts) // 300 * 300, "entry_ts": int(now_ts), "expires": int(now_ts) + 48 * 3600,   # expires: legacy field
               "opened": ny.strftime("%Y-%m-%d %H:%M ET"), "why": sig["why"]}
        st["positions"].append(pos)
        st["last_signal"][sym] = sig["signal_t"]
        prices[sym] = price
        log({"event": "open", "sym": sym, "market": name, "side": side, "qty": pos["qty"], "entry": round(price, 6),
             "stop": pos["stop"], "target": pos["target"], "risk_usd": round(qty * risk_per_unit, 2), "why": sig["why"]})
        if len(st["positions"]) >= CFG["max_open"]:
            break


# ---------------------------------------------------------------- commands

def tick():
    now_ts = time.time()
    ny = ny_now()
    st = load()
    prices = {}
    print("tick %s" % ny.strftime("%Y-%m-%d %H:%M ET"))
    manage(st, now_ts, ny, prices)
    try_entries(st, now_ts, ny, prices)
    st["equity"] = round(equity(st, prices), 4)
    st["updated"] = ny.strftime("%Y-%m-%d %H:%M ET")
    save(st)
    report(st)
    try:
        news(st)
    except Exception as e:   # news must never break a tick
        print("  news failed: %s" % e)
    print("equity %.2f USD (start %.2f), cash %.2f, open %d" % (st["equity"], CFG["start_cash"], st["cash"], len(st["positions"])))


def report(st=None):
    st = st or load()
    eq = st.get("equity", st["cash"])
    wins = [t for t in st["closed"] if t["pnl"] > 0]
    lines = ["# Paper bot report", "",
             "Simulated money on Yahoo prices; no broker, no real orders. Updated %s." % st.get("updated", "-"), "",
             "| | |", "| --- | --- |",
             "| Start | %.2f USD |" % CFG["start_cash"],
             "| Equity | %.2f USD (%+.1f%%) |" % (eq, 100 * (eq / CFG["start_cash"] - 1)),
             "| Cash | %.2f USD |" % st["cash"],
             "| Closed trades | %d (%d won) |" % (len(st["closed"]), len(wins)), "",
             "## Open", "", "| symbol | market | qty | entry | stop | target | opened | why |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    lines += ["| %s | %s | %.6g | %.4f | %.4f | %.4f | %s | %s |" % (p["sym"], p["market"], p["qty"], p["entry"], p["stop"],
              p["target"], p["opened"], p["why"]) for p in st["positions"]]
    lines += ["", "## Closed", "", "| symbol | entry | exit | why | P&L USD | opened |",
              "| --- | --- | --- | --- | --- | --- |"]
    lines += ["| %s | %.4f | %.4f | %s | %+.2f | %s |" % (t["sym"], t["entry"], t["exit"], t["why"], t["pnl"], t["opened"])
              for t in st["closed"]]
    with open(REPORT, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


def news(st):
    """Writes news.md: latest Yahoo headlines for every market the bot trades or holds. Information
    only: no strategy reads it, so a headline can never move an order the validator did not judge."""
    syms = [p["sym"] for p in st["positions"]]
    if os.path.exists(SELECTION):
        with open(SELECTION, encoding="utf-8") as fh:
            syms += [p["market"] for p in json.load(fh).get("ranking", [])]
    lines = ["# Market news", "", "Headlines for the markets the bot trades. Informational only: not used for any decision.", ""]
    for sym in dict.fromkeys(syms):
        q = {"BTC-USD": "Bitcoin", "ETH-USD": "Ethereum"}.get(sym, sym)   # Yahoo finds no news for the -USD tickers
        url = "https://query2.finance.yahoo.com/v1/finance/search?q=%s&newsCount=5&quotesCount=0" % urllib.parse.quote(q)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 paper-bot"}), timeout=20) as r:
                items = json.load(r).get("news", [])
        except Exception as e:
            lines += ["## %s" % sym, "", "no news (%s)" % e, ""]
            continue
        lines += ["## %s" % sym, ""] + ["- %s UTC, %s: [%s](%s)" % (
            dt.datetime.fromtimestamp(n["providerPublishTime"], dt.timezone.utc).strftime("%m-%d %H:%M"), n.get("publisher", "?"),
            n["title"], n.get("link", "")) for n in items] + [""]
    with open(NEWS, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


def selftest():
    pos = {"entry": 100, "stop": 99, "target": 102, "entry_bar_t": 10}
    b = lambda t, o, h, l, c: {"t": t, "o": o, "h": h, "l": l, "c": c}
    assert walk_exit(pos, [b(5, 100, 105, 90, 100)]) is None, "bars before entry are ignored"
    assert walk_exit(pos, [b(10, 100, 101, 99.5, 100.5)]) is None
    assert walk_exit(pos, [b(10, 100, 102.5, 99.5, 102)])[:2] == (102, "target")
    assert walk_exit(pos, [b(10, 100, 103, 98, 101)])[:2] == (99, "stop"), "stop wins a tie"
    assert walk_exit(pos, [b(10, 97, 98, 96, 97)])[:2] == (97, "stop"), "gap down fills at the open"
    assert walk_exit(pos, [b(10, 103, 104, 102.5, 103)])[:2] == (103, "target"), "gap up fills at the open"
    short = {"sym": "X", "side": -1, "qty": 2, "entry": 100, "stop": 101, "target": 98.5, "entry_bar_t": 10}
    assert walk_exit(short, [b(10, 100, 101.5, 99, 100)])[:2] == (101, "stop"), "short stop on a high"
    assert walk_exit(short, [b(10, 100, 100.5, 98, 99)])[:2] == (98.5, "target"), "short target on a low"
    assert walk_exit(short, [b(10, 102, 103, 101.5, 102)])[:2] == (102, "stop"), "short gap up fills at the open"
    st = {"cash": 0.0, "positions": [dict(short)], "closed": []}
    assert value(short, 98.5) == 203 and equity(st, {}) == 200   # collateral 200 + 3 profit; unpriced = flat
    global log
    log, saved = (lambda e: None), log
    close(st, st["positions"][0], 98.5, "target")
    log = saved
    assert st["cash"] == 203 and st["closed"][0]["pnl"] == 3
    assert ny_offset(dt.datetime(2026, 11, 13, 15, tzinfo=dt.timezone.utc)) == -5
    assert ny_offset(dt.datetime(2026, 7, 1, 15, tzinfo=dt.timezone.utc)) == -4
    assert ny_offset(dt.datetime(2026, 3, 8, 7, tzinfo=dt.timezone.utc)) == -4    # DST starts 2026-03-08
    assert ny_offset(dt.datetime(2026, 11, 1, 6, tzinfo=dt.timezone.utc)) == -5   # DST ends 2026-11-01
    print("selftest ok")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["tick", "loop", "report", "selftest"])
    ap.add_argument("--every", type=int, default=300, help="seconds between ticks in loop mode")
    a = ap.parse_args()
    if a.cmd == "tick":
        tick()
    elif a.cmd == "loop":
        while True:
            try:
                tick()
            except Exception as e:  # a bad tick must not kill the loop
                print("tick failed: %s" % e)
            time.sleep(a.every)
    elif a.cmd == "report":
        report()
    else:
        selftest()


if __name__ == "__main__":
    main()
