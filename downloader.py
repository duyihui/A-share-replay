"""
A股历史分时数据下载器 - 优化版
作者: Antigravity
功能: 高效下载全市场股票历史分时成交数据
"""

import pandas as pd
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from replay_cache import PENDING
from pytdx.hq import TdxHq_API
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from time import monotonic
from threading import Condition
import numpy as np
from datetime import datetime
import logging

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('download.log'),
        logging.StreamHandler()
    ]
)

class Cancelled(Exception):
    pass


class DownloadControl:
    def __init__(self):
        self.condition = Condition()
        self.paused = self.cancelled = False
        self.started = monotonic()
        self.paused_at = None
        self.idle = 0.

    def change(self, action):
        with self.condition:
            if action == "cancel":
                self.cancelled = True
            elif action == "pause" and not self.paused:
                self.paused_at = monotonic()
                self.paused = True
            elif action == "resume" and self.paused:
                self.idle += monotonic() - self.paused_at
                self.paused_at = None
                self.paused = False
            self.condition.notify_all()

    def elapsed(self):
        with self.condition:
            return (self.paused_at or monotonic()) - self.started - self.idle

    def checkpoint(self):
        with self.condition:
            self.condition.wait_for(lambda: not self.paused or self.cancelled)
            if self.cancelled:
                raise Cancelled()


