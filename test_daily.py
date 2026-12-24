import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
from datetime import date
from fastapi import HTTPException
import daily
import insights
from types import SimpleNamespace


class DailyTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        p = patch.object(daily,"root",Path(temp.name))
        p.start()
        self.addCleanup(p.stop)
        daily.save([("600519",f"2026-12-{day}",price,price,price,price,10,None,None,"腾讯")
                    for day,price in [(18,10),(21,11),(22,12.1),(23,15)]])

    def test_strict_cutoff(self):
        d = date(2026,12,23)
        result=daily.history(d,"600519")
        self.assertEqual(result["calendar"][-1],"2026-12-22")
        self.assertEqual(result["rows"]["600519"][-1][4],12.1)
        self.assertEqual(daily.history(date(2026,12,18),"600519")["calendar"],[])

    def test_ladder(self):
        result=insights.prior_limits(SimpleNamespace(get_stock_name=str),date(2026,12,23))
        self.assertTrue(result["2026-12-22"]["600519"])
        self.assertTrue(result["2026-12-21"]["600519"])

    def test_increment(self):
        p=daily.Plan(start="2026-12-01",end="2026-12-24",codes=["600519"])
        with patch.object(daily,"fetch",return_value=[]) as fetch:
            daily.run(p)
            fetch.assert_called_once_with("600519",date(2026,12,24),date(2026,12,24))
        with self.assertRaises(HTTPException):
            daily.sync(daily.Plan(start="2024-01-01",end="2024-02-01"))

    def test_merge(self):
        daily.save([("600519","2026-12-22",1,1,1,1,2,300,11,"分时")])
        with daily.db() as conn:
            self.assertEqual(conn.execute("select c,ref,source from bars where day='2026-12-22'").fetchone(),(12.1,11,"腾讯"))

    def test_source_fallback_and_metrics(self):
        from urllib.error import HTTPError
        from io import BytesIO
        raw=b'[{"status":0,"hq":[["2026-12-23","18.28","19.41","0.09","0.47%","18.01","20.31","4115604","787612.44","25.87%"]]}]'
        with patch.object(daily,"urlopen",return_value=BytesIO(raw)):
            rows=daily.fetch("000158",date(2026,12,1),date(2026,12,24))
        daily.save(rows)
        bar=daily.history(date(2026,12,24),"000158")["rows"]["000158"][0]
        self.assertEqual(bar[6:],(7876124400.0,"搜狐",19.32,25.87,0.09,0.47))
        with patch.object(daily,"sohu",side_effect=HTTPError("test",501,"Not Implemented",None,None)),patch.object(daily,"eastmoney",return_value=rows):
            self.assertEqual(daily.fetch("000158",date(2026,12,1),date(2026,12,24)),rows)
