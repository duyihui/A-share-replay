"""Local replay API. Bounded day cache with independent browser clocks."""
import asyncio
import activity
import mainline
import lead_analysis
import cross_day
import service_version
import industry_audit
import timeline
import trading_days
import market_cycle
from functools import lru_cache
import sector_focus
import sector_flow
import journals
import insights
import research
import simulation
import daily
import json
import logging
import math
import os
import re
import shutil
import sqlite3
from contextlib import closing
from contextlib import contextmanager
from collections import defaultdict, OrderedDict
from datetime import date, datetime, timedelta
from pathlib import Path
from threading import Lock, Thread
from typing import Literal

import pandas as pd
import psutil
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from config import SECTOR_MAPPING_CONFIG
from downloader import StockDataDownloader, DownloadControl, Cancelled
from replay_cache import stamp, PENDING
from replay_engine import ReplayEngine

app = FastAPI(title="A 股复盘", docs_url=None, redoc_url=None)
app.include_router(daily.router)
app.include_router(journals.router)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
app.add_middleware(GZipMiddleware, minimum_size=1500)
root = Path("data")
market_lock = Lock()
markets = OrderedDict()
dimensions = ("industry", "concept", "region")


def tick_dir(day):
    folder = root / day.strftime("%Y%m%d")
    if (folder / "tick_data.parquet").is_file() or (folder / "tick").is_dir():
        return folder / "tick"
    return root / ("tick_" + day.strftime("%Y%m%d"))


def audit_file(merged):
    _, size, modified = stamp(merged)
    return merged.parent / ".cache" / f"quality-{size}-{modified}.json"


def daily_traded(day):
    db = root / "daily" / "bars.sqlite"
    if not db.is_file():
        return None
    try:
        with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as conn:
            return {code for code, in conn.execute(
                "SELECT code FROM bars WHERE day=? AND vol>0", (day.isoformat(),))}
    except sqlite3.Error:
        logging.warning("无法读取日线，跳过交叉校验")
        return None


@app.get("/api/industry-audit")
def industry_report():
    try:
        return industry_audit.audit(stamp(SECTOR_MAPPING_CONFIG["iwencai_files"]["industry"]))[1]
    except (OSError, ValueError) as exc:
        raise HTTPException(422,"行业路径核对不可用，请改用原始映射") from exc


@app.get("/api/quality/{day}")
def quality(day: date):
    folder = tick_dir(day)
    merged = folder.parent / "tick_data.parquet"
    expected = set(pd.read_csv(root / "eastmoney_all_stocks.csv", dtype=str).stock_code.str.zfill(6))
    issues={}
    if merged.is_file():
        summary = audit_file(merged)
        try:
            codes, issues = insights.audit(merged,day)
        except (ValueError,OSError,AttributeError) as exc:
            raise HTTPException(422,"行情文件无法校验："+str(exc)) from exc
    else:
        codes = {p.stem for p in folder.glob("*.parquet")}
    suspect = set().union(*(issues.get(k, []) for k in ("昨收无效","昨收不一致","成交价无效","时间异常")))
    if merged.is_file() and issues:
        try:
            summary.parent.mkdir(exist_ok=True)
            summary.write_text(json.dumps(dict(present=len(codes & expected), total=len(expected),
                                               abnormal=len(suspect))), encoding="utf8")
        except OSError:
            logging.warning("校验摘要未保存")
    traded = daily_traded(day)
    evidence = traded or set()
    compared = evidence & codes
    usable = compared - suspect
    return dict(daily_matched=len(compared), daily_usable=len(usable) if issues else None,
                daily_count=None if traded is None else len(traded),
                confirmed=sorted((expected - codes) & evidence),
                unverified=sorted(expected - codes - evidence),
                outside=sorted(evidence - expected - codes),
                total=len(expected),present=len(codes & expected),missing=sorted(expected-codes),
                abnormal=sorted(suspect & expected),
                issues=issues,invalid=len(set(issues["昨收无效"]) | set(issues["昨收不一致"])) if issues else None)


def replay_files(folder):
    cache = folder / ".cache"
    if cache.resolve() != root.resolve() / folder.name / ".cache":
        return []
    return [p for p in cache.glob("replay-*.arrow")
            if re.fullmatch(r"replay-v1-\d+-\d+\.arrow", p.name) and p.is_file() and not p.is_symlink()]


