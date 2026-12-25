"""Replay analytics. Only publish events through the acknowledged playback second."""
from bisect import bisect_right
from collections import defaultdict
from datetime import timedelta
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from replay_cache import stamp
from trading_days import previous as previous_session


def trusted_close(engine,code):
    return getattr(engine,"close_sources",{}).get(code) != "首笔估算"


def bounds(code, name, close):
    ratio = (20 if code.startswith(("688","689","300","301")) else
             30 if code.startswith(("8","4","92")) else 5 if "ST" in name else 10)
    cents = round(float(close) * 100)
    return (cents*(100+ratio)+50)//100, (cents*(100-ratio)+50)//100


def board_events(code, name, close, prices):
    """Trade indices, not seconds: a break and reseal can share a timestamp."""
    if not np.isfinite(close) or close <= 0:
        return []
    upper, _ = bounds(code, name, close)
    cents = np.rint(np.asarray(prices, dtype=float) * 100)
    events = []
    for i in np.flatnonzero(np.diff(cents == upper, prepend=False)):
        label = ("回封" if events else "涨停") if cents[i] == upper else "炸板"
        events.append([int(i), label])
    return events


def cutoff(now, minutes):
    return now - minutes*60 - 5400*((now >= 46800) & (now-minutes*60 < 46800))


