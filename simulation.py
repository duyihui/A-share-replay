"""Isolated signal replay. Prices, balances and costs are integer cents."""
import numpy as np
import insights
import research


def quote(e, q, code, after=None):
    tape = e.fast_data_cache.get(code)
    if tape is None:
        return None
    times, prices, _, close = tape
    zero = np.datetime64(q.day, "ns")
    stop = times.searchsorted(zero + np.timedelta64(q.second, "s"), side="right")
    if after is None:
        idx = stop - 1
    else:
        idx = times.searchsorted(zero + np.timedelta64(after, "s"), side="right")
    if idx < 0 or idx >= stop or not np.isfinite(prices[idx]) or prices[idx] <= 0:
        return None
    price = round(float(prices[idx])*100)
    when = int((times[idx]-zero)/np.timedelta64(1,"s"))
    return when, price, close


def exit_order(e, q, pos):
    """A scheduled exit can execute immediately. A price signal needs another print."""
    tape = e.fast_data_cache.get(pos["code"])
    if tape is None:
        return None
    times, prices, _, close = tape
    zero = np.datetime64(q.day, "ns")
    start = times.searchsorted(zero + np.timedelta64(34200, "s"))
    stop = times.searchsorted(zero + np.timedelta64(q.second, "s"), side="right")
    deadline = zero + np.timedelta64(q.exit_at, "s")
    entry = pos["entry"]
    trigger = None
    for i in range(start, stop):
        if not np.isfinite(prices[i]) or prices[i] <= 0:
            continue
        at = int((times[i]-zero)/np.timedelta64(1,"s"))
        price = round(float(prices[i])*100)
        if trigger is None and times[i] >= deadline:
            trigger = (q.exit_at, "定时卖出")
        if trigger is not None:
            return (at, price, close), *trigger
        high = pos["high"] = max(pos["high"],price)
        if q.loss and (entry-price)*100/entry >= q.loss:
            trigger = (at,"止损")
        elif q.take and (price-entry)*100/entry >= q.take:
            trigger = (at,"止盈")
        elif q.trail and high > entry and (high-price)*100/high >= q.trail:
            trigger = (at,"移动止盈")
    return None


def run(q, load):
    initial = cash = peak = q.capital * 100
    budget = q.fixed*100 if q.allocation=="fixed" else initial // q.slots
    holds, fills, curve, profits = {}, [], [], []
    fees = slippage = blocked = 0
    worst = 0.
    for day in sorted(q.days):
        query = q.model_copy(update={"day":day})
        e, mapping = load(query)
        signals = research.backtest(e, query, mapping)["rows"]
        # Only overnight positions generate exits. Never create an exit for a new lot.
        orders = [(code,0,False) for code in holds]
        orders.extend((x["code"],x["at"],True) for x in signals)
        candidates = []
        for code, after, buy in orders:
            if buy:
                tick, reason = quote(e, query, code, after), "首次入选"
            else:
                order = exit_order(e, query, holds[code])
                if order is None:
                    blocked += int(query.second >= query.exit_at)
                    continue
                tick, after, reason = order
            if tick is None:
                blocked += 1
                continue
            at, ref, close = tick
            price = ref + (q.slip if buy else -q.slip)
            if not insights.trusted_close(e,code) or price <= 0 or not np.isfinite(close) or close <= 0:
                blocked += 1
                continue
            upper, lower = insights.bounds(code, e.get_stock_name(code), close)
            if (buy and (ref >= upper or price > upper)) or (not buy and (ref <= lower or price < lower)):
                blocked += 1
                continue
            candidates.append((at,buy,after,code,ref,price,reason))
        for at,buy,after,code,ref,price,reason in sorted(candidates):
            profit = None
            if buy:
                if code in holds or len(holds) >= q.slots:
                    blocked += 1
                    continue
                available = cash // (q.slots-len(holds)) if q.allocation=="cash" else min(cash,budget)
                qty = available // (price*100) * 100
                while qty and qty*price + int(qty*price*q.rate/10000+.5) > available:
                    qty -= 100
                if not qty:
                    blocked += 1
                    continue
            else:
                qty = holds[code]["qty"]
            total = qty * price
            fee = int(total*q.rate/10000+.5)
            fees += fee
            slippage += qty*q.slip
            if buy:
                cash -= total + fee
                holds[code] = dict(code=code,day=str(day),qty=qty,cost=total+fee,mark=ref,entry=price,high=price)
            else:
                cash += total - fee
                profit = total - fee - holds.pop(code)["cost"]
                profits.append(profit)
            fills.append(dict(day=str(day),at=at,code=code,side="买入" if buy else "卖出",
                              price=price,qty=qty,fee=fee,profit=profit,signal=after,reason=reason))
        stale = 0
        for code, pos in holds.items():
            tick = quote(e, query, code)
            if tick:
                pos["mark"] = tick[1]
            else:
                stale += 1
        equity = cash + sum(p["qty"]*p["mark"] for p in holds.values())
        peak = max(peak,equity)
        drawdown = (peak-equity)*100/peak
        worst = max(worst,drawdown)
        curve.append(dict(day=str(day),equity=equity,cash=cash,drawdown=drawdown,stale=stale))
        del e
    wins = [v for v in profits if v>0]
    losses = [-v for v in profits if v<0]
    ratio = (sum(wins)/len(wins))/(sum(losses)/len(losses)) if wins and losses else None
    return dict(curve=curve,fills=fills,positions=list(holds.values()),blocked=blocked,
                fees=fees,slippage=slippage,drawdown=worst,ratio=ratio,realized=sum(profits),
                closed=len(profits),wins=len(wins),gain=(curve[-1]["equity"]-initial)*100/initial)