@app.get("/api/storage")
def storage():
    days = {}
    for folder in root.iterdir():
        if not folder.is_dir() or not re.fullmatch(r"\d{8}", folder.name):
            continue
        merged = folder / "tick_data.parquet"
        tick = folder / "tick"
        try:
            with os.scandir(tick) as entries:
                parts = sum(p.stat().st_size for p in entries if p.name.endswith(".parquet") and p.is_file())
        except FileNotFoundError:
            parts = 0
        try:
            report = json.loads(audit_file(merged).read_text(encoding="utf8"))
        except (OSError, ValueError):
            report = None
        try:
            d = datetime.strptime(folder.name,"%Y%m%d").date()
            days[str(d)] = dict(merged=merged.stat().st_size if merged.is_file() else 0,
                                parts=parts, pending=(tick/PENDING).exists(), report=report,
                                cache=sum(p.stat().st_size for p in replay_files(folder)))
        except (FileNotFoundError, ValueError):
            continue
    return dict(days=days, free=shutil.disk_usage(root).free)


@app.delete("/api/storage/{day}/cache")
def clear_cache(day: date):
    with job_lock:
        if job["busy"]:
            raise HTTPException(409, "下载期间请勿清理缓存")
        folder = root / day.strftime("%Y%m%d")
        if not (folder / "tick_data.parquet").is_file():
            raise HTTPException(409, "未找到可重建缓存的合并行情")
        for file in replay_files(folder):
            file.unlink(missing_ok=True)
    return {"cleared": True}


@app.get("/api/service")
def service_info():
    return dict(application="a-share-replay", version=service_version.VERSION, pid=os.getpid())


@app.get("/api/dates")
def dates():
    available, merged = set(), set()
    for folder in root.iterdir():
        try:
            day = datetime.strptime(folder.name.removeprefix("tick_"), "%Y%m%d").date()
        except ValueError:
            continue
        if (folder / "tick_data.parquet").is_file():
            merged.add(day)
        path = tick_dir(day)
        if day in merged or (not (path / PENDING).exists() and next(path.glob("*.parquet"), None)):
            available.add(day)
    return dict(insights=True,holidays=trading_days.holidays(),days=sorted(available, reverse=True), merged=sorted(merged), today=date.today())


def market(day):
    path = tick_dir(day)
    folder = path.parent if path.name == "tick" else path
    merged = folder / "tick_data.parquet"
    if not merged.is_file() and (path / PENDING).exists():
        raise HTTPException(409, "该日期下载尚未合并，请等待完成或重试下载")
    # Writes to individual files during a repair do not invalidate the published day.
    key = (day, stamp(merged) if merged.is_file() else stamp(path),
           stamp(folder / f"stock_pre_close_{day:%Y%m%d}.csv"), stamp(root / "eastmoney_all_stocks.csv"))
    if key in markets:
        markets.move_to_end(key)
        return markets[key]
    if not merged.is_file() and not next(path.glob("*.parquet"), None):
        raise HTTPException(404, "该日期暂无行情")
    for old in list(markets):
        if old[0] == day or getattr(markets[old], "cache_mode", "legacy") == "legacy":
            del markets[old]
    # Only retain one previous Arrow day. Leave headroom for the next load.
    while markets and (len(markets) >= 2 or psutil.virtual_memory().available < 1024**3):
        markets.popitem(last=False)
    candidate = ReplayEngine(str(path))
    if not candidate.load_all_stocks_parallel(max_workers=8, retain=False):
        raise HTTPException(422, "未加载到有效行情")
    candidate.load_stock_names()
    candidate.detect_data_time_range()
    if not merged.is_file() and (path / PENDING).exists():
        raise HTTPException(409, "行情正在更新，请稍后重试")
    if psutil.virtual_memory().available < 512 * 1024**2:
        markets.clear()
    markets[key] = candidate
    return candidate


comparison_lock = Lock()


