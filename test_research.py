import sqlite3
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import numpy as np
import pandas as pd

import research


class ResearchTests(unittest.TestCase):
    def test_combined_filters(self):
        engine = SimpleNamespace(get_stock_name=lambda c: "ST样本" if c=="2" else "样本")
        stocks = {c:dict(pct_change=3, volume=50) for c in "1234"}
        mapping = {c:["银行"] for c in "123"}
        rules = research.Rules(low=3, high=3, speed=1, volume=50, keyword="银行")
        self.assertEqual(research.screen(engine, stocks, dict.fromkeys("124",1), mapping, rules)["codes"], ["1"])

    def test_prior_only_and_same_second(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            path = root/"20260101"
            path.mkdir()
            pd.DataFrame(dict(stock_code=["000001"]*4, stock_name="样本", price=[11,10,11,10],
                              pre_close=10, datetime=pd.to_datetime(["2026-01-01 10:30:00"]*3+
                                                                    ["2026-01-01 15:01:00"]))).to_parquet(path/"tick_data.parquet")
            days = [date(2026,1,i) for i in (1,2,3)]
            rows = research.history(root,days,days[1],"000001")
            self.assertEqual(len(rows),1)
            self.assertTrue(rows[0]["sealed"])
            self.assertEqual(rows[0]["breaks"],1)

    def test_only_broad_prior_sessions(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root/"daily").mkdir()
            db = sqlite3.connect(root/"daily/bars.sqlite")
            db.execute("CREATE TABLE bars(day TEXT,code TEXT,c REAL,ref REAL)")
            for day,count in [("2026-01-01",1000),("2026-01-02",10),("2026-01-03",1000)]:
                db.executemany("INSERT INTO bars VALUES(?,?,11,10)",[(day,str(i)) for i in range(count)])
            db.commit()
            db.close()
            q = SimpleNamespace(day="2026-01-03",source="checked",kind="industry",threshold=3)
            rows = research.compare(root, SimpleNamespace(), q, {}, {str(i):["银行"] for i in range(3)})
            self.assertEqual([r["day"] for r in rows],["2026-01-03","2026-01-01"])
            self.assertEqual(rows[1]["scores"]["银行"],100)


class BacktestTests(unittest.TestCase):
    def scan(self, ticks, second, horizon=15, **rules):
        times = np.array(["2026-01-01T"+t for t,_ in ticks], dtype="datetime64[ns]")
        prices = np.array([v for _,v in ticks], dtype=float)
        engine = SimpleNamespace(get_stock_name=lambda c:"样本",
            fast_data_cache={"000001":(times,prices,np.arange(1,len(times)+1),10.)})
        q = SimpleNamespace(day=date(2026,1,1), second=second, window=5,
                            horizon=horizon, rules=research.Rules(**rules))
        return research.backtest(engine,q,{})

    def test_cutoff_and_first_signal(self):
        ticks = [("09:30",10),("09:35",11),("09:40",11.2),("09:50",12.1),("09:51",8)]
        self.assertFalse(self.scan(ticks,34499,low=5)["rows"])
        pending = self.scan(ticks,35399,low=5)
        self.assertEqual(pending["pending"],1)
        self.assertIsNone(pending["mean"])
        result = self.scan(ticks,35400,low=5,volume=2,speed=5)
        self.assertEqual(len(result["rows"]),1)
        self.assertEqual(result["rows"][0]["at"],34500)
        self.assertEqual(result["wins"],1)
        self.assertAlmostEqual(result["mean"],10)

    def test_lunch_and_same_second(self):
        ticks = [("11:25",10),("11:25",11),("13:10",9.9)]
        self.assertEqual(self.scan(ticks,47399,low=5)["pending"],1)
        result = self.scan(ticks,47400,low=5)
        self.assertAlmostEqual(result["mean"],-10)
        self.assertEqual(result["wins"],0)

    def test_no_trades_and_close_excluded(self):
        for ticks, status in [([("14:55",10)],"跨收盘"),([("09:30",10)],"无新成交")]:
            result = self.scan(ticks,54000)
            self.assertEqual(result["rows"][0]["status"],status)
            self.assertEqual(result["missing"],1)
            self.assertEqual(result["completed"],0)
            self.assertIsNone(result["mean"])
