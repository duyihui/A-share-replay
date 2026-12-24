# 复盘啦 · Vue 版

双击上级工作区的“启动复盘-新版.cmd”，或在项目根目录运行 `.venv312\Scripts\python.exe -X utf8 launch_web.py`。服务绑定 127.0.0.1:8510。原 Streamlit 版继续使用 8501。两者共用 data，请避免同时下载同一交易日。

## 开发

- Python 3.12 虚拟环境中安装根目录 requirements.txt。沿用原项目的 pytdx、Parquet 和映射文件。
- 在 web 目录使用 Node 22 和 npm，运行 `npm ci`、`npm run build`。FastAPI 提供 web/dist。修改源文件后重新构建。已构建的页面运行时不需要 Node。
- 项目根目录运行 `python -m unittest test_replay_api`。浏览器测试需要 Playwright 和 Chrome，服务启动后执行 `node web/smoke.cjs`，使用 2026-12-23 行情，不会提交下载任务。
- 主时钟由 Pinia 管理。股票全日记录按需载入内存，图表、统计和 CSV 只使用当前进度的前缀，勾选“查看全天”时除外。此设计适用于本机历史复盘，不能作为防作弊数据隔离。
- 播放中市场快照请求间隔约 650 毫秒，单个连接只保留一个在途请求。拖动、切换日期和设置变化时丢弃旧响应。个股分时使用独立的本地时钟更新。高倍速时异动仍按快照采样，可能跳过短暂事件。
- WebSocket 和 HTTP 共用一个可变行情引擎并使用锁串行访问。面向单机使用。多个浏览器反复切换不同日期会触发重新加载。
- 回放时间按原引擎的分钟内插值规则计算。未分类买卖方向不猜测。