@lru_cache(maxsize=24)
def comparison_curve(day, signature):
    # A separate engine avoids displacing the live replay or holding market_lock.
    e = ReplayEngine(str(tick_dir(day)))
    if not e.load_all_stocks_parallel(max_workers=2, retain=False):
        raise ValueError("行情为空")
    return market_cycle._series(e.fast_data_cache,day,e.close_sources)[0]


@app.get("/api/comparison-curve/{day}")
def comparison_day(day:date, before:date):
    if day >= before:
        raise HTTPException(400,"只能比较回放日前的行情")
    path = tick_dir(day)
    folder = path.parent if path.name=="tick" else path
    merged = folder/"tick_data.parquet"
    if not merged.is_file():
        raise HTTPException(404,"没有合并分时文件")
    signature = (stamp(merged),stamp(folder/f"stock_pre_close_{day:%Y%m%d}.csv"))
    with comparison_lock:
        try:
            return comparison_curve(day,signature)
        except (ValueError, OSError, RuntimeError, KeyError) as exc:
            raise HTTPException(422,"无法计算历史情绪曲线") from exc


@app.get("/api/day/{day}")
def stocks(day: date):
    with market_lock:
        e = market(day)
        return dict(stocks=[[c, e.get_stock_name(c)] for c in sorted(e.all_data)],
                    start=e.data_start_time.strftime("%H:%M:%S"), cache=getattr(e, "cache_mode", "local"))


@app.get("/api/day/{day}/{code}")
def trades(day: date, code: str):
    with market_lock:
        e = market(day)
        if code not in e.all_data:
            raise HTTPException(404, "未找到股票")
        df = e.all_data[code]
        times = (df.datetime - df.datetime.dt.normalize()).dt.total_seconds().astype(int)
        sides = pd.to_numeric(df["buyorsell"], errors="coerce") if "buyorsell" in df else pd.Series(-1, index=df.index)
        close = float(e.fast_data_cache[code][3])
        trusted = insights.trusted_close(e,code)
        return dict(close_source=e.close_sources.get(code),bounds=insights.bounds(code, e.get_stock_name(code), close) if trusted else None, times=times.tolist(), prices=df.price.tolist(), volumes=df.vol.astype(int).tolist(),
                    boards=insights.board_events(code, e.get_stock_name(code), close, df.price) if trusted else [],
                    sides=sides.where(sides.isin([0, 1]), -1).astype(int).tolist(),
                    close=close)


@app.get("/api/board-history/{day}/{code}")
def board_history(day: date, code: str):
    if len(code)!=6 or not code.isascii() or not code.isdigit():
        raise HTTPException(422, "股票代码应为六位数字")
    return research.history(root, dates()["merged"], day, code)


class Query(BaseModel):
    portfolio: list[str] = Field(default_factory=list, max_length=200)
    watch: list[str] = Field(default_factory=list, max_length=200)
    day: date
    second: int = Field(ge=0, le=86399)
    mode: Literal["gain", "loss", "speed"] = "gain"
    stock_sort: Literal["stock_name", "price", "pct_change", "speed", "volume"] | None = None
    stock_asc: bool = False
    sector_sort: Literal["sector", "avg_pct_change", "stock_count", "total_volume"] = "avg_pct_change"
    sector_asc: bool = False
    speed_percent: bool = False
    source: Literal["iwencai", "checked", "eastmoney"] = "checked"
    kind: Literal["industry", "concept", "region"] = "industry"
    sector: str = ""
    count: int = Field(15, ge=5, le=50)
    window: int = Field(5, ge=1, le=30)
    rise: float | None = 3
    fall: float | None = -3
    amount: float | None = None
    limits: bool = True
    monitor: bool = True
    after: int | None = None
    pause: str = ""
    extra_pause: list[str] = Field(default_factory=list)
    rank_count: int = Field(20,ge=1,le=100)
    rules: research.Rules | None = None
    compare_days: bool = False
    flow_limit: int = Field(0,ge=0,le=10)
    flow_kind: Literal["industry","concept","region"] | None = None
    flow_sort: Literal["net","negative","in","out"] = "net"
    flow_search: str = Field("",max_length=60)
    flow_name: str = Field("",max_length=200)
    flow_page: int = Field(0,ge=0)
    timeline: bool = False
    event_filter: Literal["全部","重点","停板","涨速","板块","情绪"] = "重点"
    event_page: int = Field(0,ge=0)
    cycle: bool = False
    cross: bool = False
    effects: bool = False
    lead_name: str = Field("",max_length=200)
    mainline: bool = False
    activity: bool = False
    prior_hot: bool = False
    resonance: bool = False
    focus: bool = False
    rotation: bool = False
    sentiment: bool = False
    active_only: bool = False
    selected_code: str = Field("", max_length=12)
    sector_table: bool = True
    stock_table: bool = True
    momentum: bool = False
    rapid: bool = False
    threshold: float = Field(3, gt=0)


