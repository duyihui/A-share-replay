"""Independent raw daily bars. Replay queries use a strict upper date bound."""
from contextlib import contextmanager
from datetime import date, timedelta, datetime
import json
import math
import trading_days
from pathlib import Path
import sqlite3
from threading import Lock, Thread, Event
from urllib.request import urlopen
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import pyarrow.parquet as pq
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/daily")
root = Path("data")
lock = Lock()
cancel = Event()
job = dict(busy=False, total=0, done=0, written=0, failed=0, errors=[], message="")

@contextmanager
def db():
    folder = root/"daily"
    folder.mkdir(parents=True,exist_ok=True)
    conn = sqlite3.connect(folder/"bars.sqlite",timeout=20)
    try:
        conn.execute("""CREATE TABLE IF NOT EXISTS bars(
            code TEXT,day TEXT,o REAL,h REAL,l REAL,c REAL,vol REAL,amount REAL,
            ref REAL,source TEXT,PRIMARY KEY(code,day)) WITHOUT ROWID""")
        fields={row[1] for row in conn.execute("PRAGMA table_info(bars)")}
        for col in ("turnover","change","pct"):
            if col not in fields:
                conn.execute(f"ALTER TABLE bars ADD COLUMN {col} REAL")
        conn.execute("CREATE INDEX IF NOT EXISTS days ON bars(day)")
        yield conn
        conn.commit()
    finally:
        conn.close()


def save(rows):
    if not rows:
        return 0
    with db() as conn:
        conn.executemany("""INSERT INTO bars(code,day,o,h,l,c,vol,amount,ref,source,turnover,change,pct) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(code,day) DO UPDATE SET
            o=excluded.o,h=excluded.h,l=excluded.l,c=excluded.c,vol=excluded.vol,
            amount=coalesce(excluded.amount,bars.amount),ref=coalesce(excluded.ref,bars.ref),
            turnover=excluded.turnover,change=excluded.change,pct=excluded.pct,
            source=excluded.source WHERE excluded.source IN ('搜狐','东方财富') OR
            (excluded.source='腾讯' AND bars.source NOT IN ('东方财富','搜狐')) OR bars.source='分时'""",
            [tuple(row)+(None,)*(13-len(row)) for row in rows])
        if rows[0][-1]=="分时":
            conn.executemany("UPDATE bars SET ref=?,amount=? WHERE code=? AND day=? AND source='腾讯' AND ref IS NULL",
                             [(r[8],r[7],r[0],r[1]) for r in rows])
        return conn.total_changes


def aggregate(path):
    day=datetime.strptime(path.parent.name,"%Y%m%d").date()
    if day>=date.today() and datetime.now().hour<15:
        raise ValueError("盘中不写入今日收盘")
    reader=pq.ParquetFile(path)
    parts=[]
    cols=["stock_code","datetime","price","vol","pre_close"]
    for batch in reader.iter_batches(columns=cols,batch_size=524288):
        df=batch.to_pandas()
        dt=df.datetime
        df=df[(dt>=pd.Timestamp(day)+pd.Timedelta(hours=9,minutes=15))&
              (dt<pd.Timestamp(day)+pd.Timedelta(hours=15,minutes=1))&
              (df.price>0)&(df.vol>=0)].copy()
        df["amount"]=df.price.astype(float)*df.vol*100
        parts.append(df.groupby("stock_code",observed=True,sort=False).agg(
            o=("price","first"),h=("price","max"),l=("price","min"),c=("price","last"),
            v=("vol","sum"),a=("amount","sum"),ref=("pre_close","first"),
            first=("datetime","min"),last=("datetime","max")).reset_index())
    bars=pd.concat(parts).groupby("stock_code",observed=True).agg(dict(
        o="first",h="max",l="min",c="last",v="sum",a="sum",ref="first",first="min",last="max"))
    return [(str(k),str(day),round(o,2),round(h,2),round(l,2),round(c,2),int(v),round(a,2),
             round(ref,2) if math.isfinite(ref) and ref>0 else None,"分时")
            for k,o,h,l,c,v,a,ref,first,last in bars.itertuples(name=None)
            if first.hour<12 and (last.hour,last.minute)>=(14,55) and v>0]


