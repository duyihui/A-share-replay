"""Cumulative aggressor-side turnover, in yuan, on the replay clock."""
from bisect import bisect_right

import numpy as np
import pandas as pd

from activity import GRID


def build(e, day):
    frames = e.all_data
    sides = None
    if hasattr(frames, "table"):
        if "buyorsell" not in frames.table.column_names:
            return None
        col = frames.table["buyorsell"]
        # Decode only the side column, keeping the replay engine's smoothed order.
        parts = []
        for chunk in col.chunks:
            if hasattr(chunk, "dictionary_decode"):
                chunk = chunk.dictionary_decode()
            values = pd.to_numeric(chunk.to_numpy(zero_copy_only=False), errors="coerce")
            parts.append(np.where(values==0,0,np.where(values==1,1,-1)).astype("int8"))
        sides = np.concatenate(parts)
    grid = np.datetime64(day,"ns") + np.array(GRID,dtype="timedelta64[s]")
    history = np.zeros((len(e.fast_data_cache),2,len(grid)))
    streams = []
    for code,(times,prices,cum,_) in e.fast_data_cache.items():
        if cum is None or not len(times) or code not in getattr(frames,'spans',frames):
            continue
        if sides is None:
            df = frames[code]
            if "buyorsell" not in df:
                continue
            direction = pd.to_numeric(df.buyorsell,errors="coerce").to_numpy()
        else:
            a,b = frames.spans[code]
            direction = sides[a:b]
        if len(direction)!=len(times):
            continue
        ends = times.searchsorted(grid,side="right")
        lots = np.diff(cum.astype("int64"),prepend=0)
        amount = np.where(np.isfinite(prices)&(prices>0)&(lots>0),np.rint(prices.astype(float)*100)*lots,0.)
        for side in (0,1):
            sums = np.cumsum(np.where(direction==side,amount,0.))
            history[len(streams),side] = np.where(ends>0,sums[ends-1],0.)
        streams.append((code,times,prices,cum,direction,ends.astype("int32")))
    return (streams,history[:len(streams)]) if streams else None


def partial(streams, day, i):
    # Only materialize seconds within the active minute. No per-tick history copies.
    start = np.datetime64(day,"ns")+np.timedelta64(GRID[i],"s")
    delta = np.zeros((len(streams),2,60))
    first = np.fromiter((x[5][i] for x in streams),dtype=int)
    last = np.fromiter((x[5][i+1] for x in streams),dtype=int)
    if np.array_equal(first,last):
        return delta
    rows = np.repeat(np.arange(len(streams)),last-first)
    def collect(field):
        return np.concatenate([x[field][a:b] for x,a,b in zip(streams,first,last)])
    seconds = ((collect(1)-start).astype("timedelta64[ns]").astype("int64")+999999999)//1000000000
    price,volume,side = collect(2),collect(3).astype("int64"),collect(4)
    lots = np.diff(volume,prepend=0)
    starts = np.r_[0,np.flatnonzero(rows[1:]!=rows[:-1])+1]
    lots[starts] = volume[starts] - np.array([
        streams[j][3][first[j]-1] if first[j] else 0 for j in rows[starts]])
    valid = ((side==0)|(side==1)) & (seconds<60) & (lots>0) & np.isfinite(price) & (price>0)
    np.add.at(delta,(rows[valid],side[valid].astype(int),seconds[valid]),np.rint(price[valid].astype(float)*100)*lots[valid])
    return delta.cumsum(axis=2)


def report(e,q,mapping):
    i = bisect_right(GRID,q.second)-1
    if i<0:
        return {"message":"等待 09:25 首笔成交"}
    if not hasattr(e,"_flow_data"):
        e._flow_data = build(e,q.day)
    if e._flow_data is None:
        return {"message":"当日行情缺少逐笔买卖方向"}
    streams,history = e._flow_data
    cache = getattr(e,"_flow_groups",None)
    if cache is None or cache[0] is not mapping:
        groups = {}
        for j,(code,*_) in enumerate(streams):
            for name in set(mapping.get(code,())):
                if name:
                    groups.setdefault(name,[]).append(j)
        names = sorted(groups)
        ids = [groups[name] for name in names]
        members = np.array([j for group in ids for j in group],dtype=int)
        sectors = np.repeat(np.arange(len(names)),np.array([len(group) for group in ids],dtype=int)).astype(int)
        e._flow_groups = mapping,names,ids,members,sectors
    _,names,ids,members,sectors = e._flow_groups
    now = history[:,:,i]
    offset = q.second-GRID[i]
    if 0<offset<60 and i+1<len(GRID):
        if getattr(e,"_flow_minute",None)!=i:
            e._flow_delta = partial(streams,q.day,i)
            e._flow_minute = i
        now = now + e._flow_delta[:,:,offset]
    buys,sells = [np.bincount(sectors,weights=now[members,k],minlength=len(names)) for k in (0,1)]
    net = buys-sells
    overview = {}
    limit = getattr(q,"flow_limit",0)
    if limit:
        leaders = [k for k in np.argsort(-net,kind="stable") if net[k]>0][:limit]
        laggards = [k for k in np.argsort(net,kind="stable") if net[k]<0][:limit]
        lines = []
        for k in leaders+laggards:
            values = history[ids[k],:,:i].sum(axis=0)
            trend = (values[0]-values[1]).astype("int64").tolist()
            lines.append(dict(name=names[k],values=trend+[int(net[k])]))
        overview["overview"] = dict(times=[*GRID[:i],min(q.second,54000)],lines=lines,
                                    positive=int((net>0).sum()),negative=int((net<0).sum()),
                                    kind=q.flow_kind)
    score = {"net":net,"negative":-net,"in":buys,"out":sells}[q.flow_sort]
    term = q.flow_search.strip().casefold()
    order = [int(k) for k in np.argsort(-score,kind="stable") if term in names[k].casefold()]
    page = min(q.flow_page,max(0,(len(order)-1)//10))
    visible = order[page*10:page*10+10]
    if not visible:
        return {"message":"未找到匹配板块",**overview}
    selected = names.index(q.flow_name) if q.flow_name in names else visible[0]
    def row(k):
        return dict(name=names[k],buy=int(buys[k]),sell=int(sells[k]),count=len(ids[k]))
    def series(k,step):
        values = history[ids[k],:,:i:step].sum(axis=0)
        return [[GRID[j*step],int(a),int(b)] for j,(a,b) in enumerate(values.T)] + [
            [min(q.second,54000),int(buys[k]),int(sells[k])]]
    rows = []
    for k in visible:
        rows.append(dict(**row(k),trend=[a-b for _,a,b in series(k,5)]))
    return dict(rows=rows,total=len(order),page=page,selected=row(selected),points=series(selected,1),
                at=min(q.second,54000),kind=q.flow_kind,**overview)
