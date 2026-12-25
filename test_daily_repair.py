from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import daily
import trading_days as calendar


class RepairTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = patch.object(daily, "root", Path(folder.name))
        root.start()
        self.addCleanup(root.stop)
        daily.cancel.clear()

    def test_breaks(self):
        for after, before in [("2026-02-24","2026-02-13"),("2025-10-09","2025-09-30"),
                              ("2024-02-19","2024-02-08"),("2026-01-05","2025-12-31")]:
            self.assertEqual(str(calendar.previous(date.fromisoformat(after))),before)

    def bar(self,day,price=10,ref=9):
        return ("600519",day,price,price,price,price,100,None,ref,"分时")

    def test_protect(self):
        daily.save([self.bar("2026-12-21",10,None), self.bar("2026-12-22",11)])
        self.assertEqual(daily.fill_gaps([self.bar("2026-12-21",12),self.bar("2026-12-22")]),0)
        rows=[self.bar("2026-12-21"),self.bar("2026-12-23")]
        self.assertEqual(daily.fill_gaps(rows),2)
        self.assertEqual(daily.fill_gaps(rows),0)

    def test_middle_gap(self):
        daily.save([self.bar("2026-12-21"),self.bar("2026-12-23")])
        with patch.object(daily,"fetch",return_value=[self.bar("2026-12-22")]) as fetch:
            for n in (1,0):
                self.assertEqual(daily.repair_code("600519",date(2026,12,21),date(2026,12,23)),n)
            fetch.assert_called_once_with("600519",date(2026,12,22),date(2026,12,22))

    def test_coverage_and_streak(self):
        daily.save([self.bar("2026-02-13")])
        with patch.object(daily,"universe",return_value={"600519":"A"}):
            result=daily.coverage(date(2026,2,13),date(2026,2,24))
        self.assertEqual([x["status"] for x in result["rows"]],["无记录","达标"])
        self.assertEqual(daily.ladder_days(date(2026,2,24))[0][0],"2026-02-13")
        self.assertEqual(daily.ladder_days(date(2026,2,25)),[])