def universe():
    df=pd.read_csv(root/"eastmoney_all_stocks.csv",dtype=str)
    return dict(zip(df.stock_code.str.zfill(6),df.stock_name))


def optional_number(value):
    try:
        n=float(value)
        return n if math.isfinite(n) else None
    except (TypeError,ValueError):
        return None


def eastmoney(code,start,end):
    market=1 if code.startswith("6") else 0
    url=(f"https://push2his.eastmoney.com/api/qt/stock/kline/get?secid={market}.{code}"
         "&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61"
         f"&klt=101&fqt=0&beg={start:%Y%m%d}&end={end:%Y%m%d}")
    with urlopen(url,timeout=12) as response:
        data=json.load(response).get("data")
    if not data or data.get("code")!=code:
        raise ValueError("无匹配日线")
    rows=[]
    for raw in data.get("klines",[]):
        fields=raw.split(",")
        day=date.fromisoformat(fields[0])
        o,c,h,l,v=map(float,fields[1:6])
        if not (start<=day<=end and all(map(math.isfinite,(o,c,h,l,v))) and 0<l<=min(o,c)<=max(o,c)<=h and v>0):
            continue
        amount,pct,delta,turnover=map(optional_number,[fields[6],fields[8],fields[9],fields[10]])
        ref=round(c-delta,2) if delta is not None and c>delta else None
        rows.append((code,str(day),o,h,l,c,v,amount,ref,"东方财富",turnover,delta,pct))
    return rows


def sohu(code,start,end):
    url=(f"https://q.stock.sohu.com/hisHq?code=cn_{code}&start={start:%Y%m%d}"
         f"&end={end:%Y%m%d}&stat=1&order=D&period=d&rt=json")
    with urlopen(url,timeout=10) as response:
        result=json.loads(response.read().decode("gb18030"))
    if not result or result[0].get("status")!=0:
        raise ValueError("无匹配日线")
    rows=[]
    for fields in result[0]["hq"]:
        day=date.fromisoformat(fields[0])
        o,c,l,h,v=map(float,[fields[i] for i in (1,2,5,6,7)])
        if not (start<=day<=end and all(map(math.isfinite,(o,c,h,l,v))) and 0<l<=min(o,c)<=max(o,c)<=h and v>0):
            continue
        amount=optional_number(fields[8])
        turnover=optional_number(fields[9].rstrip("%"))
        delta=optional_number(fields[3])
        pct=optional_number(fields[4].rstrip("%"))
        ref=round(c-delta,2) if delta is not None and c>delta else None
        rows.append((code,str(day),o,h,l,c,v,round(amount*10000,2) if amount else None,
                     ref,"搜狐",turnover,delta,pct))
    return sorted(rows)


def fetch(code,start,end):
    from http.client import HTTPException as HTTPFailure
    errors=[]
    empty=False
    for name,provider in (("搜狐",sohu),("东方财富",eastmoney),("腾讯",tencent)):
        if cancel.is_set():
            return []
        try:
            rows=provider(code,start,end)
            if rows:
                return rows
            empty=True
        except (OSError,HTTPFailure,ValueError,TypeError,KeyError,IndexError,AttributeError) as exc:
            errors.append(f"{name} {exc}")
    if empty:
        return []
    raise ValueError(f"{start} 至 {end} · "+" · ".join(errors))


def tencent(code,start,end):
    symbol=("sh" if code.startswith("6") else "bj" if code.startswith(("4","8","92")) else "sz")+code
    rows=[]
    while start<=end and not cancel.is_set():
        stop=min(start+timedelta(days=359),end)
        url=f"https://web.ifzq.gtimg.cn/appstock/app/kline/kline?param={symbol},day,{start},{stop},360,"
        with urlopen(url,timeout=10) as response:
            data=json.load(response)
        if data.get("code")!=0 or not isinstance(data.get("data"),dict):
            raise ValueError("数据源未返回有效日线")
        for row in data["data"].get(symbol,{}).get("day",[]):
            d=date.fromisoformat(row[0])
            o,c,h,l,v=map(float,row[1:6])
            if start<=d<=stop and all(map(math.isfinite,(o,c,h,l,v))) and 0<l<=min(o,c)<=max(o,c)<=h and v>0:
                rows.append((code,str(d),o,h,l,c,v,None,None,"腾讯"))
        start=stop+timedelta(days=1)
    return rows


