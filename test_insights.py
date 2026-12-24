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

    def test_threshold_reentry(self):
        self.q.limits = False
        self.q.rise = 5
        self.assertEqual(len(insights.interval(self.e,self.q)[1]),3)
        self.q.amount = 10000
        self.assertFalse(insights.interval(self.e,self.q)[1])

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
