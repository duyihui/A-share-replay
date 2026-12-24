"""Per-day Arrow cache. Only immutable market data is shared across sessions."""
from collections import OrderedDict
from collections.abc import Mapping
import json
import logging
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock

import numpy as np
import pandas as pd
import psutil
import pyarrow as pa
import pyarrow.parquet as pq

_days = OrderedDict()
_lock = RLock()
PENDING = ".pending-merge"


def stamp(path):
    path = Path(path).resolve()
    try:
        s = path.stat()
        return str(path), s.st_size, s.st_mtime_ns
    except FileNotFoundError:
        return str(path), None, None


class StockFrames(Mapping):
    """Materialize only requested detail views, local to one replay."""
    def __init__(self, table, spans):
        self.table = table
        self.spans = spans
        self._frames = OrderedDict()

    def _read(self, code):
        start, end = self.spans[code]
        part = self.table.slice(start, end-start)
        for name in json.loads(part.schema.metadata[b'encoded']):
            part = part.set_column(part.column_names.index(name), name,
                                   part[name].chunk(0).dictionary_decode())
        return part.to_pandas()

    def __getitem__(self, code):
        if code not in self._frames:
            self._frames[code] = self._read(code)
            if len(self._frames) > 8:
                self._frames.popitem(last=False)
        self._frames.move_to_end(code)
        return self._frames[code]

    def __iter__(self):
        return iter(self.spans)

    def __len__(self):
        return len(self.spans)


def build(path):
    table = pq.read_table(path).combine_chunks()
    required = {'stock_code','stock_name','datetime','price','vol','pre_close'}
    if not required.issubset(table.column_names) or not len(table):
        return None
    if any(table[k].null_count for k in required):
        return None
    codes = table['stock_code'].chunk(0)
    # Recent Pandas exports use microseconds. Normalize before integer comparisons.
    if table['datetime'].type == pa.timestamp('us'):
        table = table.set_column(table.column_names.index('datetime'), 'datetime',
                                 table['datetime'].cast(pa.timestamp('ns')))
    if (not pa.types.is_dictionary(codes.type)
            or table['datetime'].type != pa.timestamp('ns')
            or table['vol'].type != pa.int32()
            or table['pre_close'].type != pa.float32()):
        return None
    ids = codes.indices.to_numpy()
    times = table['datetime'].chunk(0).to_numpy()
    change = ids[1:] != ids[:-1]
    starts = np.r_[0, np.flatnonzero(change)+1]
    groups = ids[starts]
    if len(np.unique(groups)) != len(starts) or np.any((times[1:] < times[:-1]) & ~change):
        return None  # legacy loader sorts interleaved or unordered inputs
    order = np.argsort(groups)
    names = table['stock_name'].take(pa.array(starts)).to_pylist()
    labels = codes.dictionary.to_pylist()
    ends = np.r_[starts[1:], len(table)]
    index = [(labels[groups[i]], int(starts[i]), int(ends[i]), names[i]) for i in order]

    # Match the original smoothing rule and keep trades in their original order.
    if pd.Timestamp(times[starts[order[0]]]).second == 0:
        bounds = np.r_[0, np.flatnonzero(change | (times[1:] != times[:-1]))+1, len(times)]
        sizes = np.diff(bounds)
        offsets = np.arange(len(times), dtype=np.int32)
        offsets -= np.repeat(bounds[:-1].astype(np.int32), sizes)
        offsets *= 60
        offsets //= np.repeat(sizes.astype(np.int32), sizes)
        smooth = times + offsets.astype('timedelta64[s]')
        table = table.set_column(table.column_names.index('datetime'), 'datetime', pa.array(smooth))
        del offsets, smooth
    vol = table['vol'].chunk(0).to_numpy()
    cumulative = np.empty(len(vol), dtype=np.int64)
    for a, b in zip(starts, ends):
        np.cumsum(vol[a:b], dtype=np.int64, out=cumulative[a:b])
    if cumulative.max() <= np.iinfo(np.int32).max and cumulative.min() >= 0:
        cumulative = cumulative.astype(np.int32)
    table = table.append_column('cum_volume', pa.array(cumulative))
    # Dictionary encode repeated detail fields without changing their public types.
    encoded = []
    for name in ('time', 'exchange', 'date', 'buyorsell'):
        if name in table.column_names and not pa.types.is_dictionary(table[name].type):
            arr = table[name].chunk(0).dictionary_encode()
            if len(arr.dictionary) < 32768:
                indices = arr.indices.cast(pa.int8() if len(arr.dictionary) < 128 else pa.int16())
                table = table.set_column(table.column_names.index(name), name,
                                         pa.DictionaryArray.from_arrays(indices, arr.dictionary))
                encoded.append(name)
    return table.replace_schema_metadata({b'spans': json.dumps(index).encode(),
                                          b'encoded': json.dumps(encoded).encode()})


def unpack(table):
    spans, names, fast = {}, {}, {}
    times, prices, volumes, closes = [
        table[k].to_numpy(zero_copy_only=False) if table[k].num_chunks != 1
        else table[k].chunk(0).to_numpy() for k in ('datetime','price','cum_volume','pre_close')
    ]
    for code, a, b, name in json.loads(table.schema.metadata[b'spans']):
        if not 0 <= a < b <= len(table):
            raise ValueError('invalid stock range')
        spans[code] = (a,b)
        names[code] = name
        fast[code] = (times[a:b], prices[a:b], volumes[a:b], float(closes[a]))
    return table, spans, names, fast


def save(file, table):
    file.parent.mkdir(exist_ok=True)
    with NamedTemporaryFile(dir=file.parent, delete=False) as tmp:
        path = Path(tmp.name)
    try:
        options = pa.ipc.IpcWriteOptions(compression='zstd')
        with path.open('wb') as stream, pa.ipc.new_file(stream, table.schema, options=options) as writer:
            writer.write_table(table)
        path.replace(file)
    finally:
        path.unlink(missing_ok=True)


def load_day(path, *, retain=True):
    with _lock:
        key = stamp(path)
        if key in _days:
            _days.move_to_end(key)
            return (_days[key] if retain else _days.pop(key)), 'memory'
        file = path.parent / '.cache' / f'replay-v1-{key[1]}-{key[2]}.arrow'
        mode = 'disk'
        try:
            with pa.memory_map(str(file), 'r') as src:
                result = unpack(pa.ipc.open_file(src).read_all())
        except (OSError, ValueError, KeyError, TypeError, pa.ArrowException):
            mode = 'build'
            table = build(path)
            if table is None:
                return None, 'legacy'
            result = unpack(table)
            if stamp(path) != key:
                raise RuntimeError('行情文件在加载时发生变化，请重新加载')
            try:
                save(file, table)
                for old in file.parent.glob('replay-v1-*.arrow'):
                    if old != file and old.stat().st_mtime_ns < file.stat().st_mtime_ns:
                        old.unlink()
            except OSError as exc:
                logging.warning('复盘缓存无法写入或清理: %s', exc)
        if not retain:  # The Web service already retains the engine owning this table.
            return result, mode
        _days[key] = result
        budget = min(psutil.virtual_memory().available // 3, 2 * 1024**3)
        while len(_days) > 3 or sum(v[0].nbytes for v in _days.values()) > budget:
            _days.popitem(last=False)
        return result, mode