class Plan(BaseModel):
    start:date
    end:date
    codes:list[str]=Field(default_factory=list,max_length=6000)
    mode:str="increment"
    all_market:bool=False


def run(plan):
    job.update(written=0,done=0,failed=0,errors=[])
    try:
        if plan.mode in ("local","local_gaps"):
            items=[p for p in sorted(root.glob("????????/tick_data.parquet"))
                   if plan.start.strftime("%Y%m%d")<=p.parent.name<=plan.end.strftime("%Y%m%d")]
        else:
            items=list(dict.fromkeys(plan.codes)) or list(universe())
        with db() as conn:
            latest=dict(conn.execute("SELECT code,max(day) FROM bars WHERE source IN ('东方财富','搜狐','腾讯') AND day<=? GROUP BY code",(str(plan.end),)))
        job["total"]=len(items)
        def work(item):
            if cancel.is_set():
                return 0,None
            try:
                if plan.mode in ("local","local_gaps"):
                    rows=aggregate(item)
                    if plan.mode=="local_gaps":
                        if not rows:
                            raise ValueError("分时文件缺少早盘或尾盘成交")
                        return fill_gaps(rows),None
                elif plan.mode=="gaps":
                    return repair_code(item,plan.start,plan.end),None
                else:
                    start=plan.start
                    if plan.mode=="increment" and item in latest:
                        start=max(start,date.fromisoformat(latest[item])+timedelta(days=1))
                    if start>plan.end:
                        return 0,None
                    rows=fetch(item,start,plan.end)
                if not rows:
                    raise ValueError("所选区间无有效数据")
                return save(rows),None
            except Exception as exc:
                return 0,f"{item} · {exc}"
        with ThreadPoolExecutor(max_workers=1 if plan.mode in ("local","local_gaps") else 3) as pool:
            for n,(written,error) in enumerate(pool.map(work,items),1):
                if cancel.is_set():
                    break
                with lock:
                    job["done"]=n
                    job["written"]+=written
                    if error:
                        job["failed"]+=1
                        job["errors"]=(job["errors"]+[error])[-5:]
        job["message"]="已停止" if cancel.is_set() else "处理结束" if items else "无匹配的本地分时文件"
    except Exception as exc:
        job["message"]=str(exc)
    finally:
        job["busy"]=False


@router.post("/sync")
def sync(plan:Plan):
    if plan.mode not in ("local","local_gaps","gaps","range","increment") or not date(1990,1,1)<=plan.start<=plan.end<=date.today():
        raise HTTPException(400,"日期范围或模式无效")
    if plan.end==date.today() and datetime.now().hour<15:
        raise HTTPException(400,"收盘前请选择昨日或更早日期")
    if plan.mode not in ("local","local_gaps") and not plan.codes and not plan.all_market:
        raise HTTPException(400,"请指定股票或勾选全市场")
    if set(plan.codes)-universe().keys():
        raise HTTPException(400,"请输入名单内的六位股票代码")
    with lock:
        if job["busy"]:
            raise HTTPException(409,"已有日线任务正在运行")
        cancel.clear()
        job.update(busy=True,total=0,done=0,written=0,failed=0,errors=[],message="处理中")
        Thread(target=run,args=(plan,),daemon=True).start()
    return dict(job)


@router.post("/stop")
def stop():
    cancel.set()
    return {"ok":True}


@router.get("/status")
def status():
    with db() as conn:
        stats=conn.execute("SELECT count(*),min(day),max(day),count(distinct code) FROM bars").fetchone()
    return dict(job,stats=stats)


