"""Minute turnover shares and previous-session limit-up cohorts."""
from collections import defaultdict
from bisect import bisect_right

import numpy as np

from insights import previous_boards, bounds, trusted_close
from sector_focus import MINUTES

GRID = tuple(range(33900,34200,60)) + MINUTES


def minute_amounts(engine, day):
    streams = engine.fast_data_cache
    cached = getattr(engine, "_minute_amounts", None)
    if cached and cached[0] is streams and cached[1] == day:
        return cached[2:]
    grid = np.datetime64(day,"ns") + np.asarray(GRID,dtype="timedelta64[s]")
    codes = []
    amounts = np.zeros((len(streams),len(grid)),dtype=float)
    for code,(times,prices,cum,_) in streams.items():
        if not len(times) or cum is None:
            continue
        lots = np.diff(np.asarray(cum,dtype="int64"),prepend=0)
        # Shares per lot cancel cents per yuan.
        valid = np.isfinite(prices) & (prices>0) & (lots>0)
        value = np.cumsum(np.where(valid,lots*np.rint(prices.astype(float)*100),0.))
        idx = times.searchsorted(grid,side="right")-1
        amounts[len(codes)] = np.where(idx>=0,value[idx],0)
        codes.append(code)
    matrix = amounts[:len(codes)]
    engine._minute_amounts = (streams,day,codes,matrix,matrix.sum(axis=0))
    engine._sector_amounts = None
    return engine._minute_amounts[2:]


def activity(engine,q,mapping):
    i = bisect_right(GRID,q.second)-1
    if i<0:
        return None
    codes, matrix, market = minute_amounts(engine,q.day)
    cached = getattr(engine,"_sector_amounts",None)
    if not cached or cached[0] is not mapping:
        buckets = defaultdict(list)
        for j,code in enumerate(codes):
            for name in set(mapping.get(code,())):
                buckets[name].append(j)
        series = {name:matrix[ids].sum(axis=0) for name,ids in buckets.items()}
        engine._sector_amounts = (mapping,series,{})
    _, series, reports = engine._sector_amounts
    key = (i,q.count)
    if key in reports:
        return reports[key]
    # 13:00 and 11:30 share a trading-time boundary.
    base = max(0,i-5-int(46800<=GRID[i]<47100))
    indices = [j for j in range(i) if GRID[j]%300==0]+[i]
    rows = []
    for name, values in series.items():
        if values[i]<=0 or market[i]<=0:
            continue
        share = 100*values[i]/market[i]
        change = share-100*values[base]/market[base] if market[base] and base<i else None
        rows.append(dict(name=name, amount=float(values[i]), share=round(float(share),4),
                         delta=None if change is None else round(float(change),4),
                         recent=float(values[i]-values[base])))
    amount_order = sorted(rows,key=lambda x:(-x["amount"],x["name"]))
    recent_order = sorted(rows,key=lambda x:(-x["recent"],x["name"]))
    delta_order = sorted(rows,key=lambda x:(-(x["delta"] if x["delta"] is not None else -101),x["name"]))
    top = {row["name"]:row for order in (amount_order,recent_order,delta_order) for row in order[:q.count]}
    for name,row in top.items():
        row["trend"] = [round(float(series[name][j]*100/market[j]),4) if market[j] else None for j in indices]
    result = dict(at=GRID[i],base=GRID[base],market=float(market[i]),points=[GRID[j] for j in indices],
                  rows=list(top.values()),kind=q.kind,source=q.source)
    reports.clear()
    reports[key]=result
    return result


def prior_hot(engine,q,mapping,snap):
    sessions, _ = previous_boards(engine,q.day)
    if not sessions:
        return None
    day, prior = sessions[0]
    if len(prior) < len(engine.fast_data_cache)*0.5:
        return None
    groups = defaultdict(list)
    for code,hit in prior.items():
        if hit:
            for name in set(mapping.get(code,())):
                groups[name].append(code)
    rows=[]
    for name,codes in sorted(groups.items(), key=lambda x:(-len(x[1]),x[0]))[:q.count]:
        sample=[]
        for code in sorted(codes):
            stock=snap["stocks"].get(code)
            if not stock or not trusted_close(engine,code):
                continue
            close=engine.fast_data_cache[code][3]
            hit=bool(np.isfinite(close) and close>0 and
                     round(stock["price"]*100)==bounds(code,engine.get_stock_name(code),close)[0])
            sample.append(dict(code=code,opening=stock["open_pct_change"],pct=stock["pct_change"],hit=hit))
        rows.append(dict(name=name,total=len(codes),sample=sample))
    return dict(day=day,coverage=len(prior),rows=rows,kind=q.kind,source=q.source)


def resonance(mapping,moves,threshold,selected):
    groups=defaultdict(list)
    counts=defaultdict(int)
    for code in moves:
        for name in set(mapping.get(code,())):
            counts[name]+=1
    for code,value in moves.items():
        if value>=threshold:
            for name in set(mapping.get(code,())):
                groups[name].append(code)
    result=[]
    for name,codes in groups.items():
        if len(codes)<3:
            continue
        codes.sort(key=lambda c:(-moves[c],c))
        result.append(dict(name=name,count=len(codes),total=counts[name],linked=selected in codes,
                           leaders=[[c,round(moves[c],2)] for c in codes[:3]]))
    return sorted(result,key=lambda g:(not g["linked"],-g["count"],g["name"]))[:5]
