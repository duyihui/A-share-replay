import json
import unittest
import numpy as np
from datetime import date, datetime
from unittest.mock import patch

import replay_api as api


class ReplayTests(unittest.TestCase):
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
        dates = api.dates()["days"]
        if not dates:
            self.skipTest("Requires local replay data")
        day = dates[0]
        stock = api.stocks(day)["stocks"][0][0]
        tape = api.trades(day, stock)
        self.assertEqual(tape["times"], sorted(tape["times"]))
        self.assertEqual(len(tape["prices"]), len(tape["volumes"]))
        self.assertEqual(len(tape["sides"]), len(tape["times"]))
        for second, mode in [(34200, "gain"), (46920, "speed"), (36900, "loss")]:
            q = api.Query(day=day, second=second, mode=mode, rapid=True)
            data = api.snapshot(q)
            json.dumps(data, allow_nan=False)
            e = api.market(day)
            snapshot = e.get_snapshot_at_time(datetime.combine(day, datetime.min.time()) + api.timedelta(seconds=second))
            self.assertEqual(data["stats"], snapshot["stats"])
            expected = e.stock_leaders(snapshot, mode)
            self.assertEqual([row["stock_code"] for row in data["leaders"]], list(expected.stock_code))
            if data["sectors"]["industry"]:
                g = data["sectors"]["industry"][0]
                q.sector = g["sector"]
                self.assertEqual(len(api.snapshot(q)["members"]), g["stock_count"])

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
