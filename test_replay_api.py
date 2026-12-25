import json
from collections import OrderedDict
from pathlib import Path
from tempfile import TemporaryDirectory
import pyarrow as pa
import pyarrow.parquet as pq
import replay_cache
import unittest
import numpy as np
from datetime import date, datetime
from unittest.mock import patch

import replay_api as api


class ReplayTests(unittest.TestCase):
    def test_pending_day_and_replaced_merge(self):
        day = date(2025, 12, 31)
        with TemporaryDirectory() as tmp, patch.object(api, 'root', Path(tmp)), \
                patch.object(api, 'markets', OrderedDict()), patch.object(api, 'ReplayEngine'):
            path = Path(tmp) / '20251231' / 'tick'
            path.mkdir(parents=True)
            (path / api.PENDING).touch()
            (path / '000001.parquet').touch()
            self.assertNotIn(day, api.dates()['days'])
            with self.assertRaises(api.HTTPException) as exc:
                api.market(day)
            self.assertEqual(exc.exception.status_code, 409)
            merged = path.parent / 'tick_data.parquet'
            merged.touch()
            self.assertIn(day, api.dates()['days'])
            api.market(day)
            (path / '000002.parquet').touch()
            api.market(day)
            self.assertEqual(api.ReplayEngine.call_count, 1)
            merged.write_bytes(b'published')
            api.market(day)
            self.assertEqual(api.ReplayEngine.call_count, 2)

    def test_microsecond_cache(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'tick_data.parquet'
            t = datetime(2025, 12, 31, 10, 0, 1, 123456)
            pq.write_table(pa.table(dict(
                stock_code=pa.array(['000001']).dictionary_encode(), stock_name=['A'],
                datetime=pa.array([t], type=pa.timestamp('us')), price=[10.],
                vol=pa.array([5], type=pa.int32()), pre_close=pa.array([9.], type=pa.float32())
            )), path)
            for mode in ['build', 'disk']:
                result, source = replay_cache.load_day(path, retain=False)
                self.assertEqual(source, mode)
                times = result[3]['000001'][0]
                self.assertEqual(times.dtype, np.dtype('datetime64[ns]'))
                self.assertEqual(times[0], np.datetime64(t))

    def test_sector_increment_and_rewind(self):
        engine = object.__new__(api.ReplayEngine)
        engine.industry_map = {i: ['all', str(i % 2)] for i in range(100)}
        rows = {i: dict(pct_change=1., volume=1) for i in range(100)}
        moved = {**rows, 0: dict(pct_change=11., volume=6)}
        for stocks in [rows, moved, rows, {**rows, 100: dict(pct_change=99.)}]:
            ranked = engine.calculate_sector_rankings(dict(stocks=stocks)).set_index('sector')
            self.assertEqual(ranked.loc['all', 'total_volume'], 105 if stocks is moved else 100)
            self.assertEqual(ranked.loc['0', 'avg_pct_change'], 1.2 if stocks is moved else 1.)
        engine.industry_map = {0: ['other']}
        self.assertEqual(engine.calculate_sector_rankings(dict(stocks=rows)).sector.tolist(), ['other'])

    def test_global_ranking_before_limit(self):
        engine = object.__new__(api.ReplayEngine)
        engine.get_stock_name = str
        times = np.array(["2025-12-31T09:30"], dtype="datetime64[ns]")
        engine.fast_data_cache = {c: (times, [10], None, 10) for c in "abc"}
        snap = dict(time=datetime(2025, 12, 31, 10), stocks={
            "a": dict(price=50, open_price=50, pct_change=400, volume=1),
            "b": dict(price=9, open_price=9, pct_change=-10, volume=100),
            "c": dict(price=11, open_price=11, pct_change=10, volume=2),
        })
        for key, high, low in [("volume", "b", "a"), ("speed", "a", "b"),
                               ("price", "a", "b"), ("stock_name", "c", "a"),
                               ("pct_change", "a", "b")]:
            for asc, code in [(True, low), (False, high)]:
                rows = engine.stock_leaders(snap, "gain", 1, sort_by=key, ascending=asc)
                self.assertEqual(rows.stock_code.tolist(), [code])
        engine.industry_map = {"a": ["AC"], "c": ["AC"], "b": ["B"]}
        def first(key, asc=False):
            return engine.calculate_sector_rankings(
                snap, "industry", 1, sort_by=key, ascending=asc).iloc[0]
        self.assertEqual(first("total_volume").sector, "B")
        self.assertEqual(first("total_volume", True).sector, "AC")
        self.assertEqual(first("stock_count").stock_count, 2)
        self.assertEqual(first("avg_pct_change").avg_pct_change, 205)
        self.assertEqual(first("avg_pct_change", True).sector, "B")

    def test_snapshot_seek_and_duplicate_ticks(self):
        engine = api.ReplayEngine("data/20251231")
        times = np.array(["2025-12-31T10:00", "2025-12-31T10:01",
                          "2025-12-31T10:01"], dtype="datetime64[ns]")
        engine.fast_data_cache = {"600000": (times, [10, 10.5, 11], [1, 2, 3], 10)}
        def at(minute, second):
            return engine.get_snapshot_at_time(datetime(2025, 12, 31, 10, minute, second))
        first = at(0, 0)
        self.assertEqual(at(0, 5)["stocks"], first["stocks"])
        self.assertEqual(at(1, 0)["stocks"]["600000"]["volume"], 3)
        self.assertEqual(at(1, 2)["stats"]["limit_up_count"], 1)
        self.assertEqual(at(0, 30)["stocks"]["600000"]["volume"], 1)
        self.assertEqual(first["stocks"]["600000"]["price"], 10)

    def test_speed_basis_and_lunch(self):
        engine = object.__new__(api.ReplayEngine)
        times = np.array(["2026-12-23T11:27", "2026-12-23T11:28", "2026-12-23T13:02"], dtype="datetime64[ns]")
        engine.fast_data_cache = {
            "a": (times, [11, 12, 12], None, 10),
            "b": (times, [9, 9.9, 9.9], None, 10),
        }
        engine.get_stock_name = str
        snap = dict(time=datetime(2026, 12, 23, 13, 2), stocks={
            "a": dict(price=12, pct_change=20, volume=1),
            "b": dict(price=9.9, pct_change=-1, volume=1),
        })
        points = engine.stock_leaders(snap, "speed", 1)
        percent = engine.stock_leaders(snap, "speed", 1, speed_percent=True)
        self.assertEqual(points.iloc[0].stock_code, "a")
        self.assertEqual(percent.iloc[0].stock_code, "b")
        self.assertAlmostEqual(percent.iloc[0].speed, 10)

    def test_day(self):
        dates = api.dates()["merged"] or api.dates()["days"]
        if not dates:
            self.skipTest("Requires local replay data")
        day = dates[0]
        stock = api.stocks(day)["stocks"][0][0]
        tape = api.trades(day, stock)
        self.assertEqual(tape["times"], sorted(tape["times"]))
        self.assertEqual(len(tape["prices"]), len(tape["volumes"]))
        self.assertEqual(len(tape["sides"]), len(tape["times"]))
        for second, mode in [(34200, "gain"), (46920, "speed"), (36900, "loss")]:
            q = api.Query(day=day, second=second, mode=mode, rapid=True, watch=[stock, "absent"])
            q.portfolio=[stock]
            data = api.snapshot(q)
            if tape.get("close_source")=="行情昨收":
                self.assertEqual(data["quotes"][stock][1],tape["close"])
            json.dumps(data, allow_nan=False)
            e = api.market(day)
            snapshot = e.get_snapshot_at_time(datetime.combine(day, datetime.min.time()) + api.timedelta(seconds=second))
            self.assertEqual(data["stats"], snapshot["stats"])
            self.assertNotIn("absent", data["watchlist"])
            if stock in snapshot["stocks"]:
                quote = snapshot["stocks"][stock]
                self.assertEqual(data["watchlist"][stock], (quote["price"], quote["pct_change"]))
            else:
                self.assertNotIn(stock, data["watchlist"])
            expected = e.stock_leaders(snapshot, mode)
            self.assertEqual([row["stock_code"] for row in data["leaders"]], list(expected.stock_code))
            if data["sectors"]["industry"]:
                g = data["sectors"]["industry"][0]
                q.sector = g["sector"]
                members = api.snapshot(q)["members"]
                self.assertEqual(len(members), g["stock_count"])
                if members:
                    q.selected_code = members[0]["stock_code"]
                    q.stock_table = q.sector_table = False
                    reduced = api.snapshot(q)
                    self.assertEqual(reduced["leaders"], [])
                    self.assertEqual(reduced["sectors"], {})
                    self.assertEqual(reduced["stats"], data["stats"])
                    self.assertEqual(reduced["members"], members)
                    self.assertIn(q.sector, reduced["affiliation"]["groups"]["industry"])

    def test_download_plan(self):
        days = [date(2024, 1, i) for i in (4, 5, 5, 6, 7)]
        with patch.object(api, "Thread") as thread, patch.object(api, "StockDataDownloader") as factory:
            with patch.object(api, "job", dict(busy=False, results=[])):
                api.submit(api.Plan(days=days, skip=False, workers=3))
                queue, workers = thread.call_args.kwargs["args"]
                self.assertEqual(queue, days[:2])
                factory.return_value.download_all_stocks.side_effect = [(20, 0, True), (10, 2, True)]
                api.download(queue, workers)
                self.assertFalse(api.progress()["busy"])
                self.assertEqual([r[1] for r in api.progress()["results"]], ["已完成", "部分完成"])


if __name__ == "__main__":
    unittest.main()
