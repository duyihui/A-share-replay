"""Replay-safe daily comparisons. Gaps break continuity, outside published schedules."""
from collections import defaultdict
from trading_days import previous
from math import isfinite
import sqlite3

import daily
from insights import bounds
from replay_cache import stamp


def weekdays(before, n=22):
    days = []
    while len(days) < n:
        before = previous(before)
        days.append(str(before))
    return days[::-1]


def history(engine, day):
    path = daily.root / "daily" / "bars.sqlite"
    key = day, stamp(path), stamp(str(path)+"-wal"), len(engine.fast_data_cache)
    cached = getattr(engine, "_cross_history", None)
    if cached and cached[0] == key:
        return cached[1]
    dates = weekdays(day)
    bars = {d:{} for d in dates}
    if path.is_file():
        try:
            with daily.db() as conn:
                for d,c,p,b in conn.execute(
                    "SELECT day,code,c,ref FROM bars WHERE day>=? AND day<? AND c>0 AND ref>0",
                    (dates[0],str(day))):
                    if d in bars and isfinite(p) and isfinite(b):
                        bars[d][c] = (100*(p/b-1),round(p*100)==bounds(c,engine.get_stock_name(c) or "",b)[0])
        except sqlite3.Error:
            return [(d,0,None) for d in dates]
    minimum = max(3, len(engine.fast_data_cache)*.8)
    result = [(d,len(v),v if len(v)>=minimum else None) for d,v in bars.items()]
    engine._cross_history = key,result
    return result


def summarize(values):
    n = len(values)
    return dict(n=n,mean=round(sum(values)/n,2) if n else None,
                win=round(sum(x>0 for x in values)*100/n,1) if n else None)


def trends(engine, day):
    days = history(engine,day)
    cached = getattr(engine,"_effect_trends",None)
    if cached and cached[0] is days:
        return cached[1]
    rows = []
    for i in range(2,len(days)):
        d,n,today = days[i]
        prev, older = days[i-1][2], days[i-2][2]
        groups = {"昨日涨停":[],"首板":[],"连板":[]}
        if today and prev:
            for c,(_,hit) in prev.items():
                if hit and c in today:
                    value = today[c][0]
                    groups["昨日涨停"].append(value)
                    if older and c in older:
                        groups["连板" if older[c][1] else "首板"].append(value)
        rows.append(dict(day=d,coverage=n,valid=bool(today and prev),classified=bool(older),
                         groups={k:summarize(v) for k,v in groups.items()}))
    engine._effect_trends = days,rows
    return rows


def counts(bars, mapping):
    if bars is None:
        return None
    totals = defaultdict(int)
    hits = defaultdict(int)
    for code,(_,hit) in bars.items():
        for name in set(mapping.get(code,())):
            totals[name] += 1
            hits[name] += int(hit)
    return {name:hits[name] for name,n in totals.items() if n>=3}


def stage(series):
    now, prev = series[-1],series[-2]
    if now is None:
        return "样本少"
    if prev is None:
        return "待确认"
    if not now:
        return "退潮" if prev else "沉寂"
    if not prev:
        return "回流" if series[-3] else "启动"
    if now < prev:
        return "分歧"
    if now > prev:
        return "加速"
    return "延续"


def cross(engine,q,mapping,stocks):
    days = history(engine,q.day)
    cached = getattr(engine,"_cross_counts",None)
    if not cached or cached[0] is not days or cached[1] is not mapping:
        cached = engine._cross_counts = (days,mapping,[counts(v,mapping) for _,_,v in days[-19:]])
    current = {}
    for c,stock in stocks.items():
        if engine.close_sources.get(c) not in ("行情昨收","独立昨收"):
            continue
        base = engine.fast_data_cache[c][3]
        if isfinite(base) and base>0:
            current[c] = (stock["pct_change"], round(stock["price"]*100)==bounds(c,engine.get_stock_name(c) or "",base)[0])
    seq = cached[2]+[counts(current,mapping)]
    names = {name for point in seq if point for name,value in point.items() if value}
    rows = []
    for name in sorted(names):
        values = [point.get(name) if point else None for point in seq]
        run = 0
        for x in reversed(values):
            if not x:
                break
            run += 1
        rows.append(dict(name=name,values=values,run=run,stage=stage(values)))
    return dict(kind=q.kind,source=q.source,at=q.second,rows=rows,
                dates=[d for d,_,_ in days[-19:]]+[str(q.day)],
                coverage=[n if v else None for _,n,v in days[-19:]]+[len(current)])


def roles(prior,codes,stocks,first,sealed,pioneers):
    sizes = {c:stocks[c].get("volume",0)*stocks[c].get("price",0)*100 for c in codes}
    top = min(codes,key=lambda c:(-sizes[c],c))
    core = [c for c in codes if c in sealed and prior and prior.get(c,(0,False))[1]]
    picks = []
    for c in sorted(set(first).intersection(codes)|{top},key=lambda c:(first.get(c,86400),c)):
        labels = []
        if c in pioneers:
            labels.append("首封")
        if c in core:
            labels.append("连板核心")
        elif c in sealed and c not in pioneers:
            labels.append("补涨候选" if prior and c in prior and any(first[k]<first[c] for k in core) else "跟随")
        if c in first and c not in sealed:
            labels.append("已开板")
        if c == top and sizes[c]>0:
            labels.append("容量核心")
        if labels:
            picks.append(dict(code=c,labels=labels,at=first.get(c),amount=round(sizes[c]/1e8,2)))
    return picks
