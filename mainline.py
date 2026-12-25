"""Intraday breadth and first limit-up sequences at the replay cursor."""
from collections import defaultdict
import cross_day
import leadership
from lead_analysis import enrich
from insights import board_stream


def report(engine, q, mapping, stocks):
    valid = {c: s["pct_change"] > 0 for c, s in stocks.items()
             if engine.close_sources.get(c) in ("行情昨收", "独立昨收")}
    events = defaultdict(list)
    first, sealed = {}, set()
    for at, code, event in board_stream(engine, q):
        if at > q.second:
            break
        if code not in valid:
            continue
        if event in ("封涨停", "炸涨停"):
            for name in set(mapping.get(code, ())):
                events[name].append((int(at), code, event=="封涨停"))
        if event == "封涨停":
            first.setdefault(code, int(at))
            sealed.add(code)
        elif event == "炸涨停":
            sealed.discard(code)

    groups = defaultdict(list)
    for code in valid:
        for name in set(mapping.get(code, ())):
            groups[name].append(code)
    breadth = 100 * sum(valid.values()) / max(1, len(valid))
    rows = []
    for name, codes in groups.items():
        n = len(codes)
        hits = sorted((first[c], c) for c in codes if c in first)
        if n < 3 or not hits:
            continue
        start = hits[0][0]
        pioneers = [c for t, c in hits if t == start]
        following = [(t, c) for t, c in hits if t > start]
        current = sum(c in sealed for c in codes)
        up = 100 * sum(valid[c] for c in codes) / n
        score = .3 * up + 40 * min(current / 5, 1) + 30 * min(current * 10 / n, 1)
        rows.append(dict(name=name, size=n, up=round(up, 1), edge=round(up-breadth, 1),
                         score=round(score, 1), sealed=current, touched=len(hits),
                         start=start, pioneers=pioneers, followers=len(following),
                         next_at=following[0][0] if following else None))
    rows.sort(key=lambda x: (-x["score"], -x["sealed"], x["start"], x["name"]))
    enrich(engine, q, mapping, groups, events, rows[:q.count])
    focus = getattr(q,"lead_name","")
    days = cross_day.history(engine,q.day) if (rows or focus) and hasattr(engine,"get_stock_name") else None
    prior = days[-1][2] if days else None
    linked = leadership.detail(engine,q,mapping,focus,events[focus],stocks,sealed,days) if focus and days else None
    for row in rows[:q.count]:
        row["roles"] = cross_day.roles(prior,groups[row["name"]],stocks,first,sealed,row["pioneers"])
        window = row["windows"][-1]
        if (window.get("score") or 0) >= 60 and row["next_at"] and row["next_at"] <= window["end"]:
            for pick in row["roles"]:
                if pick["code"] in row["pioneers"] and pick["code"] in sealed:
                    pick["labels"].insert(0,"龙头候选")
    return dict(linked=linked,kind=q.kind, source=q.source, at=q.second, total=len(valid),
                excluded=len(stocks)-len(valid), breadth=round(breadth, 1),
                sealed=len(sealed), touched=len(first), rows=rows[:q.count])