class Backtest(Query):
    rules: research.Rules
    horizon: Literal[5, 15, 30] = 15


def research_market(q):
    with market_lock:
        e = market(q.day)
        files = SECTOR_MAPPING_CONFIG[("iwencai" if q.source=="checked" else q.source) + "_files"]
        maps = e._sector_maps(q.source, tuple(stamp(files[k]) for k in dimensions))
        mapping = maps[dimensions.index(q.kind)]
    return e, mapping


@app.post("/api/backtest")
def backtest(q: Backtest):
    e, mapping = research_market(q)
    return research.backtest(e, q, mapping)


class Simulation(Backtest):
    days: list[date] = Field(min_length=1,max_length=10)
    capital: int = Field(100000, ge=1000, le=100000000)
    slots: int = Field(5, ge=1, le=20)
    rate: float = Field(3, ge=0, le=100)
    slip: int = Field(1, ge=0, le=100)
    exit_at: int = Field(34200, ge=34200, le=54000)
    take: float = Field(0, ge=0, le=100)
    loss: float = Field(0, ge=0, le=100)
    trail: float = Field(0, ge=0, le=100)
    allocation: Literal["equal","cash","fixed"] = "equal"
    fixed: int = Field(10000, ge=1, le=100000000)


@app.post("/api/simulation")
def simulate(q: Simulation):
    if 41400 < q.exit_at < 46800:
        raise HTTPException(422,"定时卖出不能设在午休期间")
    if (len(set(q.days)) != len(q.days) or max(q.days)>q.day or
            not set(q.days).issubset(dates()["merged"]) or not 34200<=q.second<=54000):
        raise HTTPException(422,"请选择不晚于回放日的合并行情，且回放时间在开盘到收盘之间")
    return simulation.run(q, research_market)


@app.post("/api/timeline/{action}")
def review_events(action: Literal["next","report"], q: Query):
    with market_lock:
        e = market(q.day)
        files = SECTOR_MAPPING_CONFIG[("iwencai" if q.source=="checked" else q.source) + "_files"]
        maps = e._sector_maps(q.source, tuple(stamp(files[k]) for k in dimensions))
        mapping = maps[dimensions.index(q.kind)]
        if action=="next":
            return {"at":timeline.next_time(e,q,mapping)}
        at = datetime.combine(q.day,datetime.min.time())+timedelta(seconds=q.second)
        return timeline.report(e,q,mapping,e.get_snapshot_at_time(at))