def index_events(e, q):
    key = (q.window,q.rise,q.fall,q.amount)
    cache = e.__dict__.setdefault("_event_cache", {})
    if key in cache:
        return cache[key]
    rows = []
    midnight = np.datetime64(q.day, "ns").astype("int64")
    for code, (times, prices, volumes, close) in e.fast_data_cache.items():
        if not len(times) or not np.isfinite(close) or close <= 0:
            continue
        sec = ((times.astype("datetime64[ns]").view("i8") - midnight)//10**9).astype("i4")
        p = np.rint(np.asarray(prices)*100).astype("i4")
        up, down = bounds(code, e.get_stock_name(code), close)
        def add(i, kind, detail):
            t = int(sec[i])
            rows.append((t, [f"{t//3600:02}:{t//60%60:02}:{t%60:02}",code,kind,detail]))
        limits = [(p == up,"封涨停","炸涨停"),(p == down,"封跌停","开跌停")] if trusted_close(e,code) else []
        for mask, hit, leave in limits:
            for i in np.flatnonzero(np.diff(mask, prepend=False)):
                add(i, hit if mask[i] else leave, f"¥{p[i]/100:.2f} · {(p[i]/close-100):+.2f}%")
        if q.rise is None and q.fall is None:
            continue
        # Base is the last print at or before the trading-time boundary.
        left = np.maximum(0, sec.searchsorted(cutoff(sec,q.window),side="right")-1)
        delta = (p-p[left])*100 / np.maximum(1,p[left])
        valid = p[left] > 0
        if q.amount:
            volume = volumes - np.where(left, volumes[left-1], 0)
            valid &= volume.astype(float)*p >= q.amount*10000
        for threshold, kind in [(q.rise,"快速拉升"),(q.fall,"快速下挫")]:
            if threshold is None:
                continue
            active = valid & (delta >= threshold if kind=="快速拉升" else delta <= threshold)
            for i in np.flatnonzero(active & ~np.r_[False,active[:-1]]):
                add(i, kind, f"{q.window}分钟 {delta[i]:+.2f}% · {p[left[i]]/100:.2f} → {p[i]/100:.2f}")
    rows.sort(key=lambda x:x[0])
    if len(cache)>=3:
        cache.pop(next(iter(cache)))
    cache[key] = ([t for t,_ in rows], [row for _,row in rows])
    return cache[key]


def interval(e, q):
    times, rows = index_events(e,q)
    start = q.after if q.after is not None and q.after <= q.second else q.second-1
    lo, hi = bisect_right(times,start), bisect_right(times,q.second)
    stop = None
    found = []
    if q.monitor:
        for i in range(lo,hi):
            if stop is not None and times[i] > stop:
                break
            row = rows[i]
            if not q.limits and "停" in row[2]:
                continue
            found.append(row)
            if row[2] in [q.pause,*q.extra_pause]:
                stop = times[i]
    return stop, found


@lru_cache(maxsize=12)
def closing_limits(file):
    path = file[0]
    columns = ["stock_code","stock_name","price","pre_close","datetime"]
    if not set(columns).issubset(pq.ParquetFile(path).schema_arrow.names):
        return None
    cache=Path(path).parent/".cache"/f"daily-eq-{file[1]}-{file[2]}.parquet"
    if cache.exists():
        try:
            df=pd.read_parquet(cache)
            return dict(zip(df.code,df.sealed))
        except (OSError,ValueError,AttributeError):
            pass
    last = {}
    daily = {}
    for batch in pq.ParquetFile(path).iter_batches(columns=columns,batch_size=524288):
        df = batch.to_pandas()
        for c,n,p,b,t in df.drop_duplicates("stock_code",keep="last").itertuples(index=False,name=None):
            if pd.notna(t) and (t.hour,t.minute) >= (14,55) and np.isfinite(p) and np.isfinite(b) and b > 0:
                last[c] = round(p*100) == bounds(c,str(n),b)[0]
                daily[c]=(str(n),float(p),float(b),t,last[c])
    if daily:
        try:
            from tempfile import NamedTemporaryFile
            cache.parent.mkdir(exist_ok=True)
            with NamedTemporaryFile(dir=cache.parent,delete=False) as tmp:
                pd.DataFrame([(c,*row) for c,row in daily.items()],
                             columns=["code","name","close","pre_close","last_trade","sealed"]).to_parquet(tmp,index=False)
            Path(tmp.name).replace(cache)
        except (OSError,ValueError):
            pass
    return last


def prior_limits(e,day):
    import daily
    path=daily.root/"daily"/"bars.sqlite"
    if not path.exists():
        return {}
    key=(day,stamp(path))
    if getattr(e,"_daily_key",None)!=key:
        days={}
        for d,rows in daily.ladder_days(day):
            days[d]={c:round(close*100)==bounds(c,e.get_stock_name(c) or "",base)[0]
                     for c,close,base in rows if base and base>0}
        e._daily_limits=days
        e._daily_key=key
    return e._daily_limits


def previous_boards(e, day):
    """Consecutive prior sessions only. Missing symbols stop their own streak."""
    import daily
    history = prior_limits(e, day) if hasattr(e, "stock_name_map") else {}
    sessions = []
    while len(sessions) < 15:
        day = previous_session(day)
        previous = history.get(str(day))
        if not previous:
            path = daily.root / day.strftime("%Y%m%d") / "tick_data.parquet"
            if not path.is_file():
                break
            try:
                previous = closing_limits(stamp(path))
            except (OSError, ValueError, TypeError):
                break
        if not previous:
            break
        sessions.append((str(day), previous))
        if len(sessions) == 1:
            active = {c for c, sealed in previous.items() if sealed}
        else:
            active = {c for c in active if previous.get(c)}
        if not active:
            break
    streaks = {}
    if sessions:
        for code, sealed in sessions[0][1].items():
            if not sealed:
                continue
            n = 1
            while n < len(sessions) and sessions[n][1].get(code):
                n += 1
            streaks[code] = (n, n == len(sessions) or code not in sessions[n][1])
    return sessions, streaks


def board_stream(e, q):
    # The same event stream drives the monitor, pools and minute-end curve.
    if not hasattr(e, "_board_stream"):
        times, rows = index_events(e, q)
        e._board_stream = [(t, row[1], row[2]) for t, row in zip(times, rows)
                           if row[2] in ("封涨停", "炸涨停", "封跌停", "开跌停")]
    return e._board_stream


def rotation(e, q, mapping):
    """Quarter-hour snapshots plus the playback second. Never rank by later data."""
    events = board_stream(e, q)
    points = [t for start, end in ((34200,41400),(46800,54000))
              for t in range(start,end+1,900) if t < q.second]
    points.append(q.second)
    sealed = set()
    counts = defaultdict(int)
    history = []
    cursor = 0
    for at in points:
        while cursor < len(events) and events[cursor][0] <= at:
            _, code, kind = events[cursor]
            cursor += 1
            if kind == "封涨停" and code not in sealed:
                sealed.add(code)
                delta = 1
            elif kind == "炸涨停" and code in sealed:
                sealed.remove(code)
                delta = -1
            else:
                continue
            for name in set(mapping.get(code, ())):
                counts[name] += delta
        history.append(dict(counts))
    rows = []
    for name in counts:
        values = [frame.get(name,0) for frame in history]
        if max(values):
            rows.append(dict(name=name, values=values))
    rows.sort(key=lambda row:(-row["values"][-1], -max(row["values"]), row["name"]))
    return dict(points=points, rows=rows, kind=q.kind, source=q.source)


def mood(e, q, snap=None, mapping=None):
    events = board_stream(e, q)
    pool, sealed, down = {}, set(), set()
    curve = []
    cursor = 0
    minutes = [t for t in range(33900, min(q.second, 54000), 60) if t <= 41400 or t >= 46800]
    for until in [*minutes, q.second]:
        while cursor < len(events) and events[cursor][0] <= until:
            t, code, kind = events[cursor]
            cursor += 1
            if kind == "封涨停":
                row = pool.setdefault(code, dict(code=code, first=t, breaks=0))
                row["last"] = t
                sealed.add(code)
            elif kind == "炸涨停" and code in pool:
                pool[code]["breaks"] += 1
                sealed.discard(code)
            elif kind == "封跌停":
                down.add(code)
            elif kind == "开跌停":
                down.discard(code)
        curve.append([until, len(sealed), len(pool)-len(sealed), len(down)])

    sessions, streaks = previous_boards(e, q.day)
    prior = sessions[0][1] if sessions else {}
    stocks = snap["stocks"] if snap else {}
    def change(code):
        return stocks.get(code, {}).get("pct_change") if trusted_close(e,code) else None

    previous = [dict(code=c, level=n, partial=partial, pct=change(c), promoted=c in sealed)
                for c, (n, partial) in sorted(streaks.items())]
    sectors = defaultdict(list)
    for code, row in pool.items():
        n, partial = streaks.get(code, (0, code not in prior))
        row.update(sealed=code in sealed, level=n+1, partial=partial, pct=change(code))
        if code in sealed and mapping:
            for sector in dict.fromkeys(mapping.get(code, ())):
                sectors[sector].append(code)
    # First touch among stocks still sealed, with code as deterministic tie-breaker.
    groups = [dict(name=name, count=len(codes), leader=min(codes, key=lambda c: (pool[c]["first"], c)))
              for name, codes in sectors.items()]
    groups.sort(key=lambda x: (-x["count"], x["name"]))
    return dict(hit=len(pool), sealed=len(sealed), broken=sorted(pool.keys()-sealed),
                depth=len(sessions), priorDay=sessions[0][0] if sessions else None,
                coverage=len(prior), previous=previous, curve=curve, groups=groups[:q.count],
                pool=sorted(pool.values(), key=lambda x: (x["first"], x["code"])),
                ladder=sorted([(c, pool[c]["level"]) for c in sealed], key=lambda x: (-x[1], x[0])))


def changes(e,q,snap):
    at = np.datetime64(q.day,"ns")+np.timedelta64(int(cutoff(q.second,q.window)),"s")
    for code, stock in snap["stocks"].items():
        times, prices, _, _ = e.fast_data_cache[code]
        base = round(float(prices[max(0,times.searchsorted(at,side="right")-1)])*100)
        if base > 0:
            yield code,(round(stock["price"]*100)-base)*100/base


def momentum(mapping, moves, threshold):
    groups = {}
    for code,change in moves.items():
        for sector in mapping.get(code,()):
            a = groups.setdefault(sector,[0.,0,0,0])
            a[0] += change
            a[1] += 1
            a[2] += int(change >= threshold)
            a[3] += int(change > 0)
    result = []
    for name, (total, count, rising, positive) in groups.items():
        speed = total/count
        # Bound the speed component so a single outlier cannot dominate.
        strength = 40*positive/count + 30*rising/count + 30*min(1,max(0,speed/threshold))
        result.append(dict(name=name, speed=speed, count=count, rising=rising,
                           breadth=positive/count, strength=round(strength, 1)))
    return sorted(result,key=lambda g:-g["speed"])




def audit(path,day):
    """Scan in bounded batches. Identical prints are flags, never auto-deleted."""
    reader=pq.ParquetFile(path)
    names=set(reader.schema_arrow.names)
    required={"stock_code","datetime","price"}
    if not required<=names:
        raise ValueError("缺少行情字段 "+",".join(sorted(required-names)))
    columns=list(required|({"pre_close","vol","buyorsell"}&names))
    groups={k:set() for k in ("昨收无效","成交价无效","时间异常","疑似重复","无上午成交","无下午成交")}
    groups["昨收不一致"] = set()
    closes = {}
    codes, morning, afternoon = set(),set(),set()
    tail=None
    for batch in reader.iter_batches(columns=columns,batch_size=524288):
        df=batch.to_pandas()
        if tail is not None:
            df=pd.concat([tail,df],ignore_index=True)
        tail=df.iloc[-1:].copy()
        code=df.stock_code
        codes.update(code.unique())
        def flag(label,mask):
            groups[label].update(code[mask].unique())
        for col,label in (("price","成交价无效"),("pre_close","昨收无效")):
            if col in df:
                flag(label,~np.isfinite(df[col])|(df[col]<=0))
        if "pre_close" in df:
            ranges = df.groupby("stock_code", observed=True).pre_close.agg(["min", "max"])
            for symbol, low, high in ranges.itertuples(name=None):
                if low != high or closes.setdefault(symbol, low) != low:
                    groups["昨收不一致"].add(symbol)
        dt=df.datetime
        flag("时间异常",dt.isna()|(dt.dt.normalize()!=pd.Timestamp(day))|((code==code.shift())&(dt<dt.shift())))
        same=code==code.shift()
        for col in columns:
            if col!="stock_code":
                same &= df[col]==df[col].shift()
        flag("疑似重复",same)
        morning.update(code[dt.dt.hour<12].unique())
        afternoon.update(code[dt.dt.hour>=13].unique())
    if "pre_close" not in names:
        groups["昨收无效"]=codes
    groups["无上午成交"]=codes-morning
    groups["无下午成交"]=codes-afternoon
    return codes,{k:sorted(v) for k,v in groups.items()}


