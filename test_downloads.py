from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from unittest import TestCase
from unittest.mock import patch, MagicMock

import pandas as pd
import downloader
import replay_api as api


class DownloadTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.day = date(2025, 12, 31)
        self.folder = self.root / "20251231"
        self.tick = self.folder / "tick"
        self.tick.mkdir(parents=True)
        csv = self.root / "eastmoney_all_stocks.csv"
        pd.DataFrame(dict(stock_code=["000001", "000002"], stock_name=["A","B"],
                          exchange=["深圳","深圳"])).to_csv(csv, index=False)
        self.loader = downloader.StockDataDownloader(csv)
        for attr, value in dict(root=self.root, control=self.loader.control,
                                job=dict(busy=True, current="", results=[])).items():
            context = patch.object(api, attr, value)
            context.start()
            self.addCleanup(context.stop)

    def test_daily_evidence(self):
        import sqlite3
        from contextlib import closing
        self.assertIsNone(api.quality(self.day)["daily_count"])
        db = self.root / "daily" / "bars.sqlite"
        db.parent.mkdir()
        with closing(sqlite3.connect(db)) as conn:
            conn.execute("CREATE TABLE bars(code TEXT,day TEXT,vol REAL)")
            conn.executemany("INSERT INTO bars VALUES(?,?,?)", [
                ("000001",str(self.day),10), ("000002",str(self.day),0),
                ("000002","2025-12-30",10), ("000003",str(self.day),15)])
            conn.commit()
        result = api.quality(self.day)
        self.assertEqual(result["confirmed"], ["000001"])
        self.assertEqual(result["unverified"], ["000002"])
        self.assertEqual(result["outside"], ["000003"])
        (self.tick/"000001.parquet").touch()
        self.assertEqual(api.quality(self.day)["confirmed"], [])

    def test_pause_resume_cancel(self):
        api.manage("pause")
        finished = Event()
        def work():
            api.control.checkpoint()
            finished.set()
        thread = Thread(target=work, daemon=True)
        thread.start()
        self.assertFalse(finished.wait(.05))
        api.manage("resume")
        self.assertTrue(finished.wait(2))
        api.manage("pause")
        api.manage("cancel")
        api.download([self.day], 2)
        self.assertEqual(api.progress()["results"][0][1], "已取消")
        self.assertFalse(api.progress()["busy"])

    def test_single_writer(self):
        with api.writer_lock():
            with self.assertRaises(RuntimeError), api.writer_lock():
                self.fail("second writer admitted")
        with api.writer_lock():
            pass

    def test_probe_and_fallback(self):
        servers = [("one", 1), ("two", 2)]
        self.loader.TDX_SERVERS = servers
        with patch.object(downloader,"TdxHq_API"), patch.object(
                downloader,"monotonic",side_effect=[0, .2, 1, 1.1]):
            self.assertEqual(self.loader.test_connectivity(), servers[::-1])
        slow, fast = MagicMock(), MagicMock()
        slow.connect.return_value = False
        fast.get_history_transaction_data.return_value = [
            dict(price=10.,vol=5,pre_close=9.,time="09:30",buyorsell=0)]
        with patch.object(downloader,"TdxHq_API",side_effect=[slow,fast]):
            result = self.loader.fetch_single_stock(self.loader.stocks_df.iloc[0],20251231,self.tick)
        self.assertTrue(result[1])
        self.assertTrue((self.tick/"000001.parquet").is_file())

    def test_retry_only_transient(self):
        self.loader.test_connectivity = lambda: [("one",1),("two",2)]
        self.loader.fetch_single_stock = MagicMock(side_effect=[
            ("000001",False,"超时"),("000002",False,"当日无数据"),("000001",True,"ok")])
        with patch.object(self.loader, "_merge_to_single_file",return_value=True):
            result = self.loader.download_all_stocks(20251231,1,self.tick)
        self.assertEqual(result, (1,1,True))
        self.assertEqual(self.loader.fetch_single_stock.call_count,3)
        self.assertEqual(self.loader.fetch_single_stock.call_args.args[0].stock_code,"000001")

    def test_repair_storage_and_cache(self):
        merged = self.folder / "tick_data.parquet"
        old = pd.DataFrame(dict(stock_code=["000001","000002"], price=[0.,11.],
            pre_close=[10.,10.], datetime=[pd.Timestamp("2025-12-31 09:30")]*2))
        old.to_parquet(merged)
        self.assertEqual(api.quality(self.day)["abnormal"], ["000001"])
        self.assertEqual(api.storage()["days"][str(self.day)]["report"]["abnormal"],1)
        self.loader.replace_codes = self.loader.repair_codes = {"000001"}
        old.iloc[:1].to_parquet(self.tick/"000001.parquet")
        client = MagicMock()
        row = dict(price=0.,vol=5,pre_close=10.,time="09:30",buyorsell=0)
        client.get_history_transaction_data.return_value = [row]
        self.loader.test_connectivity = lambda:[("one",1)]
        self.loader.stocks_df = self.loader.stocks_df.iloc[:1]
        with patch.object(downloader, "TdxHq_API",return_value=client):
            before = merged.read_bytes()
            self.loader.download_all_stocks(20251231,1,self.tick,max_retry=0)
            self.assertEqual(merged.read_bytes(),before)
            row["price"] = 10.
            self.loader.download_all_stocks(20251231,1,self.tick)
        self.assertEqual(pd.read_parquet(merged).price.tolist(),[10.,11.])
        self.assertEqual(api.quality(self.day)["abnormal"],[])
        cache = self.folder/".cache"
        generated = cache/"replay-v1-12-100.arrow"
        generated.touch()
        other = cache/"other.arrow"
        other.touch()
        api.job["busy"]=False
        api.clear_cache(self.day)
        self.assertFalse(generated.exists())
        self.assertTrue(merged.exists() and other.exists())
