from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import numpy as np
import pandas as pd
import pyarrow as pa

import lead_analysis as lead


class LeadTests(TestCase):
    def test_clock(self):
        self.assertEqual(lead.endpoint(33900, 1), 34260)
        self.assertEqual(lead.endpoint(41340, 1), 41400)
        self.assertEqual(lead.endpoint(41340, 3), 46920)
        self.assertGreater(lead.endpoint(53900, 5), 54000)

    def test_sequence(self):
        seq = [(i, c, hit) for i,(c,hit) in enumerate(zip("abccbb", [1,1,1,0,0,1]))]
        self.assertEqual([p["label"] for p in lead.phases(seq)],
                         ["启动","发酵","高潮","分歧","退潮","修复"])

    def test_sample_and_rewind(self):
        day = "2026-12-23"
        ticks = np.datetime64(day,"ns") + np.array([34200,34260,34261],dtype="timedelta64[s]")
        engine = SimpleNamespace(fast_data_cache={c:(ticks,[10,10.1,1],None,10) for c in "abcd"})
        q = SimpleNamespace(day=day,second=34260)
        rows = [dict(name="x",start=34200,pioneers=["a"])]
        mapping = {}
        def read():
            lead.enrich(engine,q,mapping,{"x":"abcd"},{"x":[]},rows)
            return rows[0]["windows"][0]
        self.assertEqual(read()["n"],3)
        self.assertEqual(read()["score"],100)
        self.assertEqual(read()["mean"],1)
        q.second -= 1
        self.assertNotIn("score",read())
        self.assertIsNone(lead.response(engine,day,"bc",34200,34260)["score"])

    def test_categorical_reseal(self):
        frame = pd.DataFrame(dict(stock_code=pd.Categorical(["a"]*3,categories=["a","b"]),
                                  stock_name=["A"]*3,price=[11,10,11],pre_close=[10]*3,
                                  datetime=[1,2,3]))
        with patch.object(lead.pq,"read_table",return_value=pa.Table.from_pandas(frame)):
            self.assertEqual(lead.reseals(("fake",1,1),("a",)),{"a"})

    def test_groups(self):
        engine = SimpleNamespace(close_sources={"a":"行情昨收","b":"独立昨收"})
        q = SimpleNamespace(day="2026-12-23",second=34200)
        stocks = {c:dict(pct_change=v) for c,v in zip("abc",[3,-1,10])}
        prior = ([("2000-01-03",dict.fromkeys("abc",True))],
                 {"a":(1,False),"b":(2,True),"c":(1,True)})
        with patch.object(lead,"previous_boards",return_value=prior):
            groups = lead.effects(engine,q,stocks)["rows"]
        self.assertEqual(groups[0]["win"],50)
        self.assertEqual(groups[0]["median"],1)
        self.assertEqual(groups[2]["mean"],-1)
        self.assertIsNone(groups[3]["mean"])

