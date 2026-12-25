from datetime import date
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import numpy as np
import leadership as lead
import mainline


class LeadershipTests(TestCase):
    def test_switch_and_tie(self):
        events = [(1,"a",True),(1,"b",True),(2,"c",True),(3,"a",False),
                  (4,"b",False),(4,"b",True),(5,"c",False),(5,"b",False),(7,"a",True)]
        leaders, changes = lead.transitions(events)
        self.assertEqual(leaders,["a"])
        self.assertEqual(changes[0]["after"],["a","b"])
        self.assertEqual([x["label"] for x in changes],
                         ["首次领封","并列变化","领封切换","全部开板","重新领封"])
        self.assertEqual(changes[2]["after"],["c"])

    def test_close_only(self):
        prior = {"a":(10,True)}
        stock = dict(open_pct_change=-2)
        self.assertEqual(lead.identity("a",stock,set(),prior,None,53999),["晋级待定"])
        self.assertEqual(lead.identity("a",stock,set(),prior,None,54000),["断板"])
        self.assertEqual(lead.identity("a",stock,{"a"},{"a":(-2,False)},prior,35000),
                         ["隔日反包","弱转强"])
        self.assertEqual(lead.identity("a",stock,{"a"},None,prior,35000),["弱转强"])

    def test_rewind_and_event_breadth(self):
        day = date(2026,12,23)
        q = SimpleNamespace(day=day,second=34500,kind="industry",source="checked",
                            count=5,lead_name="X")
        times = np.datetime64(day,"ns")+np.array([34200,34500],dtype="timedelta64[s]")
        engine = SimpleNamespace(
            get_stock_name=str,close_sources=dict.fromkeys("abcd","行情昨收"),
            fast_data_cache={c:(times,np.array([11.,9.]),None,10.) for c in "abcd"},
            _board_stream=[(34200,"a","封涨停"),(34300,"b","封涨停"),(34400,"a","炸涨停")])
        engine.close_sources["d"]="首笔"
        stocks = {c:dict(pct_change=1) for c in "abcd"}
        mapping = {c:["X"] for c in stocks}
        history = [("",0,None)]*2
        series = [[100,80,20,0,0]]*5+[[100,10,90,0,0]]
        with patch.object(mainline.cross_day,"history",return_value=history),patch.object(
                lead.market_cycle,"_series",return_value=[series,[]]):
            def replay():
                return mainline.report(engine,q,mapping,stocks)["linked"]["events"]
            events = replay()
            self.assertEqual(events[0]["label"],"冰点")
            self.assertEqual(events[0]["sector"],0)
            self.assertEqual(events[0]["size"],3)
            q.second=34200
            early = replay()
            self.assertTrue(all(x["at"]<=34200 for x in early))
            self.assertEqual(early[-1]["sector"],100)
            q.second=33900
            self.assertEqual(replay(),[])
