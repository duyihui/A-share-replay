from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import cross_day as cd


class CrossTests(TestCase):
    def setUp(self):
        self.day = date(2026,12,23)
        self.days = cd.weekdays(self.day)
        self.engine = SimpleNamespace(fast_data_cache=dict.fromkeys("abcd",(None,None,None,10)),
                                      get_stock_name=lambda c:c)
        self.mapping = {c:["甲","甲"] for c in "abcd"}

    def test_history_and_future(self):
        with TemporaryDirectory() as folder, patch.object(cd.daily,"root",Path(folder)):
            with cd.daily.db() as db:
                db.executemany("insert into bars(day,code,c,ref) values (?,?,?,?)",
                    [(d,c,11 if c=="a" else 10,10) for d in self.days+[str(self.day),"2026-12-24"]
                     for c in "abcd"])
            trends = cd.trends(self.engine,self.day)
            self.assertEqual(len(trends),20)
            self.assertEqual(trends[-1]["day"],"2026-12-22")
            self.assertTrue(all(x["groups"]["连板"]["mean"]==10 for x in trends))
            self.assertTrue(all(x["groups"]["首板"]["mean"] is None for x in trends))
            with cd.daily.db() as db:
                db.execute("delete from bars where day=? and code<>'a'",(self.days[-2],))
            self.assertFalse(cd.trends(self.engine,self.day)[-1]["valid"])

    def test_gap(self):
        old = {c:(10,c=="a") for c in "abcd"}
        days = [(d,4,old) for d in self.days]
        days[-2]=(days[-2][0],1,None)
        self.engine.close_sources = dict.fromkeys("abcd","行情昨收")
        q = SimpleNamespace(day=self.day,kind="industry",source="checked",second=35100)
        stocks = {c:dict(price=11 if c=="a" else 10,pct_change=0) for c in "abcd"}
        with patch.object(cd,"history",return_value=days):
            row = cd.cross(self.engine,q,self.mapping,stocks)["rows"][0]
            self.assertEqual(row["values"][-3:],[None,1,1])
            self.assertEqual(row["run"],2)
            stocks["a"]["price"]=10
            self.assertEqual(cd.cross(self.engine,q,self.mapping,stocks)["rows"][0]["stage"],"退潮")

    def test_stage(self):
        for values,label in [([1,0,1],"回流"),([0,0,1],"启动"),([0,2,1],"分歧"),
                             ([0,1,2],"加速"),([0,None,2],"待确认"),([1,1,None],"样本少")]:
            self.assertEqual(cd.stage(values),label)

    def test_roles(self):
        stocks = {c:dict(volume=i,price=10) for i,c in enumerate("abcd")}
        roles = cd.roles({"a":(10,True),"b":(0,False)},"abcd",stocks,
                         {"a":1,"b":2,"c":3},{"a","b"},["a"])
        self.assertEqual([r["labels"] for r in roles],
                         [["首封","连板核心"],["补涨候选"],["已开板"],["容量核心"]])
