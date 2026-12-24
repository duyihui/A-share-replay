from pathlib import Path
from replay_engine import ReplayEngine
from datetime import datetime
from time import perf_counter
import hashlib, gc

def check(day, legacy=False):
    engine = ReplayEngine('data/' + day)
    start = perf_counter()
    if legacy:
        engine._load_from_single_file(engine.data_dir / 'tick_data.parquet')
    else:
        engine.load_all_stocks_parallel()
    engine.load_stock_names()
    engine.detect_data_time_range()
    print(day, getattr(engine, 'cache_mode', 'legacy'), round(perf_counter()-start, 3))
    h = hashlib.sha256()
    for code, (times, prices, volumes, close) in engine.fast_data_cache.items():
        h.update(code.encode())
        for values in (times, prices, volumes):
            h.update(values.tobytes())
        h.update(str(close).encode())
    for tm in ('092500','100000','131520','150000'):
        snapshot = engine.get_snapshot_at_time(datetime.strptime(day+tm,'%Y%m%d%H%M%S'))
        for rank in (engine.calculate_stock_rankings, engine.calculate_sector_rankings):
            h.update(rank(snapshot).to_csv(index=False).encode())
    for code in list(engine.all_data)[::500]:
        h.update(engine.all_data[code].to_csv(index=False).encode())
    return h.hexdigest()

if __name__ == '__main__':
    import sys
    for date in sys.argv[1:] or ['20240924','20251231']:
        expected = check(date, True)
        gc.collect()
        assert check(date) == expected, date
        assert check(date) == expected, date
        print(date, 'OK', expected)
