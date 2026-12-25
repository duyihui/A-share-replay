"""Warm snapshot latency for 100 ms playback intervals."""
from datetime import date
from time import perf_counter
from statistics import median
import replay_api as api


def run(active_only):
    for speed in (300, 600):
        step = speed // 10
        query = api.Query(day=date(2024, 9, 24), second=36000, after=35999, active_only=active_only)
        api.snapshot(query)
        samples = []
        for i in range(40):
            start = 36000 + step*i
            t = perf_counter()
            api.snapshot(query.model_copy(update=dict(second=start+step, after=start)))
            samples.append((perf_counter()-t)*1000)
        print("active" if active_only else "all", speed, "median/p95 ms", round(median(samples),1), round(sorted(samples)[37],1))


if __name__ == "__main__":
    run(False)
    run(True)
