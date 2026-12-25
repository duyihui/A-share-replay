"""Indexed replay events. Only publish the prefix through the acknowledged clock."""
from bisect import bisect_left, bisect_right
from collections import defaultdict
import numpy as np

import activity
import insights
import market_cycle
from sector_focus import MINUTES

PAGE = 50


def sector_crossings(engine, q, mapping):
    """First minute in each run with at least three qualifying stocks."""
    minute = np.array(MINUTES)
    midnight = np.datetime64(q.day, "ns")
    ends = midnight + minute.astype("timedelta64[s]")
    bases = midnight + insights.cutoff(minute, q.window).astype("timedelta64[s]")
    buckets = defaultdict(list)
    for code,(times,prices,_,_) in engine.fast_data_cache.items():
        names = mapping.get(code)
        if not names or not len(times):
            continue
        right = times.searchsorted(ends, side="right")-1
        left = np.maximum(0,times.searchsorted(bases, side="right")-1)
        start = np.rint(prices[left].astype(float)*100)
        last = np.rint(prices[right].astype(float)*100)
        changes = (last-start)*100/np.maximum(start,1)
        for i in np.flatnonzero((right>=0) & (start>0) & (changes>=q.threshold)):
            for name in set(names):
                buckets[name,int(i)].append((float(changes[i]),code))
    for (name,i), members in buckets.items():
        if len(members)<3 or len(buckets.get((name,i-1),()))>=3:
            continue
        best,code = max(members)
        yield (MINUTES[i],"板块","板块共振",code,name,
               f"{len(members)} 只达标 · 领涨 {best:+.2f}%")


def events(engine,q,mapping):
    key=(q.day,q.window,q.rise,q.fall,q.amount,q.limits,q.threshold)
    cache=getattr(engine,"_timeline",None)
    if not cache or cache[0] is not mapping or cache[1]!=key:
        times,rows=insights.index_events(engine,q)
        streams=defaultdict(list)
        touched=set()
        for at,(_,code,label,detail) in zip(times,rows):
            if not 33900<=at<=54000:
                continue
            group="停板" if "停" in label else "涨速"
            if group=="停板" and not q.limits:
                continue
            if label=="封涨停":
                label="回封" if code in touched else "首次涨停"
                touched.add(code)
            streams[group].append((at,group,label,code,"",detail))
        streams["板块"]=list(sector_crossings(engine,q,mapping))
        streams["情绪"]=[(v["at"],"情绪",v["label"],"","",f"上涨占比 {v['share']}%")
                         for v in market_cycle.signals(market_cycle.breadth(engine,q)[0])]
        streams["重点"]=streams["板块"]+streams["情绪"]
        streams["全部"]=streams["重点"]+streams["停板"]+streams["涨速"]
        index={}
        for group,items in streams.items():
            items.sort(key=lambda item:item[0])
            index[group]=([v[0] for v in items],items)
        engine._timeline=(mapping,key,index)
    return engine._timeline[2]


def page(engine,q,mapping):
    index=events(engine,q,mapping)
    times,rows=index[q.event_filter]
    end=bisect_right(times,q.second)
    before=bisect_left(times,q.second)
    page_no=min(q.event_page,max(0,(end-1)//PAGE))
    stop=end-page_no*PAGE
    # Keep exchange order for events in the same second, newest seconds first.
    visible=sorted(rows[max(0,stop-PAGE):stop],key=lambda x:-x[0])
    return dict(total=end,page=page_no,rows=visible,previous=times[before-1] if before else None,
                counts={k:bisect_right(v[0],q.second) for k,v in index.items()})


def next_time(engine,q,mapping):
    times,_=events(engine,q,mapping)[q.event_filter]
    i=bisect_right(times,q.second)
    return times[i] if i<len(times) else None


def report(engine,q,mapping,snap):
    index=events(engine,q,mapping)
    def prefix(key):
        times,rows=index[key]
        return rows[:bisect_right(times,q.second)]
    mood=insights.mood(engine,q,snap,mapping)
    money=activity.activity(engine,q,mapping)
    top=sorted(money["rows"],key=lambda g:-g["amount"])[:5] if money else []
    previous=[row for row in mood["previous"] if row["pct"] is not None]
    stats = snap["stats"]
    counts = {k:bisect_right(v[0],q.second) for k,v in index.items()}
    def clock(t):
        return f"{t//3600:02}:{t//60%60:02}:{t%60:02}"
    def stock(code):
        return f"{engine.get_stock_name(code)} {code}" if code else ""
    def ratio(a,b):
        return f"{a*100/b:.1f}%" if b else "暂无样本"
    kind={"industry":"行业","concept":"概念","region":"地区"}[q.kind]
    source={"iwencai":"问财原始","checked":"问财（行业路径核对）","eastmoney":"东方财富"}[q.source]
    title="收盘复盘" if q.second>=54000 else "盘中快照"
    text=[
        f"复盘啦 · {title}   {q.day}   截至 {clock(q.second)}",
        f"分类   {source} / {kind}",
        "", "一、市场表现",
        f"成交 {stats['total_stocks']} 只   上涨 {stats['up_count']}   平盘 {stats['flat_count']}   下跌 {stats['down_count']}",
        f"上涨占比 {ratio(stats['up_count'],stats['total_stocks'])}   涨停 {mood['sealed']}   跌停 {stats['limit_down_count']}",
        f"触板 {mood['hit']}   炸板未封 {len(mood['broken'])}   回封 {sum(x['sealed'] and x['breaks']>0 for x in mood['pool'])}   炸板率 {ratio(len(mood['broken']),mood['hit'])}",
    ]
    if mood["priorDay"] and mood["coverage"]*2>=len(engine.fast_data_cache):
        up=sum(x["promoted"] for x in previous)
        text.append(f"{mood['priorDay']} 涨停股今日晋级 {up}/{len(previous)}   {ratio(up,len(previous))}（只计已成交）")
    else:
        text.append("上一交易日收盘数据不足，未计算晋级率")
    text.extend(["", "二、成交额居前板块"])
    if top:
        text.append(f"{clock(money['at'])} 全市场估算成交额 {money['market']/1e8:,.2f} 亿元")
        text.extend(f"{g['name']}   {g['amount']/1e8:,.2f} 亿元   占比 {g['share']:.2f}%" for g in top)
    else:
        text.append("暂无有效成交额")
    text.extend(["", "三、当前封板集中板块"])
    text.extend([f"{g['name']}   {g['count']} 只   最早触板且仍封板 {stock(g['leader'])}"
                 for g in mood["groups"][:5]] or ["暂无封板记录"])
    text.extend(["", "四、关键事件",
                 f"情绪 {counts['情绪']}   板块共振 {counts['板块']}   停板变化 {counts['停板']}   涨速异动 {counts['涨速']}"])
    text.extend([f"{clock(t)}  {label}  {name} {stock(code)}  {detail}"
                 for t,_,label,code,name,detail in prefix("重点")] or ["暂无情绪或板块共振事件"])
    text.extend(["",f"板块共振按 {q.window} 个交易分钟涨幅达 {q.threshold:g}% 的个股至少 3 只统计，每分钟采样。",
                 "情绪按相对昨收的上涨占比每五分钟判断。涨跌停按成交价估算。板块可重叠，成交额不表示资金净流入。",
                 "停板、涨速次数按当前异动过滤条件统计。"])
    return {"text":"\n".join(text)}