def snapshot(q):
    with market_lock:
        e = market(q.day)
        stop, found = insights.interval(e, q) if q.monitor else (None, [])
        if stop is not None:
            q = q.model_copy(update={"second":stop})
        files = SECTOR_MAPPING_CONFIG[("iwencai" if q.source=="checked" else q.source) + "_files"]
        maps = e._sector_maps(q.source, tuple(stamp(files[k]) for k in dimensions))
        e.industry_map, e.concept_map, e.region_map = maps
        snap = e.get_snapshot_at_time(datetime.combine(q.day, datetime.min.time()) + timedelta(seconds=q.second))
        leaders = e.stock_leaders(snap, q.mode, q.rank_count, speed_percent=q.speed_percent,
                                  window=q.window, sort_by=q.stock_sort, ascending=q.stock_asc) if q.stock_table else None
        sectors = {
            k: e.calculate_sector_rankings(
                snap, k, max(q.count, 30),
                sort_by=q.sector_sort if k == q.kind else "avg_pct_change",
                ascending=k == q.kind and q.sector_asc,
            ).to_dict("records") for k in dimensions if q.sector_table and (not q.active_only or k == q.kind)
        }
        mapping = maps[dimensions.index(q.kind)]
        members = [dict(stock_code=c, stock_name=e.get_stock_name(c), **s) for c, s in snap["stocks"].items()
                   if q.sector in mapping.get(c, ())] if q.sector else []
        rapid = {}
        moves = dict(insights.changes(e,q,snap)) if q.rules or q.rapid or q.momentum or q.resonance else {}
        if q.rapid:
            rises = [dict(stock_code=c) for c,v in moves.items() if v >= q.threshold]
            for k, groups in zip(dimensions, maps):
                buckets = defaultdict(list)
                for row in rises:
                    for name in groups.get(row["stock_code"], ()):
                        buckets[name].append(row["stock_code"])
                rapid[k] = sorted(buckets.items(), key=lambda item: -len(item[1]))[:10]
        watchlist = {code: (row["price"], row["pct_change"]) for code in q.watch
                     if (row := snap["stocks"].get(code)) is not None}
        quotes = {}
        for code in q.portfolio:
            if code in e.fast_data_cache:
                # The chart may substitute the day's first trade for a missing prior close.
                close = (float(e.fast_data_cache[code][3]) if e.close_sources.get(code) in
                         ("行情昨收","独立昨收") else 0)
                price = snap["stocks"].get(code, {}).get("price") or 0
                quotes[code] = (float(price) if math.isfinite(price) else 0,
                                close if math.isfinite(close) else 0)
        return dict(second=q.second,stats=snap["stats"], speed_percent=q.speed_percent, watchlist=watchlist,
                    quotes=quotes,
                    ranking=[q.stock_sort or q.mode, q.stock_asc, q.rank_count, q.window, q.speed_percent],
                    affiliation=dict(code=q.selected_code,source=q.source,
                                     groups={k:sorted(set(m.get(q.selected_code, ()))) for k,m in zip(dimensions,maps)}) if q.selected_code else None,
                    leaders=json.loads(leaders.to_json(orient="records")) if leaders is not None else [],
                    sector=q.sector, sectors=sectors, members=members, events=found, rapid=rapid, stop=stop,
                    screened=research.screen(e,snap["stocks"],moves,mapping,q.rules) if q.rules else None,
                    comparison=research.compare(root,e,q,snap["stocks"],mapping) if q.compare_days else None,
                    flow=sector_flow.report(e,q,maps[dimensions.index(q.flow_kind)]) if q.flow_kind else None,
                    timeline=timeline.page(e,q,mapping) if q.timeline else None,
                    cycle=market_cycle.snapshot(e,q,snap) if q.cycle else None,
                    cross=cross_day.cross(e,q,mapping,snap["stocks"]) if q.cross else None,
                    trends=cross_day.trends(e,q.day) if q.effects else None,
                    effects=lead_analysis.effects(e,q,snap["stocks"]) if q.effects else None,
                    mainline=mainline.report(e,q,mapping,snap["stocks"]) if q.mainline else None,
                    activity=activity.activity(e,q,mapping) if q.activity else None,
                    prior_hot=activity.prior_hot(e,q,mapping,snap) if q.prior_hot else None,
                    resonance=activity.resonance(mapping,moves,q.threshold,q.selected_code) if q.resonance else [],
                    focus=sector_focus.focus(e,q,mapping,members) if q.focus and q.sector else None,
                    rotation=insights.rotation(e,q,mapping) if q.rotation else None,
                    mood=insights.mood(e, q, snap, mapping) if q.sentiment else None,
                    momentum=insights.momentum(mapping,moves,q.threshold) if q.momentum else [])


@app.websocket("/api/replay")
async def replay(ws: WebSocket):
    if ws.headers.get("origin") != "http://" + ws.headers["host"]:
        return await ws.close(code=1008)
    await ws.accept()
    try:
        while True:
            payload = await ws.receive_json()
            try:
                result = await asyncio.to_thread(snapshot, Query.model_validate(payload))
                await ws.send_json(result)
            except Exception as exc:
                logging.exception("行情更新失败")
                await ws.send_json({"error": str(exc)})
    except WebSocketDisconnect:
        pass


