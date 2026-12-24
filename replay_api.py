"""Local replay API. One mutable engine at a time, independent browser clocks."""
import asyncio
import insights
import daily
import json
import logging
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from threading import Lock, Thread
from typing import Literal

import pandas as pd
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from config import SECTOR_MAPPING_CONFIG
from downloader import StockDataDownloader
from replay_cache import stamp
from replay_engine import ReplayEngine

app = FastAPI(title="A 股复盘", docs_url=None, redoc_url=None)
app.include_router(daily.router)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
app.add_middleware(GZipMiddleware, minimum_size=1500)
root = Path("data")
market_lock = Lock()
engine = revision = None
dimensions = ("industry", "concept", "region")


def tick_dir(day):
    folder = root / day.strftime("%Y%m%d")
    if (folder / "tick_data.parquet").is_file() or (folder / "tick").is_dir():
        return folder / "tick"
    return root / ("tick_" + day.strftime("%Y%m%d"))


@app.get("/api/quality/{day}")
def quality(day: date):
    folder = tick_dir(day)
    merged = folder.parent / "tick_data.parquet"
    expected = set(pd.read_csv(root / "eastmoney_all_stocks.csv", dtype=str).stock_code.str.zfill(6))
    issues={}
    if merged.is_file():
        try:
            codes, issues = insights.audit(merged,day)
        except (ValueError,OSError,AttributeError) as exc:
            raise HTTPException(422,"行情文件无法校验："+str(exc)) from exc
    else:
        codes = {p.stem for p in folder.glob("*.parquet")}
    return dict(total=len(expected),present=len(codes & expected),missing=sorted(expected-codes),
                issues=issues,invalid=len(issues["昨收无效"]) if issues else None)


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
        if day in merged or next(tick_dir(day).glob("*.parquet"), None):
            available.add(day)
    return dict(insights=True,days=sorted(available, reverse=True), merged=sorted(merged), today=date.today())


def market(day):
    global engine, revision
    path = tick_dir(day)
    folder = path.parent if path.name == "tick" else path
    key = (day, stamp(folder / "tick_data.parquet"), stamp(path),
           stamp(folder / f"stock_pre_close_{day:%Y%m%d}.csv"), stamp(root / "eastmoney_all_stocks.csv"))
    if key != revision:
        if not (folder / "tick_data.parquet").exists() and not next(path.glob("*.parquet"), None):
            raise HTTPException(404, "该日期暂无行情")
        candidate = ReplayEngine(str(path))
        if not candidate.load_all_stocks_parallel(max_workers=8):
            raise HTTPException(422, "未加载到有效行情")
        candidate.load_stock_names()
        candidate.detect_data_time_range()
        engine, revision = candidate, key
    return engine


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
        return dict(times=times.tolist(), prices=df.price.tolist(), volumes=df.vol.astype(int).tolist(),
                    sides=sides.where(sides.isin([0, 1]), -1).astype(int).tolist(),
                    close=float(e.fast_data_cache[code][3]))


class Query(BaseModel):
    day: date
    second: int = Field(ge=0, le=86399)
    mode: Literal["gain", "loss", "speed"] = "gain"
    speed_percent: bool = False
    source: Literal["iwencai", "eastmoney"] = "iwencai"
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
    sentiment: bool = False
    momentum: bool = False
    rapid: bool = False
    threshold: float = 3


def snapshot(q):
    with market_lock:
        e = market(q.day)
        stop, found = insights.interval(e, q) if q.monitor else (None, [])
        if stop is not None:
            q = q.model_copy(update={"second":stop})
        files = SECTOR_MAPPING_CONFIG[q.source + "_files"]
        maps = e._sector_maps(q.source, tuple(stamp(files[k]) for k in dimensions))
        e.industry_map, e.concept_map, e.region_map = maps
        snap = e.get_snapshot_at_time(datetime.combine(q.day, datetime.min.time()) + timedelta(seconds=q.second))
        leaders = e.stock_leaders(snap,q.mode,q.rank_count,speed_percent=q.speed_percent,window=q.window)
        sectors = {k: e.calculate_sector_rankings(snap, k, max(q.count, 30)).to_dict("records") for k in dimensions}
        mapping = maps[dimensions.index(q.kind)]
        members = [dict(stock_code=c, stock_name=e.get_stock_name(c), **s) for c, s in snap["stocks"].items()
                   if q.sector and q.sector in mapping.get(c, ())]
        rapid = {}
        moves = dict(insights.changes(e,q,snap)) if q.rapid or q.momentum else {}
        if q.rapid:
            rises = [dict(stock_code=c) for c,v in moves.items() if v >= q.threshold]
            for k, groups in zip(dimensions, maps):
                buckets = defaultdict(list)
                for row in rises:
                    for name in groups.get(row["stock_code"], ()):
                        buckets[name].append(row["stock_code"])
                rapid[k] = sorted(buckets.items(), key=lambda item: -len(item[1]))[:10]
        return dict(second=q.second,stats=snap["stats"], speed_percent=q.speed_percent,
                    leaders=json.loads(leaders.to_json(orient="records")),
                    sectors=sectors, members=members, events=found, rapid=rapid, stop=stop,
                    mood=insights.mood(e,q) if q.sentiment else None,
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


job_lock = Lock()
job = dict(busy=False, total=0, current="", progress=0, results=[])


@app.get("/api/download")
def progress():
    with job_lock:
        return {**job, "results": job["results"].copy()}


def download(days, workers, repair=False):
    def update(n, total):
        if total:
            job["progress"] = min(n / total, 1)
    try:
        for day in days:
            job.update(current=str(day), progress=0)
            try:
                code = day.strftime("%Y%m%d")
                loader = StockDataDownloader()
                if repair:
                    missing = quality(day)["missing"]
                    if not missing:
                        with job_lock:
                            job["results"].append([str(day),"已跳过","没有缺失代码"])
                        continue
                    loader.repair_codes = set(missing)
                    loader.stocks_df = loader.stocks_df[loader.stocks_df.stock_code.isin(missing)]
                saved, missed, merged = loader.download_all_stocks(
                    int(code), max_workers=workers, output_dir=f"data/{code}/tick", progress_callback=update)
                state = ("部分完成" if missed else "已完成") if merged else "未生成行情"
                detail = f"已获取 {saved} 只 · 未获取 {missed} 只"
            except Exception as exc:
                state, detail = "下载失败", str(exc)
            with job_lock:
                job["results"].append([str(day), state, detail])
    finally:
        job.update(busy=False, current="", progress=0)


@app.post("/api/download")
def submit(plan: Plan):
    days = [d for d in sorted(set(plan.days)) if date(2020, 1, 1) <= d <= date.today() and d.weekday() < 5
            and not (plan.skip and not plan.repair and (root / d.strftime("%Y%m%d") / "tick_data.parquet").is_file())]
    if not days:
        raise HTTPException(400, "没有待下载的交易日")
    with job_lock:
        if job["busy"]:
            raise HTTPException(409, "下载任务进行中")
        job.update(busy=True, total=len(days), results=[])
        Thread(target=download, args=(days, plan.workers, True) if plan.repair else (days, plan.workers), daemon=True).start()
    return progress()


app.mount("/", StaticFiles(directory="web/dist", html=True, check_dir=False))







