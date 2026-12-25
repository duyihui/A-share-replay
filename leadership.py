"""Point-in-time sector leadership changes and simultaneous market breadth."""
from itertools import groupby

import numpy as np

import market_cycle


def transitions(events):
    """Group equal-second events before picking the longest uninterrupted seal."""
    active, leaders, changes = {}, (), []
    for at, group in groupby(events, key=lambda e:e[0]):
        for _, code, hit in group:
            if hit:
                active.setdefault(code, at)
            else:
                active.pop(code, None)
        earliest = min(active.values(), default=None)
        new = tuple(sorted(c for c,t in active.items() if t == earliest))
        if new != leaders:
            label = ("全部开板" if not new else "首次领封" if not changes else
                     "重新领封" if not leaders else "并列变化" if set(new)&set(leaders) else "领封切换")
            changes.append(dict(at=at,label=label,before=list(leaders),after=list(new),
                                count=len(active),kind="领封"))
            leaders = new
    return list(leaders), changes


def identity(code, stock, sealed, yesterday, earlier, second):
    labels = []
    prior = yesterday.get(code) if yesterday else None
    older = earlier.get(code) if earlier else None
    if code in sealed:
        if older and older[1] and prior and not prior[1]:
            labels.append("隔日反包")
        if stock.get("open_pct_change",0) <= -2:
            labels.append("弱转强")
    elif prior and prior[1]:
        labels.append("断板" if second>=54000 else "晋级待定")
    return labels


def signals(engine,q):
    cache = getattr(engine,"_linked_signals",None)
    if not cache or cache[0] is not engine.fast_data_cache or cache[1]!=q.day:
        series = market_cycle.breadth(engine,q)[0]
        cache = engine._linked_signals = (engine.fast_data_cache,q.day,market_cycle.signals(series))
    return [x for x in cache[2] if x["at"]<=q.second]


def sector_breadth(engine,q,mapping,name,points):
    if not points:
        return []
    cache = getattr(engine,"_linked_breadth",None)
    if not cache or cache[0] is not mapping or cache[1] is not engine.fast_data_cache or cache[2:4]!=(q.day,name):
        codes = [c for c in engine.fast_data_cache if name in mapping.get(c,())
                 and engine.close_sources.get(c) in ("行情昨收","独立昨收")]
        cache = engine._linked_breadth = (mapping,engine.fast_data_cache,q.day,name,codes,{})
    codes, saved = cache[4:]
    missing = [x["at"] for x in points if x["at"] not in saved]
    if missing:
        grid = np.datetime64(q.day,"ns")+np.array(missing,dtype="timedelta64[s]")
        n = np.zeros(len(grid),int)
        up = np.zeros(len(grid),int)
        for c in codes:
            times, prices, _, close = engine.fast_data_cache[c]
            if not len(times) or not np.isfinite(close) or close<=0:
                continue
            idx = times.searchsorted(grid,side="right")-1
            price = np.rint(prices[idx].astype(float)*100)
            valid = (idx>=0)&np.isfinite(price)&(price>0)
            n += valid
            up += valid & (price>round(close*100))
        for at,count,rising in zip(missing,n,up):
            saved[at] = (int(count),round(100*int(rising)/int(count),1) if count>=3 else None)
    result = []
    for point in points:
        count, share = saved[point["at"]]
        result.append(dict(**point,kind="情绪",size=count,sector=share,
                           edge=None if share is None else round(share-point["share"],1)))
    return result


def detail(engine,q,mapping,name,events,stocks,sealed,days):
    leaders, changes = transitions(events)
    mood = sector_breadth(engine,q,mapping,name,signals(engine,q))
    prior, older = days[-1][2],days[-2][2]
    touched = {code for _,code,hit in events if hit}
    prior_codes = {c for c,(_,hit) in (prior or {}).items() if hit and name in mapping.get(c,())}
    roles = []
    for code in sorted(touched|prior_codes):
        row = stocks.get(code)
        if not row or engine.close_sources.get(code) not in ("行情昨收","独立昨收"):
            continue
        labels = identity(code,row,sealed,prior,older,q.second)
        if code in leaders:
            labels.insert(0,"当前领封")
        if code in prior_codes and code in sealed:
            labels.append("晋级")
        if labels:
            roles.append(dict(code=code,labels=labels,pct=row["pct_change"]))
    return dict(name=name,roles=roles,prior=bool(prior),older=bool(older),
                events=sorted(changes+mood,key=lambda e:-e["at"]))
