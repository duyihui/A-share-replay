import unittest
from types import SimpleNamespace

import numpy as np

from replay_api import Simulation
import simulation


class SimulationTests(unittest.TestCase):
    def replay(self, sessions, **options):
        days = [f"2026-01-{n+1:02d}" for n in range(len(sessions))]
        q = Simulation(day=days[-1], days=days[::-1], rules={"low":0},
                       **({"second":54000,"capital":1100,"slots":1,"rate":0,"slip":0}|options))

        def load(query):
            day = str(query.day)
            ticks = sessions[days.index(day)]
            data = {}
            if ticks:
                times = np.array([day+"T"+t for t,_ in ticks],dtype="datetime64[ns]")
                data["000001"] = times,np.array([p for _,p in ticks]),None,10.
            return SimpleNamespace(fast_data_cache=data,get_stock_name=lambda code:"样本"),{}
        return simulation.run(q, load)

    def test_execution_and_costs(self):
        result = self.replay([[("09:30",10),("09:31",10.1)], [("09:30",10.5)]],rate=10,slip=1)
        self.assertEqual([x["price"] for x in result["fills"]],[1011,1049])
        self.assertEqual(result["fees"],206)
        self.assertEqual(result["slippage"],200)
        self.assertEqual(result["realized"],3594)
        self.assertEqual(result["curve"][-1]["equity"],113594)
        self.assertEqual(result["closed"],1)
        self.assertIsNone(result["ratio"])

    def test_no_forward_fill_or_overdraft(self):
        tape = [[("09:30",10),("09:31",10)]]
        self.assertFalse(self.replay(tape,second=34200)["fills"])
        self.assertFalse(self.replay(tape,capital=1000,rate=3)["fills"])
        self.assertFalse(self.replay([[("09:30",10),("09:31",11)]])["fills"])

    def test_locked_exit_and_stale_mark(self):
        result = self.replay([[("09:30",10),("09:31",10)],[("09:30",9)],[]])
        self.assertEqual(result["closed"],0)
        self.assertEqual(result["curve"][-1]["stale"],1)
        self.assertEqual(result["positions"][0]["mark"],900)
        self.assertAlmostEqual(result["drawdown"],100/11)

    def test_payoff_ratio_and_peak(self):
        result = self.replay([[("09:30",10),("09:31",10)],
                              [("09:30",10.6),("09:31",10)],[("09:30",9.7)]])
        self.assertEqual(result["ratio"],2)
        self.assertEqual(result["wins"],1)
        self.assertAlmostEqual(result["drawdown"],3000*100/116000)


    def test_first_price_trigger_next_trade_and_t_plus_one(self):
        buy = [("09:30",10),("09:31",10),("10:00",10.8)]
        for ticks, reason, price in [
            ([("09:30",10.5),("09:31",10.4),("09:32",9.5)],"止盈",1040),
            ([("09:30",9.5),("09:31",9.4),("09:32",10.5)],"止损",940),
            ([("09:30",10.4),("09:31",10.1),("09:31",10)],"移动止盈",1000),
        ]:
            with self.subTest(reason=reason):
                result = self.replay([buy,ticks],take=5,loss=5,trail=2,exit_at=36000)
                sell = result["fills"][1]
                self.assertEqual(sell["day"],"2026-01-02")
                self.assertEqual(sell["price"],price)
                self.assertEqual(sell["reason"],reason)

    def test_timed_sale_and_cutoff(self):
        sessions = [[("09:30",10),("09:31",10)],[("09:30",10.3),("10:00",10.5),("10:01",10.4)]]
        self.assertEqual(self.replay(sessions,second=35999,exit_at=36000)["closed"],0)
        self.assertEqual(self.replay(sessions,second=36000,exit_at=37000,take=5)["closed"],0)
        fill = self.replay(sessions,exit_at=36000,take=5)["fills"][1]
        self.assertEqual((fill["price"],fill["reason"]),(1050,"定时卖出"))

    def test_allocation(self):
        sessions = [[("09:30",10),("09:31",10)],[("09:30",11),("09:31",10)]]
        fixed = self.replay(sessions,capital=10000,allocation="fixed",fixed=2500)
        self.assertEqual(fixed["fills"][0]["qty"],200)
        cash = self.replay(sessions,capital=10000,allocation="cash")
        self.assertEqual(cash["fills"][-1]["qty"],1100)
        self.assertEqual(self.replay(sessions,capital=10000)["fills"][-1]["qty"],1000)