class Plan(BaseModel):
    days: list[date] = Field(min_length=1, max_length=10000)
    workers: int = Field(50, ge=1, le=100)
    skip: bool = True
    repair: bool = False
    abnormal: bool = False
    confirmed_only: bool = False


job_lock = Lock()
job = dict(busy=False, total=0, current="", progress=0, results=[])
control = DownloadControl()


@contextmanager
def writer_lock():
    # Both local servers share a data directory. The OS releases the lock on exit.
    folder = root / ".cache"
    folder.mkdir(exist_ok=True)
    with (folder / "download.lock").open("a+b") as stream:
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("另一服务正在下载，请等待完成") from exc
        yield


@app.get("/api/download")
def progress():
    with job_lock:
        return {**job, "results": job["results"].copy(), "paused": control.paused and job["busy"],
                "cancelling": control.cancelled and job["busy"]}


@app.post("/api/download/{action}")
def manage(action: Literal["pause", "resume", "cancel"]):
    with job_lock:
        if not job["busy"]:
            raise HTTPException(409, "当前没有下载任务")
        control.change(action)
    return progress()


def download(days, workers, repair=False, abnormal=False, confirmed_only=False):
    try:
        with writer_lock():
            run_days(days, workers, repair, abnormal, confirmed_only)
    except Cancelled:
        with job_lock:
            job["results"].append([job["current"], "已取消", "已完成的分股文件保留，可重新提交"])
    except Exception as exc:
        with job_lock:
            job["results"].append(["", "下载失败", str(exc)])
    finally:
        with job_lock:
            job.update(busy=False, current="", progress=0, phase="")


def run_days(days, workers, repair, abnormal, confirmed_only):
    def notify(**info):
        with job_lock:
            job.update(info)
    def update(n, total):
        if total:
            notify(progress=min(n / total, 1))
    for day in days:
        control.checkpoint()
        notify(current=str(day), progress=0, phase="核对数据", done=0, size=0, rate=0,
               eta=None, failures=[], failed=0, servers=[])
        try:
            code = day.strftime("%Y%m%d")
            loader = StockDataDownloader()
            loader.control = control
            loader.notify = notify
            if repair:
                missing = quality(day)["abnormal" if abnormal else "confirmed" if confirmed_only else "missing"]
                control.checkpoint()
                if not missing:
                    with job_lock:
                        job["results"].append([str(day),"已跳过","没有待修复代码"])
                    continue
                loader.repair_codes = set(missing)
                if abnormal:
                    loader.replace_codes = set(missing)
                loader.stocks_df = loader.stocks_df[loader.stocks_df.stock_code.isin(missing)]
            saved, missed, merged = loader.download_all_stocks(
                int(code), max_workers=workers, output_dir=str(root/code/"tick"), progress_callback=update)
            state = ("部分完成" if missed else "已完成") if merged else "未生成行情"
            detail = f"已获取 {saved} 只 · 未获取 {missed} 只"
        except Cancelled:
            raise
        except Exception as exc:
            state, detail = "下载失败", str(exc)
        with job_lock:
            job["results"].append([str(day), state, detail])


@app.post("/api/download")
def submit(plan: Plan):
    global control
    if plan.confirmed_only and (not plan.repair or plan.abnormal):
        raise HTTPException(400, "日线交叉校验仅适用于补缺")
    if plan.abnormal and not plan.repair:
        raise HTTPException(400, "异常重抓需要指定修复模式")
    days = [d for d in sorted(set(plan.days)) if date(2020, 1, 1) <= d <= date.today() and trading_days.session(d)
            and not (plan.skip and not plan.repair and (root / d.strftime("%Y%m%d") / "tick_data.parquet").is_file())]
    if not days:
        raise HTTPException(400, "没有待下载的交易日")
    with job_lock:
        if job["busy"]:
            raise HTTPException(409, "下载任务进行中")
        control = DownloadControl()
        job.clear()
        job.update(busy=True, total=len(days), results=[], current="", progress=0, phase="排队中")
        args = (days, plan.workers, True, plan.abnormal, plan.confirmed_only) if plan.repair else (days, plan.workers)
        Thread(target=download, args=args, daemon=True).start()
    return progress()


app.mount("/", StaticFiles(directory="web/dist", html=True, check_dir=False))







