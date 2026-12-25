"""SSE scheduled closures, https://www.sse.com.cn/disclosure/dealinstruc/closed/list/"""
from datetime import date, timedelta

# SSE annual schedules c_20231226_5733941, c_20241223_10767110, c_20251222_10802510.
BREAKS = {
    2024: ((101,101),(209,217),(404,406),(501,505),(610,610),(915,917),(1001,1007)),
    2025: ((101,101),(128,204),(404,406),(501,505),(531,602),(1001,1008)),
    2026: ((101,103),(215,223),(404,406),(501,505),(619,621),(925,927),(1001,1007)),
}


def session(day: date):
    md = day.month*100 + day.day
    return day.weekday()<5 and not any(a<=md<=b for a,b in BREAKS.get(day.year,()))


def holidays():
    return [str(d)
            for year in BREAKS for i in range((date(year+1,1,1)-date(year,1,1)).days)
            if (d:=date(year,1,1)+timedelta(days=i)).weekday()<5 and not session(d)]


def previous(day):
    day -= timedelta(days=1)
    while not session(day):
        day -= timedelta(days=1)
    return day


def dates(start,end):
    return [str(d) for i in range((end-start).days+1)
            if session(d := start+timedelta(days=i))]
