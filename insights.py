"""Replay analytics. Only publish events through the acknowledged playback second."""
from bisect import bisect_right
from datetime import timedelta
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from replay_cache import stamp


def bounds(code, name, close):
    ratio = (20 if code.startswith(("688","689","300","301")) else
             30 if code.startswith(("8","4","92")) else 5 if "ST" in name else 10)
    cents = round(float(close) * 100)
    return (cents*(100+ratio)+50)//100, (cents*(100-ratio)+50)//100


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
        for mask, hit, leave in [(p >= up,"封涨停","炸涨停"),(p <= down,"封跌停","开跌停")]:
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
    cache=Path(path).parent/".cache"/f"daily-{file[1]}-{file[2]}.parquet"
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
                last[c] = round(p*100) >= bounds(c,str(n),b)[0]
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
            days[d]={c:round(close*100)>=bounds(c,e.get_stock_name(c) or "",base)[0]
                     for c,close,base in rows if base and base>0}
        e._daily_limits=days
        e._daily_key=key
    return e._daily_limits


def mood(e,q):
    times, rows = index_events(e,q)
    hit, sealed = set(), set()
    for _,code,kind,_ in rows[:bisect_right(times,q.second)]:
        if kind == "封涨停":
            hit.add(code)
            sealed.add(code)
        elif kind == "炸涨停":
            sealed.discard(code)
    active = sealed.copy()
    counts = dict.fromkeys(active,1)
    day = q.day
    history=prior_limits(e,day) if active and hasattr(e,'stock_name_map') else {}
    depth = 0
    while active and depth < 15:
        day -= timedelta(days=1)
        if day.weekday() >= 5:
            continue
        path = Path("data") / day.strftime("%Y%m%d") / "tick_data.parquet"
        previous=history.get(str(day))
        if previous is None and not path.is_file():
            break
        try:
            if previous is None:
                previous = closing_limits(stamp(path))
        except (OSError,ValueError,TypeError):
            break
        if not previous:
            break
        depth += 1
        active = {c for c in active if previous.get(c)}
        for c in active:
            counts[c] += 1
    return dict(hit=len(hit),sealed=len(sealed),broken=sorted(hit-sealed),depth=depth,
                ladder=sorted(counts.items(),key=lambda x:(-x[1],x[0])))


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
            a = groups.setdefault(sector,[0.,0,0])
            a[0] += change
            a[1] += 1
            a[2] += int(change >= threshold)
    result = [dict(name=k,speed=v/n,count=n,rising=r) for k,(v,n,r) in groups.items()]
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


