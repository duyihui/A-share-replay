from datetime import date
from types import SimpleNamespace
import unittest

import numpy as np
import pandas as pd

from sector_flow import report


class FlowTests(unittest.TestCase):
    def setUp(self):
        times = np.array(["2026-01-01T"+t for t in
                          ("09:25:00","09:30:03","09:30:03","09:30:59","09:31:00","13:00:00")],
                         dtype="datetime64[ns]")
        self.e = SimpleNamespace(fast_data_cache={
            "a":(times,np.full(6,10.),np.cumsum([5,2,1,3,4,1]),10.),
            "b":(times,np.full(6,20.),np.cumsum([1,2,3,4,5,6]),20.)},
            all_data={"a":pd.DataFrame({"buyorsell":[2,0,1,0,1,1]}),
                      "b":pd.DataFrame({"buyorsell":[1,1,0,1,0,0]})})
        self.q = SimpleNamespace(day=date(2026,1,1),second=34203,flow_name="A",
                                 flow_kind="industry",flow_page=0,flow_sort="net",flow_search="")
        self.mapping = {"a":["A","A","AB"],"b":["B","AB"]}

    def test_cutoff_rewind_and_neutral(self):
        for t,buy,sell in [(34203,2000,1000),(34259,5000,1000),(34260,5000,5000),
                           (46800,5000,6000),(34202,0,0)]:
            self.q.second=t
            result=report(self.e,self.q,self.mapping)
            self.assertEqual(result["points"][-1],[t,buy,sell])
            self.assertTrue(all(p[0]<=t for p in result["points"]))
            self.assertEqual(result["selected"]["count"],1)

    def test_mapping_sort_and_missing(self):
        self.q.flow_sort="in"
        result=report(self.e,self.q,self.mapping)
        self.assertEqual(result["rows"][0]["name"],"AB")
        self.assertEqual(result["rows"][0]["buy"],8000)
        self.assertEqual(result["rows"][0]["sell"],7000)
        self.assertEqual(report(self.e,self.q,{"b":["B"]})["selected"]["name"],"B")
        self.assertIn("message",report(self.e,self.q,{}))
        e=SimpleNamespace(fast_data_cache=self.e.fast_data_cache,all_data={"a":pd.DataFrame()})
        self.assertIn("message",report(e,self.q,self.mapping))

    def test_overview_ignores_search_and_rewinds(self):
        self.q.flow_limit=1
        self.q.flow_search="not-a-sector"
        self.q.second=34259
        d=report(self.e,self.q,self.mapping)["overview"]
        self.assertEqual(d["times"][-1],34259)
        self.assertEqual([(l["name"],l["values"][-1]) for l in d["lines"]],[("A",4000),("B",-8000)])
        self.q.second=34202
        d=report(self.e,self.q,self.mapping)["overview"]
        self.assertEqual((d["positive"],d["negative"]),(0,2))
        self.assertEqual(d["lines"][0]["values"][-1],-2000)
        self.assertTrue(all(t<=34202 for t in d["times"]))
