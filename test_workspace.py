import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch, Mock

import industry_audit
from datetime import datetime
import pandas as pd
from replay_engine import ReplayEngine
import launch_web as launcher
from replay_cache import stamp


class WorkspaceTests(unittest.TestCase):
    def test_split_snapshot_and_close(self):
        with TemporaryDirectory() as temp:
            path=Path(temp)/"20251231"/"tick"
            path.mkdir(parents=True)
            df=pd.DataFrame(dict(time=["09:30:00","09:30:05"],price=[11.,10.5],vol=[2,3]))
            df.to_parquet(path/"000001.parquet")
            df.assign(pre_close=10.).to_parquet(path/"000002.parquet")
            engine=ReplayEngine(path)
            self.assertEqual(engine.load_all_stocks_parallel(),2)
            self.assertEqual(engine.close_sources,{"000001":"首笔估算","000002":"行情昨收"})
            self.assertEqual(engine.get_snapshot_at_time(datetime(2025,12,31,9,30,5))["stocks"]["000002"]["volume"],5)
            engine.pre_close_map["000002"]=9
            self.assertEqual(engine.reference("000002",[10.,11.],12),(9.,"独立昨收"))
            for i in range(30):
                engine.get_snapshot_at_time(datetime(2025,12,31,9,31,i))
            self.assertEqual(len(engine.snapshot_cache),8)

    def test_mapping_rows(self):
        with TemporaryDirectory() as temp:
            path=Path(temp)/"industry.csv"
            content="""stock_code,classification_name,industry
605179.SH,饰品,食品饮料-饮料制造-乳品
605179.SH,乳品,食品饮料-饮料制造-乳品
605179.SH,饮料制造,
000001.SZ,错误名,金融-银行
000002.SZ,原始类别,
000003.SZ,行业甲,行业甲-甲
000003.SZ,行业乙,行业乙-乙
"""
            path.write_text(content,encoding="utf8")
            mapping,report=industry_audit.audit(stamp(path))
            self.assertEqual(mapping,{"605179":["乳品","饮料制造"],"000001":["银行"]})
            self.assertEqual(len(report["conflicts"]),2)
            self.assertEqual(len(report["unknown"]),3)
            self.assertEqual(path.read_text(encoding="utf8"),content)

    def test_launcher_reuse(self):
        process=Mock(pid=55)
        process.cwd.return_value=str(launcher.ROOT)
        process.name.return_value="python.exe"
        process.cmdline.return_value=["python",*launcher.ARGS]
        with patch.object(launcher,"listener",return_value=process), patch.object(
                launcher,"state",return_value=dict(version=launcher.VERSION,pid=55)):
            self.assertEqual(launcher.ensure()["pid"],55)
            process.terminate.assert_not_called()

    def test_restart_guards(self):
        process=Mock()
        with patch.object(launcher,"owned",return_value=False):
            with self.assertRaises(SystemExit):
                launcher.stop_idle(process)
        with patch.object(launcher,"owned",return_value=True), patch.object(launcher,"get") as get:
            get.return_value={"busy":True}
            with self.assertRaises(SystemExit):
                launcher.stop_idle(process)
            get.return_value={"busy":False}
            process.net_connections.return_value=[Mock(status="ESTABLISHED",laddr=Mock(port=8511))]
            with self.assertRaises(SystemExit):
                launcher.stop_idle(process)
        process.terminate.assert_not_called()