@router.get("/bars")
def history(before:date,codes:str=Query(max_length=150)):
    result={}
    with db() as conn:
        for code in codes.split(","):
            if len(code)!=6 or not code.isdigit():
                raise HTTPException(400,"无效股票代码")
            result[code]=conn.execute("""SELECT day,o,h,l,c,vol,amount,source,ref,turnover,change,pct FROM bars
                WHERE code=? AND day<? ORDER BY day DESC LIMIT 2000""",(code,str(before))).fetchall()[::-1]
        calendar=[x[0] for x in conn.execute("SELECT DISTINCT day FROM bars WHERE day<? ORDER BY day DESC LIMIT 2100",(str(before),))]
    return dict(rows=result,calendar=calendar[::-1])

@router.get("/catalog")
def catalog():
    names=universe()
    with db() as conn:
        return [[c,names.get(c,c),n,last] for c,n,last in conn.execute(
            "SELECT code,count(*),max(day) FROM bars GROUP BY code ORDER BY count(*) DESC,code")]


def ladder_days(before):
    """Only use a previous close as an estimate on consecutive observed sessions."""
    with db() as conn:
        days=[row[0] for row in conn.execute(
            "SELECT day FROM bars WHERE day<? GROUP BY day ORDER BY day DESC LIMIT 17",(str(before),))]
        result=[]
        cursor=before
        for i,d in enumerate(days[:15]):
            prior=date.fromisoformat(d)
            if prior != trading_days.previous(cursor):
                break
            prev = str(trading_days.previous(prior))
            result.append((d,conn.execute("""SELECT a.code,a.c,coalesce(a.ref,b.c)
                FROM bars a LEFT JOIN bars b ON b.code=a.code AND b.day=?
                WHERE a.day=?""",(prev,d)).fetchall()))
            cursor=prior
    return result








def fill_gaps(rows):
    """Insert absent bars and fill blank references only for matching closes."""
    if not rows:
        return 0
    with db() as conn:
        conn.executemany("""INSERT INTO bars(code,day,o,h,l,c,vol,amount,ref,source,turnover,change,pct)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(code,day) DO UPDATE SET ref=excluded.ref
            WHERE (bars.ref IS NULL OR bars.ref<=0) AND excluded.ref>0
            AND round(bars.c,2)=round(excluded.c,2)""",
            [tuple(row)+(None,)*(13-len(row)) for row in rows])
        return conn.total_changes


def repair_code(code,start,end):
    with db() as conn:
        known = {d for d, in conn.execute(
            "SELECT day FROM bars WHERE code=? AND day BETWEEN ? AND ? AND ref>0 AND c>0",
            (code,str(start),str(end)))}
    missing = set(trading_days.dates(start,end))-known
    if not missing or cancel.is_set():
        return 0
    rows = fetch(code,date.fromisoformat(min(missing)),date.fromisoformat(max(missing)))
    if cancel.is_set():
        return 0
    matches = [r for r in rows if r[0]==code and r[1] in missing]
    if not matches:
        raise ValueError("未返回缺口日期的成交记录，可能停牌或未上市")
    return fill_gaps(matches)


@router.get("/coverage")
def coverage(start:date,end:date):
    if not date(1990,1,1)<=start<=end<=date.today() or (end-start).days>3660:
        raise HTTPException(400,"请选择不超过十年的历史区间")
    size = len(universe())
    with db() as conn:
        counts = {d:(n,k) for d,n,k in conn.execute(
            """SELECT day,count(*),sum(CASE WHEN c>0 AND ref>0 AND vol>0 THEN 1 ELSE 0 END)
               FROM bars WHERE day BETWEEN ? AND ? GROUP BY day""",(str(start),str(end)))}
    rows=[]
    for d in reversed(trading_days.dates(start,end)):
        n,k = counts.get(d,(0,0))
        local = (root/d.replace("-","")/"tick_data.parquet").is_file()
        rows.append(dict(day=d,total=n,usable=k,local=local,
                         status="无记录" if not n else "覆盖不足" if k<size*.8 else "达标"))
    return dict(size=size,rows=rows,estimated=any(y not in trading_days.BREAKS for y in range(start.year,end.year+1)))