class StockDataDownloader:
    """股票历史分时数据下载器"""
    
    # 通达信服务器列表(支持主备切换)
    TDX_SERVERS = [
        ('121.37.207.165', 7709),
        ('202.108.253.131', 7709),
        ('218.108.47.69', 7709),
    ]
    
    def __init__(self, stock_csv_path='data/eastmoney_all_stocks.csv'):
        """初始化下载器"""
        self.stock_csv_path = stock_csv_path
        self.control = DownloadControl()
        self.notify = lambda **info: None
        self.replace_codes = set()
        self.refreshed = set()
        self.stocks_df = None
        self.load_stock_list()
        
    def load_stock_list(self):
        """加载股票列表"""
        try:
            self.stocks_df = pd.read_csv(self.stock_csv_path)
            logging.info(f"成功加载 {len(self.stocks_df)} 只股票信息")
            
            # 数据清洗：确保股票代码格式统一
            self.stocks_df['stock_code'] = self.stocks_df['stock_code'].astype(str).str.zfill(6)
            
            # 添加市场代码列(tdx格式: 上海=1, 深圳=0, 北交所=2)
            # 优先使用 market_type 列,如果不存在则使用 exchange 列
            if 'market_type' in self.stocks_df.columns:
                self.stocks_df['tdx_market'] = self.stocks_df['market_type']
            else:
                exchange_map = {'上海': 1, '深圳': 0, '北交所': 2}
                self.stocks_df['tdx_market'] = self.stocks_df['exchange'].map(exchange_map)
            
            # 统计各市场股票数量
            market_counts = self.stocks_df.groupby('exchange').size()
            for market, count in market_counts.items():
                logging.info(f"  {market}: {count} 只")
            
        except Exception as e:
            logging.error(f"加载股票列表失败: {e}")
            raise
    
    def test_connectivity(self):
        """测试服务器连通性"""
        logging.info("正在测试通达信服务器连通性...")
        probes = []
        
        for ip, port in self.TDX_SERVERS:
            self.control.checkpoint()
            api = TdxHq_API()
            started = monotonic()
            ms = None
            try:
                with api.connect(ip, port, time_out=2):
                    # 尝试获取一个简单数据来验证
                    if api.get_security_count(0):
                        logging.info(f"✅ 服务器 {ip}:{port} 连接正常")
                        ms = round((monotonic() - started) * 1000, 1)
                    else:
                        logging.warning(f"❌ 服务器 {ip}:{port} 连接成功但无响应")
            except Exception as e:
                logging.error(f"❌ 服务器 {ip}:{port} 连接失败: {e}")
            probes.append(dict(host=ip, port=port, ms=ms))
            probes.sort(key=lambda p: float("inf") if p["ms"] is None else p["ms"])
            self.notify(servers=probes.copy())
        available_servers = [(p["host"], p["port"]) for p in probes if p["ms"] is not None]
        
        if not available_servers:
            logging.error("⚠️ 警告: 所有配置的通达信服务器均无法连接！下载任务极可能全部失败。")
        else:
            logging.info(f"可用服务器数量: {len(available_servers)}")
            
        return available_servers

    def fetch_single_stock(self, stock_row, date_int, save_dir, retry_count=3):
        """
        下载单只股票的分时数据
        """
        stock_code = stock_row['stock_code']
        market = stock_row['tdx_market']
        stock_name = stock_row['stock_name']
        
        # 0. 快速检查：如果文件已存在，直接跳过
        file_path = os.path.join(save_dir, f"{stock_code}.parquet")
        self.control.checkpoint()
        if stock_code not in self.replace_codes and os.path.exists(file_path):
            return (stock_code, True, "文件已存在，跳过")
        
        last_error = None
        
        # 尝试多个服务器
        for server in self.TDX_SERVERS[:retry_count]:
            self.control.checkpoint()
            api = TdxHq_API()
            try:
                # 增加超时设置
                if not api.connect(server[0], server[1], time_out=5):
                    last_error = f"无法连接服务器 {server[0]}"
                    continue
                
                # 分批抓取数据
                all_data = []
                start = 0
                batch_size = 2000
                
                while True:
                    self.control.checkpoint()
                    data = api.get_history_transaction_data(
                        market, stock_code, start, batch_size, date_int
                    )
                    
                    if data is None:
                        # 可能是网络中断
                        last_error = "获取数据返回None(可能是网络中断)"
                        break
                        
                    if len(data) == 0:
                        break
                        
                    all_data.extend(data)
                    
                    # 如果返回数据不足一批,说明已经全部获取
                    if len(data) < batch_size:
                        break
                        
                    start += batch_size
                
                
                # 如果中途出错导致 data is None，则视作这次尝试失败
                if data is None:
                    continue

                # 保存数据
                if all_data:
                    df = pd.DataFrame(all_data)
                    
                    # 添加股票基本信息
                    df['stock_code'] = stock_code
                    df['stock_name'] = stock_name
                    df['exchange'] = stock_row['exchange']
                    df['date'] = date_int
                    
                    # 数据类型优化(减小文件大小)
                    if 'price' in df.columns:
                        df['price'] = df['price'].astype('float32')
                    if 'vol' in df.columns:
                        df['vol'] = df['vol'].astype('int32')
                    # 昨收价已通过补丁后的 pytdx 直接获取
                    if 'pre_close' in df.columns:
                        df['pre_close'] = df['pre_close'].astype('float32')
                    if stock_code in self.replace_codes:
                        values = df[["price", "pre_close"]].to_numpy()
                        if not np.isfinite(values).all() or (values <= 0).any() or df.pre_close.nunique() != 1:
                            raise ValueError("重抓数据的成交价或昨收异常")
                        ts = pd.to_datetime(str(date_int) + " " + df["time"].astype(str), errors="coerce")
                        if ts.isna().any() or not ts.dt.strftime("%Y%m%d").eq(str(date_int)).all():
                            raise ValueError("重抓时间异常")
                        df = df.iloc[ts.argsort(kind="stable")]
                    
                    # 保存为parquet格式(压缩+快速读取)
                    file_path = os.path.join(save_dir, f"{stock_code}.parquet")
                    self.control.checkpoint()
                    temp = file_path + ".tmp"
                    df.to_parquet(temp, compression='gzip', index=False)
                    os.replace(temp, file_path)
                    
                    return (stock_code, True, f"成功下载 {len(all_data)} 条数据(含昨收价)")
                else:
                    return (stock_code, False, f"当日无数据 (Exchange:{market})")
                    
            except Cancelled:
                raise
            except Exception as e:
                last_error = str(e)
            finally:
                try:
                    api.disconnect()
                except Exception:
                    pass
        
        return (stock_code, False, f"尝试均失败. 错误: {last_error}")
    
    def download_all_stocks(self, date_int, max_workers=10, output_dir=None, max_retry=3, progress_callback=None):
        """下载全市场股票数据，重试仅覆盖可恢复的失败。"""
        self.refreshed.clear()
        # 1. 先测试连通性，并只保留有效服务器
        self.notify(phase="服务器测速")
        valid_servers = self.test_connectivity()
        if valid_servers:
            logging.info(f"将仅使用 {len(valid_servers)} 个可用服务器进行下载")
            self.TDX_SERVERS = valid_servers
        else:
            raise ConnectionError("所有行情服务器均未响应，请稍后重试")
        
        # 创建保存目录 (新格式: data/日期/tick)
        if output_dir is None:
            output_dir = f"data/{date_int}/tick"
        os.makedirs(output_dir, exist_ok=True)
        # A failed/interrupted job stays unpublished until a retry completes.
        (Path(output_dir) / PENDING).touch()
        
        logging.info(f"开始下载 {date_int} 的数据,共 {len(self.stocks_df)} 只股票")
        logging.info(f"数据保存至: {output_dir}")
        
        # 第一次下载
        success_count, failed_list = self._download_batch(
            self.stocks_df, date_int, output_dir, max_workers, "初次下载", progress_callback
        )
        
        # === 诊断信息：打印前几个失败的原因 ===
        if failed_list:
            logging.info("-" * 30)
            logging.info("🛑 失败诊断 (前5个):")
            for code, reason in failed_list[:5]:
                logging.info(f"   {code}: {reason}")
            logging.info("-" * 30)
            
            # 如果原因是"无数据", 提示用户
            if "当日无数据" in failed_list[0][1]:
                logging.warning("⚠️ 提示: 看起来服务器没有这一天的数据。")
                logging.warning("   如果是下载【今天】的数据，通常需要等到晚上(18:00后)服务器归档后才能下载历史分时。")
        # ==================================
        
        unavailable = [(c, reason) for c, reason in failed_list if "当日无数据" in reason]
        failed_list = [(c, reason) for c, reason in failed_list if "当日无数据" not in reason]
        for retry_round in range(1, max_retry + 1):
            if not failed_list:
                break
            self.control.checkpoint()
            retry_df = self.stocks_df[self.stocks_df.stock_code.isin([c for c, _ in failed_list])]
            self.TDX_SERVERS = self.TDX_SERVERS[1:] + self.TDX_SERVERS[:1]
            retry_success, failed_list = self._download_batch(
                retry_df, date_int, output_dir, max_workers, f"第{retry_round}次重试", progress_callback)
            success_count += retry_success
        failed_list.extend(unavailable)
        self.control.checkpoint()
        self.notify(phase="合并行情", failures=failed_list[:50], failed=len(failed_list))
        merged = self._merge_to_single_file(date_int, output_dir) if success_count > 0 else None
        
        # 生成下载报告
        self._generate_report(date_int, output_dir, success_count, failed_list)
        return success_count, len(failed_list), merged
    
    def _download_batch(self, stocks_df, date_int, output_dir, max_workers, batch_name, progress_callback=None):
        """
        批量下载股票数据
        """
        success_count = 0
        failed_list = []
        
        total = len(stocks_df)
        started = self.control.elapsed()
        self.notify(phase=batch_name, done=0, size=total, progress=0, rate=0, eta=None, failed=0)
        rows = iter(stocks_df.iterrows())
        pending = set()
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            while True:
                self.control.checkpoint()
                while len(pending) < max_workers:
                    row = next(rows, None)
                    if row is None:
                        break
                    pending.add(executor.submit(self.fetch_single_stock, row[1], date_int, output_dir))
                if not pending:
                    break
                completed, pending = wait(pending, timeout=.25, return_when=FIRST_COMPLETED)
                if not completed:
                    continue
                for future in completed:
                    code, success, message = future.result()
                    if success:
                        success_count += 1
                        self.refreshed.add(code)
                    else:
                        failed_list.append((code, message))
                done = success_count + len(failed_list)
                elapsed = self.control.elapsed() - started
                rate = done / elapsed if elapsed > 0 else 0
                self.notify(done=done, failed=len(failed_list), rate=round(rate, 2),
                            eta=round((total-done)/rate) if rate and elapsed >= 1 else None)
                if progress_callback:
                    progress_callback(done, total)

        return success_count, failed_list
    
    def _merge_to_single_file(self, date_int, output_dir):
        """
        将下载的分散parquet文件合并为单个优化格式的文件
        
        Args:
            date_int: 日期
            output_dir: 输出目录
        """
        import time
        from pathlib import Path
        import shutil
        
        logging.info("="*50)
        logging.info("⚡ 开始合并数据文件...")
        start_time = time.time()
        
        # 查找所有parquet文件（排除已存在的tick_data.parquet）
        tick_dir = Path(output_dir)
        control = getattr(self, "control", None)
        parquet_files = [f for f in tick_dir.glob("*.parquet") if f.name != "tick_data.parquet"]
        
        if getattr(self, "repair_codes", None) and (tick_dir.parent / "tick_data.parquet").exists():
            parquet_files = [p for p in parquet_files if p.stem in self.repair_codes]
        if getattr(self, "replace_codes", None):
            parquet_files = [p for p in parquet_files if p.stem in self.refreshed]
        if not parquet_files:
            logging.warning("未找到需要合并的文件")
            return
        
        logging.info(f"   发现 {len(parquet_files)} 个数据文件")
        
        # 读取所有文件并合并
        all_dataframes = []
        for file_path in parquet_files:
            if control:
                control.checkpoint()
            try:
                df = pd.read_parquet(file_path)
                
                # 确保有stock_code列
                if 'stock_code' not in df.columns:
                    df['stock_code'] = file_path.stem
                
                all_dataframes.append(df)
            except Exception as e:
                logging.warning(f"   读取 {file_path.name} 失败: {e}")
        
        if not all_dataframes:
            logging.error("没有成功读取任何数据文件")
            return
        
        # 合并所有DataFrame
        logging.info("   正在合并数据...")
        combined_df = pd.concat(all_dataframes, ignore_index=True)
        
        # 确保datetime列存在
        if 'datetime' not in combined_df.columns:
            if 'time' in combined_df.columns and 'date' in combined_df.columns:
                combined_df['datetime'] = pd.to_datetime(
                    combined_df['date'].astype(str) + ' ' + combined_df['time'].astype(str)
                )
        
        # 数据类型优化
        if 'stock_code' in combined_df.columns:
            combined_df['stock_code'] = combined_df['stock_code'].astype('category')
        if 'stock_name' in combined_df.columns:
            combined_df['stock_name'] = combined_df['stock_name'].astype('category')
        
        # 排序（按股票代码和时间）
        if 'datetime' in combined_df.columns:
            logging.info("   正在排序...")
            combined_df = combined_df.sort_values(['stock_code', 'datetime']).reset_index(drop=True)
        
        # 保存为单个优化文件（保存到日期目录，文件名固定为 tick_data.parquet）
        merged_file = tick_dir.parent / "tick_data.parquet"
        logging.info(f"   正在保存到 {merged_file}...")
        
        if merged_file.exists():
            # Keep previously merged symbols even if their individual files were archived.
            old = pd.read_parquet(merged_file)
            if getattr(self, "repair_codes", None) and not getattr(self, "replace_codes", None):
                combined_df = combined_df[~combined_df.stock_code.isin(old.stock_code.unique())]
                keep = old
            else:
                keep = old[~old.stock_code.isin(combined_df.stock_code.unique())]
            if len(keep):
                combined_df = pd.concat([combined_df, keep], ignore_index=True)
                for col in ("stock_code", "stock_name"):
                    combined_df[col] = combined_df[col].astype("category")
                combined_df.sort_values(["stock_code","datetime"], inplace=True)
        with NamedTemporaryFile(dir=merged_file.parent, suffix=".parquet.tmp", delete=False) as out:
            temp = Path(out.name)
        try:
            combined_df.to_parquet(temp, engine='pyarrow', compression='snappy', index=False)
            if control:
                control.checkpoint()
            os.replace(temp, merged_file)
        finally:
            temp.unlink(missing_ok=True)
        (tick_dir / PENDING).unlink(missing_ok=True)
        file_size_mb = merged_file.stat().st_size / 1024 / 1024
        elapsed = time.time() - start_time
        
        logging.info(f"✅ 合并完成!")
        logging.info(f"   文件: {merged_file}")
        logging.info(f"   大小: {file_size_mb:.2f} MB")
        logging.info(f"   总行数: {len(combined_df):,}")
        logging.info(f"   股票数: {combined_df['stock_code'].nunique():,}")
        logging.info(f"   耗时: {elapsed:.2f} 秒")
        
        # 询问是否删除原始分散文件
        logging.info("-"*50)
        logging.info("💡 提示: 分散文件已合并为单文件，是否删除原始分散文件以节省空间？")
        logging.info(f"   分散文件目录: {tick_dir}")
        logging.info(f"   合并文件: {merged_file}")
        logging.info("   (您可以手动删除 tick_* 目录以节省空间)")
        logging.info("-"*50)
        
        return merged_file
        
    def _generate_report(self, date_int, output_dir, success_count, failed_list):
        """生成下载报告"""
        total = len(self.stocks_df)
        
        logging.info("="*50)
        logging.info(f"下载完成!")
        logging.info(f"日期: {date_int}")
        logging.info(f"总计: {total} 只股票")
        logging.info(f"成功: {success_count} ({success_count/total*100:.1f}%)")
        logging.info(f"失败: {len(failed_list)} ({len(failed_list)/total*100:.1f}%)")
        logging.info("="*50)
        
        # 保存失败列表
        if failed_list:
            failed_df = pd.DataFrame(failed_list, columns=['stock_code', 'reason'])
            failed_path = os.path.join(output_dir, 'failed_stocks.csv')
            failed_df.to_csv(failed_path, index=False)
            logging.info(f"失败列表已保存至: {failed_path}")
    
    def download_date_range(self, start_date, end_date, max_workers=10, max_retry=3):
        """
        批量下载日期范围内的数据
        
        Args:
            start_date: 开始日期字符串 '20251201'
            end_date: 结束日期字符串 '20251220'
            max_workers: 线程数
            max_retry: 每日失败重试次数
        """
        from datetime import datetime, timedelta
        
        start = datetime.strptime(start_date, '%Y%m%d')
        end = datetime.strptime(end_date, '%Y%m%d')
        
        current = start
        while current <= end:
            # 跳过周末
            if current.weekday() < 5:  # 0-4是周一到周五
                date_int = int(current.strftime('%Y%m%d'))
                logging.info(f"\n{'='*60}")
                logging.info(f"处理日期: {current.strftime('%Y-%m-%d')} ({current.strftime('%A')})")
                logging.info(f"{'='*60}")
                
                self.download_all_stocks(date_int, max_workers, max_retry=max_retry)
            
            current += timedelta(days=1)


def main():
    """主函数"""
    # 创建下载器实例
    downloader = StockDataDownloader()
    
    # 示例1: 下载单个交易日数据
    # downloader.download_all_stocks(20251216, max_workers=10)
    
    # 示例2: 批量下载多日数据
    downloader.download_date_range('20251210', '20251220', max_workers=15)


if __name__ == "__main__":
    main()


