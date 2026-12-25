import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd

import insights
import timeline
import market_cycle
import sector_focus
import activity
import replay_api as api


class InsightsTests(unittest.TestCase):
    def test_strength(self):
        groups = insights.momentum({c:["A"] for c in "abc"}, {"a":3,"b":6,"c":0}, 3)
        self.assertEqual(groups[0]["strength"], 76.7)
        self.assertEqual(groups[0]["breadth"], 2/3)
        self.assertEqual(insights.momentum({"a":["B"]},{"a":-9},3)[0]["strength"],0)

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

    def test_timeline_prefix_navigation(self):
        mapping={"000001":["A"]}
        self.q.event_filter="停板"
        self.q.second=34204
        page=timeline.page(self.e,self.q,mapping)
        self.assertEqual(page["total"],5)
        self.assertEqual(page["previous"],34203)
        self.assertEqual(timeline.next_time(self.e,self.q,mapping),34206)
        self.assertEqual([v[2] for v in page["rows"][:2]],["炸涨停","回封"])
        self.q.second=34200
        self.assertEqual(timeline.page(self.e,self.q,mapping)["rows"],[])
        self.q.limits=False
        self.assertIsNone(timeline.next_time(self.e,self.q,mapping))

    def test_timeline_sector_crossing(self):
        times=np.datetime64("2026-12-23T09:30","ns")+np.array([0,60,120,180,240],dtype="timedelta64[s]")
        self.e.fast_data_cache={c:(times,np.array([10.,11.,11.,10.,11.]),None,10) for c in "abc"}
        mapping={c:["A","A"] for c in "abc"}
        crosses=list(timeline.sector_crossings(self.e,self.q,mapping))
        # At 09:38 the five-minute reference rolls to the lower 09:33 print.
        self.assertEqual([v[0] for v in crosses],[34260,34440,34680])
        self.assertIn("3 只",crosses[0][-1])

    def test_market_share_rewind(self):
        mapping={"000001":["A","A","B"]}
        self.q.second=46920
        late=activity.activity(self.e,self.q,mapping)
        self.assertEqual(late["base"],41220)
        self.assertEqual(late["market"],7300)
        self.assertEqual([g["share"] for g in late["rows"]],[100,100])
        self.q.second=34204
        early=activity.activity(self.e,self.q,mapping)
        self.assertEqual(early["market"],1000)
        self.assertEqual(early["points"][-1],34200)
        self.assertEqual(early["rows"][0]["trend"],[None,100])
        self.q.second=47100
        self.assertEqual(activity.activity(self.e,self.q,mapping)["base"],46800)

    def test_cohort_filter(self):
        snap={"stocks":{"000001":dict(open_pct_change=1,pct_change=10,price=11)}}
        prior=[("2026-12-22",{"000001":True,"000002":True,"000003":False})]
        with patch.object(activity,"previous_boards",return_value=(prior,{})):
            data=activity.prior_hot(self.e,self.q,{c:["A"] for c in prior[0][1]},snap)
        self.assertEqual(data["rows"][0]["total"],2)
        self.assertEqual(len(data["rows"][0]["sample"]),1)
        self.assertTrue(data["rows"][0]["sample"][0]["hit"])

    def test_resonance(self):
        result=activity.resonance({c:["A","A"] for c in "abcd"},dict(a=5,b=4,c=3,d=2),3,"c")
        self.assertEqual(result,[dict(name="A",count=3,total=4,linked=True,leaders=[["a",5],["b",4],["c",3]])])

    def test_cycle_rewind(self):
        with patch.object(market_cycle,"previous_boards",return_value=([],{})):
            self.q.second=54000
            late=market_cycle.snapshot(self.e,self.q,{"stocks":{}})
            self.assertEqual(len(late["times"]),242)
            self.assertFalse(any(41400<t<46800 for t in late["times"]))
            self.q.second=34204
            early=market_cycle.snapshot(self.e,self.q,{"stocks":{}})
            self.assertEqual(early["times"],(34200,))
            self.assertEqual(early["lines"][0],[[1,0,0,0,0]])
            self.assertIsNone(early["feedback"])
            self.q.second=34199
            self.assertEqual(market_cycle.snapshot(self.e,self.q,{"stocks":{}})["times"],())

    def test_cycle_thresholds(self):
        values=[[100,10]]*5+[[100,30]]*5+[[100,85]]*5+[[100,60]]*5
        self.assertEqual([x["label"] for x in market_cycle.signals(values)],
                         ["冰点","修复","高潮","分歧"])
        self.assertFalse(market_cycle.signals([[100,40]]*121+[[100,60]]))
        self.assertFalse(market_cycle.signals([[99,99]]))
        self.assertEqual(len(market_cycle.signals([[100,15]]*122)),1)

    def test_prior_levels_and_rates(self):
        history=[("2026-12-22",{"000001":True,"000002":True}),
                 ("2026-12-21",{"000001":True,"000002":False,"000003":True})]
        with patch.object(market_cycle,"previous_boards",return_value=(history,{})):
            value=market_cycle.feedback(self.e,self.q.day,{"000001":dict(price=11,open_pct_change=1,pct_change=10)})
        self.assertEqual(value["rates"][0]["total"],1)
        self.assertTrue(value["sample"][0]["partial"])
        self.assertTrue(value["sample"][0]["promoted"])
        self.assertFalse(value["sample"][1]["partial"])
        self.assertIsNone(value["sample"][1]["pct"])

    def test_sector_phases(self):
        levels = [(0,30),(.6,55),(.7,70),(.5,54),(1.1,68)]
        curve = [[34200+300*i,m,b,10] for i,(m,b) in enumerate(levels)]
        self.assertEqual([p["label"] for p in sector_focus.phases(curve)],
                         ["启动","扩散","分歧","回流"])
        self.assertFalse(sector_focus.phases([[41400,0,20,10],[46800,2,90,10]]))
        self.assertFalse(sector_focus.phases([[34200,0,25,2],[34500,2,75,2]]))

    def test_focus_point_in_time(self):
        def sample(second,price):
            self.q.sector="A"
            self.q.second=second
            member=dict(stock_code="000001",pct_change=price)
            out=sector_focus.focus(self.e,self.q,{"000001":["A","A"]},[member])
            self.assertEqual(out["curve"][-1][0],second)
            self.assertTrue(all(p[0]<=second for p in out["curve"]))
            return out,member
        late,row=sample(34500,0)
        self.assertIsNone(late["pioneer"])
        self.assertEqual(row["breaks"],3)
        early,row=sample(34204,10)
        self.assertEqual(early["pioneer"],"000001")
        self.assertEqual(row["breaks"],2)
        self.assertEqual(row["amount"],6300)
        opening,row=sample(34200,0)
        self.assertEqual(opening["curve"],[[34200,0,0,1]])
        self.assertNotIn("first",row)
        self.assertEqual(row["amount"],1000)

    def test_duration_after_reseal(self):
        self.e._board_stream = [(34200,"000001","封涨停"), (40000,"000001","炸涨停"),
                                (41340,"000001","封涨停")]
        self.q.sector="A"
        self.q.second=46860
        row=dict(stock_code="000001",pct_change=10)
        sector_focus.focus(self.e,self.q,{"000001":["A"]},[row])
        self.assertTrue(row["earliest"])
        self.assertEqual(row["lastBreak"],40000)
        self.assertEqual(row["duration"],120)
        self.assertEqual(row["breaks"],1)

    def test_rotation_rewind_and_lunch(self):
        self.e._board_stream = [(34200,"a","封涨停"), (35101,"b","封涨停"),
                                (41400,"a","炸涨停"), (46801,"b","炸涨停")]
        mapping = {"a":["A","A"],"b":["A","B"]}
        self.q.second = 46801
        full = insights.rotation(self.e,self.q,mapping)
        self.assertEqual(full["points"][-3:], [41400,46800,46801])
        self.assertEqual(full["rows"][0]["values"][-3:], [1,1,0])
        self.q.second = 35100
        early = insights.rotation(self.e,self.q,mapping)
        self.assertEqual(early["rows"], [{"name":"A","values":[1,1]}])
        self.assertEqual(early["points"], [34200,35100])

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
