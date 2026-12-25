import unittest
from types import SimpleNamespace
from mainline import report


class MainlineTests(unittest.TestCase):
    def setUp(self):
        self.engine = SimpleNamespace(
            fast_data_cache={}, close_sources=dict(a="行情昨收", b="独立昨收", c="独立昨收", d="首笔"),
            _board_stream=[(1,"d","封涨停"), (2,"b","封涨停"), (2,"a","封涨停"),
                           (3,"a","炸涨停"), (4,"a","封涨停"), (5,"c","封涨停")])
        self.stocks = {c:dict(pct_change=10) for c in "abcd"}
        self.mapping = {c:["甲","甲"] for c in "abcd"}

    def read(self, at):
        q = SimpleNamespace(day="2026-12-23",second=at, kind="concept", source="checked", count=5)
        return report(self.engine, q, self.mapping, self.stocks)

    def test_rewind(self):
        self.assertEqual(self.read(5)["rows"][0]["next_at"], 5)
        row = self.read(3)["rows"][0]
        self.assertEqual(row["pioneers"], ["a","b"])
        self.assertEqual((row["sealed"], row["touched"]), (1,2))
        self.assertIsNone(row["next_at"])
        self.assertEqual(self.read(4)["rows"][0]["followers"], 0)

    def test_exclusion(self):
        self.assertEqual(self.read(1)["rows"], [])
        self.assertEqual(self.read(2)["excluded"], 1)
        self.engine.close_sources.clear()
        self.assertEqual(self.read(5)["rows"], [])
