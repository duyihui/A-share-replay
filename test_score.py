from datetime import date
from unittest import TestCase

from fastapi import HTTPException
import numpy as np

import market_cycle
import replay_api


class ScoreTests(TestCase):
    def test_curve_equivalence(self):
        day=date(2026,12,23)
        rng=np.random.default_rng(73)
        streams={}
        for j in range(265):
            times=np.datetime64(day,"ns")+np.sort(rng.integers(33900,54000,size=31)).astype("timedelta64[s]")
            prices=rng.choice([9.49,9.5,10.,10.5,10.51],size=31).astype("float32")
            streams[j]=(times,prices,None,10.)
        grid=np.datetime64(day,"ns")+np.asarray(market_cycle.MINUTES,dtype="timedelta64[s]")
        expected=np.zeros((2,len(grid),5),dtype=int)
        for times,prices,_,close in streams.values():
            ids=times.searchsorted(grid,side="right")-1
            latest=np.rint(prices[ids].astype(float)*100)
            valid=ids>=0
            for k,reference in enumerate([close,prices[0]]):
                base=round(float(reference)*100)
                diff=latest-base
                expected[k]+=np.column_stack([valid,valid&(diff>0),valid&(diff<0),
                                              valid&(diff*20>=base),valid&(diff*20<=-base)])
        self.assertEqual(market_cycle._series(streams,day),expected.tolist())
        filtered=market_cycle._series(streams,day,{})
        self.assertEqual(filtered[1],expected[1].tolist())
        self.assertFalse(any(sum(row) for row in filtered[0]))

    def test_historical_only(self):
        for d in (23,24):
            with self.assertRaises(HTTPException) as error:
                replay_api.comparison_day(date(2026,12,d),date(2026,12,23))
            self.assertEqual(error.exception.status_code,400)
