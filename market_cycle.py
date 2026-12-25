"""Market breadth and consecutive limit-up feedback, through the replay clock."""
from bisect import bisect_right

import numpy as np

from insights import bounds, previous_boards, trusted_close
from sector_focus import MINUTES


def _series(streams, day, sources=None):
    """Batch price comparisons while retaining exact cent rounding and time boundaries."""
    grid = np.datetime64(day, "ns") + np.asarray(MINUTES, dtype="timedelta64[s]")
    totals = np.zeros((2, 5, len(grid)), dtype=np.int32)
    batch = 256
    samples = np.empty((batch, len(grid)))
    bases = np.empty((batch, 2))

    def flush(n):
        prices = samples[:n]
        valid = np.isfinite(prices) & (prices > 0)
        for k, counts in enumerate(totals):
            ref = bases[:n, k, None]
            mask = valid & np.isfinite(ref) & (ref > 0)
            diff = prices - ref
            counts[0] += mask.sum(axis=0)
            counts[1] += (mask & (diff > 0)).sum(axis=0)
            counts[2] += (mask & (diff < 0)).sum(axis=0)
            counts[3] += (mask & (diff * 20 >= ref)).sum(axis=0)
            counts[4] += (mask & (diff * 20 <= -ref)).sum(axis=0)

    n = 0
    for code, (times, prices, _, close) in streams.items():
        if not len(times):
            continue
        idx = times.searchsorted(grid, side="right") - 1
        samples[n] = prices[idx]
        samples[n, idx < 0] = 0
        np.rint(samples[n]*100, out=samples[n])
        if sources is not None and sources.get(code) not in ("行情昨收","独立昨收"):
            close = 0
        bases[n] = (round(float(close)*100) if np.isfinite(close) else 0,
                    round(float(prices[0])*100) if np.isfinite(prices[0]) else 0)
        n += 1
        if n == batch:
            flush(n)
            n = 0
    if n:
        flush(n)
    return [basis.T.tolist() for basis in totals]


def signals(points):
    events = []
    last = None
    for at, values in zip(MINUTES, points):
        if at % 300:
            continue
        n, up = values[:2]
        if n < 100:
            last = None
            continue
        share = 100 * up / n
        delta = share - last if last is not None and at != 46800 else 0
        label = None
        if share <= 20 and (last is None or last > 20):
            label = "冰点"
        elif share >= 80 and (last is None or last < 80):
            label = "高潮"
        elif last is not None and last < 50 and delta >= 10:
            label = "修复"
        elif last is not None and last >= 50 and delta <= -10:
            label = "分歧"
        if label:
            events.append(dict(at=at, label=label, share=round(share, 1), delta=round(delta, 1)))
        last = share
    return events


def feedback(engine, day, stocks):
    sessions, _ = previous_boards(engine, day)
    # Do not assign exact streaks based on sparse single-symbol daily imports.
    history = []
    for d, quotes in sessions:
        if len(quotes)*2 < len(engine.fast_data_cache):
            break
        history.append((d, quotes))
    if not history:
        return None
    prior_day, prior = history[0]
    sample = []
    for code, hit in sorted(prior.items()):
        if not hit:
            continue
        level = 1
        while level < len(history) and history[level][1].get(code):
            level += 1
        partial = level == len(history) or code not in history[level][1]
        row = stocks.get(code) if trusted_close(engine,code) else None
        promoted = False
        if row:
            ref = engine.fast_data_cache[code][3]
            promoted = bool(np.isfinite(ref) and ref > 0 and
                            round(row["price"]*100) == bounds(code,engine.get_stock_name(code),ref)[0])
        sample.append(dict(code=code,level=level,partial=partial,promoted=promoted,
                           pct=row["pct_change"] if row else None,
                           opening=row["open_pct_change"] if row else None))
    rates = []
    for (d, current), (_, previous) in zip(history, history[1:]):
        eligible = [c for c, hit in previous.items() if hit and c in current]
        rates.append(dict(day=d,total=len(eligible),up=sum(bool(current[c]) for c in eligible)))
    return dict(day=prior_day,coverage=len(prior),sample=sample,rates=rates)


def breadth(engine, q):
    streams = engine.fast_data_cache
    cached = getattr(engine, "_breadth_cache", None)
    if cached is None or cached[0] is not streams or cached[1] != q.day:
        cached = (streams, q.day, _series(streams, q.day, getattr(engine,"close_sources",None)))
        engine._breadth_cache = cached
    return cached[2]


def snapshot(engine, q, snap):
    end = bisect_right(MINUTES, q.second)
    lines = [line[:end] for line in breadth(engine,q)]
    return dict(times=MINUTES[:end],lines=lines,events=[signals(line) for line in lines],
                feedback=feedback(engine,q.day,snap["stocks"]))
