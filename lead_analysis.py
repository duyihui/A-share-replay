from functools import lru_cache
from statistics import median

import numpy as np
import pyarrow.parquet as pq

import daily
from insights import board_events, previous_boards
from replay_cache import stamp


def endpoint(start, minutes):
    # Opening call auction uses the auction price as baseline.
    end = max(start, 34200) + minutes * 60
    return end + 5400 if start <= 41400 < end else end


def response(engine, day, codes, start, end):
    zero = np.datetime64(day, "ns")
    times = zero + np.array([start, end], dtype="timedelta64[s]")
    changes = []
    for code in codes:
        ticks, prices, _, _ = engine.fast_data_cache[code]
        i, j = ticks.searchsorted(times, side="right") - 1
        if i < 0:
            continue
        a, b = float(prices[i]), float(prices[j])
        if min(a, b) > 0 and np.isfinite([a,b]).all():
            changes.append(100 * (b/a - 1))
    n = len(changes)
    if not n:
        return dict(n=0, mean=None, ratio=None, score=None)
    mean = sum(changes)/n
    ratio = 100*sum(x > 0 for x in changes)/n
    # Flat breadth is neutral only for the return component.
    score = .5*ratio + min(50, max(0, 25+25*mean))
    return dict(n=n, mean=round(mean,3), ratio=round(ratio,1),
                score=round(score,1) if n >= 3 else None)


def enrich(engine, q, mapping, groups, events, rows):
    cache = getattr(engine, "_lead_response", None)
    if cache is None or cache[0] is not mapping or cache[1] is not engine.fast_data_cache or cache[2] != q.day:
        cache = engine._lead_response = (mapping, engine.fast_data_cache, q.day, {})
    results = cache[3]
    for row in rows:
        name, start = row["name"], row["start"]
        peers = set(groups[name]).difference(row["pioneers"])
        windows = []
        for minutes in (1,3,5):
            end = endpoint(start, minutes)
            item = dict(minutes=minutes, end=end, status="收盘不足" if end>54000 else "观察中")
            if end <= min(q.second,54000):
                key = (name,start,end,tuple(row["pioneers"]))
                if key not in results:
                    results[key] = response(engine,q.day,peers,start,end)
                item.update(results[key],status="完成")
            windows.append(item)
        row["windows"] = windows
        row["phases"] = phases(events[name])


def phases(events):
    active, peak, history = set(), 0, []
    for at, code, hit in events:
        before = len(active)
        if hit:
            active.add(code)
        else:
            active.discard(code)
        count = len(active)
        if count == before:
            continue
        peak = max(peak,count)
        last = history[-1]["label"] if history else ""
        if not last:
            label = "启动"
        elif count < before:
            label = "退潮" if count*2 <= peak else "分歧"
        elif last in ("分歧","退潮") and count < 3:
            label = "修复"
        elif count >= 3 and count == peak:
            label = "高潮"
        elif count < peak:
            label = "修复"
        else:
            label = "发酵"
        if label != last:
            history.append(dict(at=at,label=label,count=count))
    return history


@lru_cache(maxsize=4)
def reseals(file, codes):
    table = pq.read_table(file[0], columns=["stock_code","stock_name","price","pre_close","datetime"],
                          filters=[("stock_code","in",list(codes))])
    result = set()
    for code, frame in table.to_pandas().groupby("stock_code", observed=True):
        frame = frame.sort_values("datetime",kind="stable")
        first = frame.iloc[0]
        events = board_events(code,str(first.stock_name),first.pre_close,frame.price)
        if events and events[-1][1] == "回封":
            result.add(code)
    return result


def effects(engine, q, stocks):
    sessions, streaks = previous_boards(engine,q.day)
    if not sessions:
        return None
    day, prior = sessions[0]
    if len(prior) < .8 * len(getattr(engine,"fast_data_cache",{})):
        return None
    groups = {"昨日涨停":set(streaks), "首板":set(), "连板":set(), "板数未知":set()}
    for c,(length,unknown) in streaks.items():
        groups["连板" if length>=2 else "板数未知" if unknown else "首板"].add(c)
    path = daily.root / day.replace("-","") / "tick_data.parquet"
    if path.is_file() and streaks:
        try:
            groups["炸板回封"] = reseals(stamp(path),tuple(sorted(streaks)))
        except (OSError,ValueError,TypeError,KeyError):
            pass
    rows = []
    for name, codes in groups.items():
        if not codes and name=="板数未知":
            continue
        samples = [dict(code=c,pct=float(stocks[c]["pct_change"])) for c in sorted(codes)
                   if c in stocks and engine.close_sources.get(c) in ("行情昨收","独立昨收")
                   and np.isfinite(stocks[c]["pct_change"])]
        samples.sort(key=lambda x:-x["pct"])
        values = [x["pct"] for x in samples]
        n = len(values)
        rows.append(dict(name=name,total=len(codes),samples=samples,
                         mean=round(sum(values)/n,2) if n else None,
                         median=round(median(values),2) if n else None,
                         win=round(100*sum(v>0 for v in values)/n,1) if n else None))
    return dict(day=day,at=q.second,coverage=len(prior),rows=rows)

