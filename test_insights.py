import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd

import insights
import replay_api as api


class InsightsTests(unittest.TestCase):
    def test_board_events(self):
        prices = np.array([10, 11, 11, 10.99, 11, 10, 11], dtype=np.float32)
        self.assertEqual(insights.board_events("000001", "A", 10, prices),
                         [[1, "涨停"], [3, "炸板"], [4, "回封"], [5, "炸板"], [6, "回封"]])
        self.assertEqual(insights.board_events("300001", "A", 10, prices), [])
        self.assertEqual(insights.board_events("000001", "ST A", 10, [10.5]), [[0, "涨停"]])
        self.assertEqual(insights.board_events("000001", "A", 0, prices), [])

    def setUp(self):
        t = np.datetime64("2026-12-23T09:30:00","ns") + np.array([0,1,2,3,4,4,6])*10**9
        tape = t, np.array([10,11,10,11,10,11,10]), np.arange(1,8), 10
        self.e = SimpleNamespace(get_stock_name=str,fast_data_cache={"000001":tape})
        self.q = api.Query(day=date(2026,12,23),after=34200,second=34590,rise=None,fall=None)

    def test_crossings_same_second_and_resume(self):
        _, rows = insights.interval(self.e,self.q)
        self.assertEqual([r[2] for r in rows],["封涨停","炸涨停"]*3)
        self.q.pause = "炸涨停"
        stop, first = insights.interval(self.e,self.q)
        self.assertEqual(stop,34202)
        self.q.after = stop
        self.q.pause = ""
        self.assertEqual(first+insights.interval(self.e,self.q)[1],rows)
        self.q.second = 34204
        self.assertEqual(insights.mood(self.e,self.q)["sealed"],1)
        self.q.second = 34200
        self.assertEqual(insights.mood(self.e,self.q)["hit"],0)

    def test_board_pools_ladder_and_rewind(self):
        history = {
            "2026-12-22": {"000001": True, "000002": True},
            "2026-12-21": {"000001": True, "000002": False},
            "2026-12-18": {"000001": False},
        }
        self.e.stock_name_map = {}
        snap = {"stocks": {"000001": {"pct_change": 10.}}}
        def at(second):
            self.q.second = second
            return insights.mood(self.e, self.q, snap, {"000001": ["A", "A", "B"]})
        with patch.object(insights, "prior_limits", return_value=history):
            opened = at(34206)
            self.assertEqual(opened["broken"], ["000001"])
            self.assertEqual(opened["pool"][0]["breaks"], 3)
            self.assertEqual(opened["groups"], [])
            sealed = at(34204)
            self.assertEqual(sealed["curve"][-1], [34204, 1, 0, 0])
            self.assertEqual(sealed["ladder"], [("000001", 3)])
            self.assertEqual(sealed["pool"][0], dict(code="000001", first=34201,
                last=34204, breaks=2, level=3, sealed=True, partial=False, pct=10.))
            self.assertEqual([g["count"] for g in sealed["groups"]], [1, 1])
            self.assertTrue(sealed["previous"][0]["promoted"])
            self.assertIsNone(sealed["previous"][1]["pct"])
            earlier = at(34200)
            self.assertEqual(earlier["pool"], [])
            self.assertEqual(earlier["curve"][-1], [34200, 0, 0, 0])

    def test_above_upper_is_not_a_seal(self):
        self.e.fast_data_cache["000001"][1][:] = 15
        self.assertEqual(insights.mood(self.e, self.q)["hit"], 0)

    def test_threshold_reentry(self):
        self.q.limits = False
        self.q.rise = 5
        self.assertEqual(len(insights.interval(self.e,self.q)[1]),3)
        self.q.amount = 10000
        self.assertFalse(insights.interval(self.e,self.q)[1])

    def test_inconsistent_close(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "tick_data.parquet"
            pd.DataFrame(dict(stock_code=["000001", "000002", "000001"],
                              price=[10., 11., 12.], pre_close=[10., 11., 12.],
                              datetime=[pd.Timestamp("2026-12-23 10:00")] * 3)).to_parquet(path)
            _, issues = insights.audit(path, self.q.day)
            self.assertEqual(issues["昨收不一致"], ["000001"])

    def test_repair(self):
        with TemporaryDirectory() as tmp, patch.object(api,"root",Path(tmp)):
            folder = Path(tmp)/"20261223"
            tick = folder/"tick"
            tick.mkdir(parents=True)
            pd.DataFrame({"stock_code":["000001","000002"]}).to_csv(Path(tmp)/"eastmoney_all_stocks.csv",index=False)
            def write(path,c,p):
                pd.DataFrame(dict(stock_code=[c],stock_name=["A"],price=[p],pre_close=[10.],
                                  datetime=[pd.Timestamp("2026-12-23 15:00")])).to_parquet(path)
            merged = folder/"tick_data.parquet"
            write(merged,"000001",11)
            write(tick/"000001.parquet","000001",9)
            write(tick/"000002.parquet","000002",12)
            self.assertEqual(api.quality(self.q.day)["missing"],["000002"])
            loader = object.__new__(api.StockDataDownloader)
            loader.repair_codes = {"000002"}
            loader._merge_to_single_file(20261223,str(tick))
            self.assertEqual(api.quality(self.q.day)["missing"],[])
            self.assertEqual(pd.read_parquet(merged).price.tolist(),[11,12])

    def test_combined_pause_and_rewind(self):
        self.q.pause="封跌停"
        self.q.extra_pause=["炸涨停"]
        self.assertEqual(insights.interval(self.e,self.q)[0],34202)
        self.q.second=self.q.after=34201
        self.assertEqual(insights.interval(self.e,self.q),(None,[]))

    def test_lunch_consistency(self):
        d=self.q.day
        if d not in api.dates()["days"]:
            self.skipTest("Requires local 20261223 data")
        q=api.Query(day=d,second=46920,rapid=True,momentum=True,monitor=False,speed_percent=True,mode="speed")
        result=api.snapshot(q)
        self.assertEqual(result["second"],46920)
        self.assertEqual(insights.cutoff(46920,5),41220)
        counts={g["name"]:g["rising"] for g in result["momentum"]}
        for name,codes in result["rapid"]["industry"]:
            self.assertEqual(counts[name],len(codes))
        self.assertNotIn("600622",[c for _,codes in result["rapid"]["industry"] for c in codes])
        engine=api.market(d)
        moves=dict(insights.changes(engine,q,engine.get_snapshot_at_time(api.datetime(2026,12,23,13,2))))
        for row in result["leaders"]:
            self.assertAlmostEqual(row["speed"],moves[row["stock_code"]],places=6)
