"""Regression checks for replay accounting, dates and safe restart."""
from datetime import date, datetime
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np
import insights
import launch_web
import market_cycle
import replay_api as api
import research
import sector_focus
import trading_days


class ReplayAudit(TestCase):
    def fixture(self, prices, close, source="行情昨收"):
        engine = api.ReplayEngine("data/20251231")
        times = np.array(["2025-12-31T09:30","2025-12-31T09:31"],dtype="datetime64[ns]")
        engine.fast_data_cache={"600000":(times,np.array(prices,dtype="float32"),
                                         np.array([1,2]),float(np.float32(close)))}
        engine.close_sources={"600000":source}
        return engine

    def test_one_cent_high_price(self):
        engine=self.fixture([1415.81,1415.79],1415.80)
        first=engine.get_snapshot_at_time(datetime(2025,12,31,9,30))
        last=engine.get_snapshot_at_time(datetime(2025,12,31,9,31))
        self.assertEqual(first["stats"]["up_count"],1)
        self.assertEqual(last["stats"]["down_count"],1)
        curve=sector_focus._prepare(engine.fast_data_cache,date(2025,12,31),["600000"])[1]
        self.assertEqual([p[2] for p in curve[:2]],[100,0])

    def test_filter_boundary_in_cents(self):
        engine=self.fixture([10.3,10.4],10)
        frame=engine.get_snapshot_at_time(datetime(2025,12,31,9,30))
        self.assertEqual(frame["stocks"]["600000"]["pct_change"],3)
        q=api.Backtest(day="2025-12-31",second=34200,rules={"low":3,"high":3})
        self.assertEqual(research.backtest(engine,q,{})["rows"][0]["at"],34200)

    def test_fallback_reference(self):
        engine=self.fixture([10,11],10,"首笔估算")
        frame=engine.get_snapshot_at_time(datetime(2025,12,31,9,31))
        q=api.Backtest(day="2025-12-31",second=34260,rules={"low":0})
        self.assertEqual(frame["stats"]["limit_up_count"],0)
        self.assertEqual(insights.board_stream(engine,q),[])
        self.assertEqual(research.backtest(engine,q,{})["rows"],[])
        self.assertEqual(research.screen(engine,frame["stocks"],{}, {},q.rules)["codes"],[])
        self.assertEqual(market_cycle.breadth(engine,q)[0][1][0],0)

    def test_no_download_on_closure(self):
        self.assertIn("2025-10-08",trading_days.holidays())
        with patch.object(api,"Thread") as worker, self.assertRaises(api.HTTPException) as exc:
            api.submit(api.Plan(days=["2025-10-08"],skip=False))
        self.assertEqual(exc.exception.status_code,400)
        worker.assert_not_called()

    def test_no_restart_during_daily_sync(self):
        process=Mock()
        with patch.object(launch_web,"owned",return_value=True), patch.object(
                launch_web,"get",side_effect=[{"busy":False},{"busy":True}]):
            with self.assertRaisesRegex(SystemExit,"日线"):
                launch_web.stop_idle(process)
        process.terminate.assert_not_called()
