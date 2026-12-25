"""Replay research uses the active snapshot and strictly earlier local sessions."""
from contextlib import closing
from functools import lru_cache
from pathlib import Path
import math
import sqlite3

import numpy as np
import pyarrow.parquet as pq
from pydantic import BaseModel, Field

import insights
from replay_cache import stamp


class Rules(BaseModel):
    low: float | None = None
    high: float | None = None
    speed: float | None = None
    volume: float | None = Field(None, ge=0)
    keyword: str = Field("", max_length=40)
    exclude_st: bool = True


def eligible(e, code, mapping, rules):
    name = e.get_stock_name(code).upper()
    term = rules.keyword.strip().upper()
    return (not rules.exclude_st or "ST" not in name) and (
        not term or any(term in v.upper() for v in (code, name, *mapping.get(code, ()))))


def matches_values(rules, change, speed, volume):
    # Also accepts NumPy arrays for the intraday scan.
    return ((rules.low is None or change >= rules.low)
            & (rules.high is None or change <= rules.high)
            & (rules.volume is None or volume >= rules.volume)
            & (rules.speed is None or (speed is not None and speed >= rules.speed)))


def screen(e, stocks, moves, mapping, rules):
    matches = []
    for code, row in stocks.items():
        if not insights.trusted_close(e,code):
            continue
        change, speed, volume = row["pct_change"], moves.get(code), row["volume"]
        if not matches_values(rules, change, speed, volume) or not eligible(e, code, mapping, rules):
            continue
        matches.append((code, change, speed, volume))
    matches.sort(key=lambda x: (-x[1], x[0]))
    return dict(rows=matches[:100], codes=[m[0] for m in matches])


def summary(day, moves, mapping, threshold):
    groups = insights.momentum(mapping, moves, threshold)
    return dict(day=str(day), total=len(moves), up=sum(int(v > 0) for v in moves.values()),
                down=sum(int(v < 0) for v in moves.values()),
                scores={g["name"]:g["strength"] for g in groups if g["count"] >= 3})


@lru_cache(maxsize=8)
def prior_days(key, day):
    with closing(sqlite3.connect(Path(key[0][0]).as_uri()+"?mode=ro", uri=True)) as db:
        days = db.execute("""SELECT day FROM bars WHERE day < ? AND ref>0 AND c>0
                             GROUP BY day HAVING count(*)>=1000 ORDER BY day DESC LIMIT 5""", (day,))
        return [(d, {code:(c-ref)*100/ref for code,c,ref in db.execute(
            "SELECT code,c,ref FROM bars WHERE day=? AND ref>0 AND c>0", (d,))})
                for d, in days]


def compare(root, e, q, stocks, mapping):
    today = summary(q.day, {c:v["pct_change"] for c,v in stocks.items() if insights.trusted_close(e,c)}, mapping, q.threshold)
    db = root / "daily" / "bars.sqlite"
    try:
        key = (stamp(db), stamp(db.with_name("bars.sqlite-wal")), str(q.day),
               q.source, q.kind, q.threshold, id(mapping))
        if getattr(e, "_research_key", None) != key:
            e._research_days = [summary(d, m, mapping, q.threshold)
                                for d,m in prior_days(key[:2], str(q.day))] if db.is_file() else []
            e._research_key = key
        return [today, *e._research_days]
    except (OSError, sqlite3.Error):
        return [today]


@lru_cache(maxsize=512)
def stock_day(key, code, day):
    df = pq.read_table(key[0], columns=["stock_name","datetime","pre_close","price"],
                       filters=[("stock_code","=",code)]).to_pandas()
    df = df[df.datetime <= day + " 15:00:00"]
    if df.empty:
        return dict(day=day, error="无逐笔")
    df = df.sort_values("datetime", kind="stable")
    close = float(df.pre_close.iloc[0])
    if (not math.isfinite(close) or close <= 0 or not df.pre_close.eq(close).all()
            or not df.price.gt(0).all() or not df.datetime.dt.strftime("%Y-%m-%d").eq(day).all()):
        return dict(day=day, error="数据异常")
    events = insights.board_events(code, str(df.stock_name.iloc[0]), close, df.price)
    last = df.datetime.iloc[-1].strftime("%H:%M:%S")
    return dict(day=day, last=last, first=df.datetime.iloc[events[0][0]].strftime("%H:%M:%S") if events else "",
                breaks=sum(label=="炸板" for _,label in events),
                sealed=bool(events and events[-1][1]!="炸板"))


def history(root, days, day, code):
    rows = []
    for d in sorted((d for d in days if d < day), reverse=True)[:10]:
        path = root / d.strftime("%Y%m%d") / "tick_data.parquet"
        if not path.is_file():
            path = root / ("tick_"+d.strftime("%Y%m%d")) / "tick_data.parquet"
        try:
            rows.append(stock_day(stamp(path), code, str(d)))
        except (OSError, ValueError, TypeError, KeyError):
            rows.append(dict(day=str(d), error="读取失败"))
    return rows


def backtest(e, q, mapping):
    """Sample the first match per code. Only completed observation windows count."""
    at = np.r_[34200:41401:300, 46800:54001:300]
    at = at[at <= q.second]
    midnight = np.datetime64(q.day, "ns")
    samples = midnight + at.astype("timedelta64[s]")
    bases = midnight + insights.cutoff(at, q.window).astype("timedelta64[s]")
    rows, returns = [], []
    pending = missing = 0
    for code, (times, prices, volumes, close) in e.fast_data_cache.items():
        if not len(times) or not insights.trusted_close(e,code) or not eligible(e, code, mapping, q.rules):
            continue
        idx = times.searchsorted(samples, side="right") - 1
        valid = idx >= 0
        if not valid.any():
            continue
        indexes = idx[valid]
        price = prices[indexes].astype(float)
        ref = round(float(close)*100) if np.isfinite(close) else 0
        if ref <= 0:
            continue
        change = (np.rint(price*100)-ref)*100/ref
        volume = volumes[indexes] if volumes is not None else np.zeros_like(price)
        base_idx = np.maximum(0, times.searchsorted(bases[valid], side="right") - 1)
        base = np.rint(prices[base_idx].astype(float)*100)
        cents = np.rint(price*100)
        speed = np.divide((cents-base)*100, base, out=np.full_like(price,np.nan), where=base>0)
        hits = np.flatnonzero((cents>0) & matches_values(q.rules, change, speed, volume))
        if not len(hits):
            continue
        i = hits[0]
        start = int(at[valid][i])
        end = start + q.horizon*60
        if start <= 41400 < end:
            end += 5400
        ret = None
        if end > 54000:
            status = "跨收盘"
            missing += 1
        elif end > q.second:
            status = "待观察"
            pending += 1
        else:
            j = times.searchsorted(midnight + np.timedelta64(end, "s"), side="right") - 1
            if j <= indexes[i] or not np.isfinite(prices[j]) or prices[j] <= 0:
                status = "无新成交"
                missing += 1
            else:
                ret = float((round(float(prices[j])*100)-cents[i])*100/cents[i])
                returns.append(ret)
                status = "完成"
        rows.append(dict(code=code, at=start, price=float(cents[i]/100), status=status, ret=ret))
    rows.sort(key=lambda row:(row["at"],row["code"]))
    return dict(rows=rows, completed=len(returns), pending=pending, missing=missing,
                wins=sum(v>0 for v in returns), mean=sum(returns)/len(returns) if returns else None)
