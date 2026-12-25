"""Point-in-time sector comparison and descriptive, five-minute phase labels."""

import numpy as np

from insights import board_stream


MINUTES = tuple(range(34200, 41401, 60)) + tuple(range(46800, 54001, 60))


def phases(curve):
    history = []
    previous = None
    started = pulled_back = False
    for at, mean, breadth, count in curve:
        if at % 300 or at not in MINUTES:
            continue
        if count < 3:
            previous = None
            started = pulled_back = False
            continue
        if previous is None or at == 46800:
            previous = (mean, breadth)
            continue
        gain, spread = mean - previous[0], breadth - previous[1]
        previous = (mean, breadth)
        label = None
        if gain >= .5 and breadth >= 50 and (not started or pulled_back):
            label = "回流" if pulled_back else "启动"
            started, pulled_back = True, False
        elif started and not pulled_back and (gain <= -.5 or spread <= -15):
            label = "分歧"
            pulled_back = True
        elif started and not pulled_back and spread >= 10 and gain > 0:
            label = "扩散"
        if label:
            history.append(dict(at=at, label=label, gain=round(gain, 2), spread=round(spread, 1)))
    return history


def _prepare(streams, day, codes):
    # Keep per-symbol turnover for the active sector only, not the entire market.
    midnight = np.datetime64(day, "ns")
    grid = midnight + np.asarray(MINUTES, dtype="timedelta64[s]")
    total = np.zeros(len(grid))
    up = np.zeros(len(grid), dtype=int)
    count = np.zeros(len(grid), dtype=int)
    amounts = {}
    for code in codes:
        times, prices, cumulative, close = streams[code]
        if not len(times):
            continue
        if cumulative is not None:
            lots = np.diff(cumulative.astype("int64", copy=False), prepend=0)
            amounts[code] = times, np.cumsum(lots * np.rint(prices.astype(float)*100))
        if not np.isfinite(close) or close <= 0:
            continue
        indices = times.searchsorted(grid, side="right") - 1
        base = round(float(close)*100)
        if base <= 0:
            continue
        changes = (np.rint(prices[indices].astype(float)*100)-base)*100/base
        valid = (indices >= 0) & np.isfinite(changes)
        total[valid] += changes[valid]
        up += valid & (changes > 0)
        count += valid
    curve = [[t, round(float(s/n), 4), round(float(u*100/n), 2), int(n)]
             for t,s,u,n in zip(MINUTES,total,up,count) if n]
    return amounts, curve


def focus(engine, q, mapping, members):
    if not members:
        return None
    streams = engine.fast_data_cache
    key = (q.day, q.sector)
    cache = getattr(engine, "_focus_cache", None)
    if cache is None or cache[0] is not mapping or cache[1] != key or cache[2] is not streams:
        codes = [c for c in streams if q.sector in mapping.get(c, ())]
        cache = (mapping, key, streams, _prepare(streams, q.day, codes))
        engine._focus_cache = cache
    amounts, samples = cache[3]
    now = np.datetime64(q.day,"ns") + np.timedelta64(q.second,"s")
    curve = [p for p in samples if p[0] < q.second]
    current = {row["stock_code"]:row for row in members}
    changes = []
    for code, row in current.items():
        close = streams[code][3]
        if np.isfinite(close) and close > 0 and np.isfinite(row["pct_change"]):
            changes.append(row["pct_change"])
        if code in amounts:
            times, values = amounts[code]
            i = times.searchsorted(now, side="right")-1
            if i >= 0:
                row["amount"] = float(values[i])
    if changes:
        n = len(changes)
        curve.append([q.second,round(sum(changes)/n,4),round(100*sum(v>0 for v in changes)/n,2),n])
    first, sealed, breaks, last, opened = {}, set(), {}, {}, {}
    for second, code, kind in board_stream(engine,q):
        if second > q.second:
            break
        if code not in current:
            continue
        if kind == "封涨停":
            first.setdefault(code,second)
            last[code] = second
            sealed.add(code)
        elif kind == "炸涨停":
            opened[code] = second
            sealed.discard(code)
            breaks[code] = breaks.get(code,0)+1
    earliest = min(first.values(),default=None)
    for code, at in first.items():
        current[code]["earliest"] = at == earliest
        if code in opened:
            current[code]["lastBreak"] = opened[code]
        current[code].update(first=at, sealed=code in sealed, breaks=breaks.get(code,0))
        if code in sealed:
            start = max(34200, last[code])
            end = min(54000, q.second)
            lunch = max(0, min(end,41400+5400)-max(start,41400))
            current[code]["duration"] = max(0, end-start-lunch)
    return dict(curve=curve, phases=phases(curve),
                pioneer=min(sealed,key=lambda c:(first[c],c),default=None),
                amount=sum(row.get("amount",0) for row in members),
                kind=q.kind, source=q.source)
