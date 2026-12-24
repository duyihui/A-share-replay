"""
A股历史复盘系统 - Web可视化界面
基于Streamlit构建
"""

import streamlit as st
import pandas as pd
from datetime import datetime, time, timedelta
import time as time_module
from pathlib import Path
import sys

# 添加项目根目录到路径
sys.path.append(str(Path(__file__).parent))

from replay_engine import ReplayEngine
from replay_cache import stamp
from intraday_chart import render_intraday, trade_sides
from sector_analysis import render_sector_analysis, render_sector_heatmap, render_rapid_rise_sectors, render_sector_detail_view
from downloader import StockDataDownloader
# from download_pre_close import download_pre_close_parallel, get_stock_pre_close_single
from config import SECTOR_MAPPING_CONFIG

# 页面配置
st.set_page_config(
    page_title="A股历史复盘系统",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded"
)

st.markdown(Path(__file__).with_name("dashboard.css").read_text(encoding="utf8"), unsafe_allow_html=True)


stock_search = st.components.v2.component(
    "stock_search_inline",
    js=Path(__file__).with_name("stock_search.js").read_text(encoding="utf8"),
)


def market_summary(stats):
    fields = [('成交个股','total_stocks',''), ('上涨','up_count','up'), ('涨停','limit_up_count','up'),
              ('平盘','flat_count',''), ('下跌','down_count','down'), ('跌停','limit_down_count','down')]
    cells = ''.join(f'<div><small>{label}</small><strong class="{tone}">{stats[key]:,}</strong></div>'
                    for label, key, tone in fields)
    bar = ''.join(f'<i class="{tone}" style="flex:{stats[key]}" title="{label} {stats[key]}"></i>'
                  for label, key, tone in (fields[1], fields[3], fields[4]) if stats[key])
    st.markdown(f'<div class="market">{cells}</div><div class="bar" aria-label="上涨、平盘、下跌占比">{bar}</div>',
                unsafe_allow_html=True)


def format_pct_change(value):
    """格式化涨跌幅"""
    if value > 0:
        return f'<span class="gain">+{value:.2f}%</span>'
    elif value < 0:
        return f'<span class="loss">{value:.2f}%</span>'
    else:
        return f'{value:.2f}%'


REFRESH_SECONDS = 3


def set_playback(playing):
    st.session_state.auto_refresh = playing
    st.session_state.play_clock = time_module.monotonic()


def seek_replay():
    restart_replay(st.session_state.replay_slider)


def restart_replay(at, play=False):
    st.session_state.replay_time = at
    if play:
        st.session_state.stock_full_day = False
        st.session_state.detail_tabs = "分时图"
    set_playback(play)


@st.fragment(run_every=REFRESH_SECONDS)
def auto_refresh_display(engine, current_date, start_time, end_time, 
                         replay_speed_multiplier, top_n_sectors,
                         rapid_rise_window, rapid_rise_threshold):
    """
    自动刷新的数据展示区域（使用 fragment 实现局部刷新）
    """
    # 如果引擎正在加载或未就绪，跳过执行，避免 Fragment ID 冲突
    if 'engine' not in st.session_state or st.session_state.get('current_dir') is None:
        return
        
    # 初始化或获取回放时间
    if 'replay_time' not in st.session_state:
        if hasattr(engine, 'data_start_time') and engine.data_start_time:
            st.session_state.replay_time = engine.data_start_time
        else:
            st.session_state.replay_time = datetime.combine(current_date, start_time)
    
    end_datetime = datetime.combine(current_date, end_time)
    
    # 只有在自动刷新开启时才推进时间
    if st.session_state.get('auto_refresh', False):
        if st.session_state.replay_time < end_datetime:
            # Use elapsed time so sorting and other widget reruns do not add a full tick.
            clock = time_module.monotonic()
            elapsed = clock - st.session_state.get('play_clock', clock)
            seconds = int(elapsed * replay_speed_multiplier)
            st.session_state.play_clock = clock - (elapsed - seconds / replay_speed_multiplier)
            new_time = st.session_state.replay_time + pd.Timedelta(seconds=seconds)
            lunch = datetime.combine(current_date, time(11, 30))
            resume = datetime.combine(current_date, time(13))
            if st.session_state.replay_time < resume and new_time >= lunch:
                new_time += resume - max(lunch, st.session_state.replay_time)

            # 修正：确保不超过结束时间 (15:00)，如果到达结束时间则停止自动刷新
            if new_time >= end_datetime:
                new_time = end_datetime
                st.session_state.auto_refresh = False
            
            st.session_state.replay_time = new_time
        else:
            st.session_state.auto_refresh = False
    
    current_time = st.session_state.replay_time
    
    playing = st.session_state.get("auto_refresh", False)
    state = "回放中" if playing else "已暂停"
    weekday = "一二三四五六日"[current_date.weekday()]
    st.markdown(
        f'<div class="headline"><div><strong>行情复盘</strong><span>{current_date:%Y-%m-%d}　周{weekday}</span></div>'
        f'<div><em class="{"live" if playing else ""}">{state} · {replay_speed_multiplier}×</em>'
        f'<time>{current_time:%H:%M:%S}</time></div></div>', unsafe_allow_html=True)

    # 时间轴滑块（手动定位）
    start_datetime = datetime.combine(current_date, start_time)
    if hasattr(engine, 'data_start_time') and engine.data_start_time:
        start_datetime = engine.data_start_time
    
    # 确保当前时间在范围内 (鲁棒性检查)
    slider_value = current_time
    if slider_value < start_datetime: slider_value = start_datetime
    if slider_value > end_datetime: slider_value = end_datetime

    # 创建滑块和控制按钮
    with st.container(key="transport"):
        col_slider, col_btn_play, col_btn_reset = st.columns([8, 1, 1], vertical_alignment="center")

    # 确保时间类型统一为 python datetime (避免 pandas Timestamp 导致的 streamlit 错误)
    def to_pydatetime(dt):
        if hasattr(dt, 'to_pydatetime'):
            return dt.to_pydatetime()
        return dt

    start_datetime = to_pydatetime(start_datetime)
    end_datetime = to_pydatetime(end_datetime)
    slider_value = to_pydatetime(slider_value)

    with col_slider:
        # 使用 datetime 对象作为滑块，支持 format 显示时间预览
        st.session_state.replay_slider = slider_value
        st.slider(
            "🕐 时间轴",
            min_value=start_datetime,
            max_value=end_datetime,
            key="replay_slider", on_change=seek_replay,
            step=pd.Timedelta(seconds=1).to_pytimedelta(), # step 也要统一
            format="HH:mm:ss",
            label_visibility="collapsed"
        )
        
    with col_btn_play:
        # 根据状态显示不同的按钮
        is_playing = st.session_state.get('auto_refresh', False)
        if is_playing:
            st.button("暂停", type="primary", help="暂停", width="stretch", on_click=set_playback, args=(False,))
        else:
            st.button("播放", type="primary", help="播放", width="stretch", on_click=set_playback, args=(True,))

    with col_btn_reset:
        st.button("重置", width="stretch", on_click=restart_replay, args=(start_datetime,))

    # 获取快照
    snapshot = engine.get_snapshot_at_time(current_time)
    
    # --- 检查是否处于板块详情模式 (Drill-down) ---
    if st.session_state.get('active_sector'):
        render_sector_detail_view(engine, snapshot)
        return
    # ----------------------------------------
    
    market_summary(snapshot['stats'])

    # 创建标签页
    tab1, tab2, tab3, tab4, tab5 = st.tabs([
        "个股排行",
        "板块排行",
        "异动监控",
        "分时图",
        "板块热度"
    ], key="replay_tabs", on_change="rerun")
    
    with tab1:
        modes = {"涨幅榜": "gain", "跌幅榜": "loss", "涨速榜": "speed"}
        sort_mode = st.radio("排序模式", list(modes), horizontal=True,
                             label_visibility="collapsed", key="stock_sort_mode")
        df_display = engine.stock_leaders(snapshot, modes[sort_mode])
        if not df_display.empty:
            # 添加排名列（注意：这只是初始排名，用户排序后排名列数字不会变）
            df_display['排名'] = df_display.index + 1
            
            # 重命名列为中文
            df_show = df_display.rename(columns={
                'stock_name': '名称',
                'stock_code': '代码',
                'price': '价格',
                'pct_change': '涨跌幅',
                'speed': '5分钟涨速',
                'volume': '成交量'
            })
            
            # 只保留需要的列
            df_show = df_show[['排名', '代码', '名称', '价格', '涨跌幅', '5分钟涨速', '成交量']]
            
            # 定义样式函数：红涨绿跌
            def color_change(val):
                if val > 0:
                    return 'color: #d72c38'  # 红色
                elif val < 0:
                    return 'color: #00835b'  # 绿色
                return 'color: #58677a'      # 默认灰白
            
            # 应用样式
            # 注意：Styler 对象传给 dataframe 后，on_select 返回的索引依然对应原始 DataFrame 的索引
            styled_df = (df_show.style.map(color_change, subset=['涨跌幅', '5分钟涨速'])
                         .map(lambda n: 'background-color: #fff0f0; color: #c82936' if n <= 3
                              else 'color: #637187', subset=['排名']))
            
            # 配置列显示格式
            column_config = {
                "排名": st.column_config.NumberColumn("排名", width="small", format="%d"),
                "代码": st.column_config.TextColumn("代码", width="medium"),
                "名称": st.column_config.TextColumn("名称 ↗", width="medium", help="点击股票名称查看分时图"),
                # 价格去掉 ¥ 符号
                "价格": st.column_config.NumberColumn("价格", width="medium", format="%.2f"),
                "涨跌幅": st.column_config.NumberColumn("涨跌幅", width="medium", format="%+.2f%%"),
                "5分钟涨速": st.column_config.NumberColumn("5分钟涨速（百分点）", format="%+.2f", help="当前涨跌幅减去 5 个交易分钟前的涨跌幅，跨午休时跳过休市时段。数据不足时从当日首笔成交算起。"),
                "成交量": st.column_config.NumberColumn("成交量（手）", width="medium", format="localized")
            }
            
            # 回调使用点击时显示的榜单，避免刷新后同一行换成另一只股票。
            ranking_key = "stock_ranking_display"
            def open_ranked_stock():
                cells = st.session_state[ranking_key]["selection"]["cells"]
                if not cells or cells[0][1] != "名称":
                    return
                row = df_show.iloc[cells[0][0]]
                code = str(row["代码"])
                st.session_state.chart_stock = code
                st.session_state.replay_tabs = "分时图"
                st.session_state.detail_tabs = "分时图"
                st.session_state[ranking_key] = {"selection": {"cells": [], "rows": [], "columns": []}}

            st.dataframe(
                styled_df,
                column_config=column_config,
                width="stretch",
                hide_index=True,
                height="content", row_height=34, key=ranking_key,
                selection_mode="single-cell", on_select=open_ranked_stock
            )
            
            st.caption(f"全市场前 20 名 · 每 {REFRESH_SECONDS} 秒刷新 · 涨速按日涨跌幅的变化计算")
        else:
            st.info("暂无数据")

    with tab2:
        st.subheader("🏢 板块涨幅排行")
        sector_rankings = engine.calculate_sector_rankings(snapshot, top_n=top_n_sectors)
        
        if not sector_rankings.empty:
            display_df = sector_rankings.copy()
            display_df['平均涨跌幅'] = display_df['avg_pct_change'].apply(
                lambda x: f"+{x:.2f}%" if x > 0 else f"{x:.2f}%"
            )
            
            st.dataframe(
                display_df[['sector', '平均涨跌幅', 'stock_count']],
                column_config={
                    'sector': '板块',
                    'stock_count': '成分股数量',
                },
                hide_index=False,
                width='stretch'
            )
        else:
            st.info("暂无数据(请确保已加载行业映射文件)")
    
    with tab3:
        st.subheader("异动监控")
        
        # 添加异动监控条件设置
        col_filter1, col_filter2, col_filter3, col_filter4 = st.columns(4)
        
        with col_filter1:
            monitor_rise = st.checkbox("监控涨幅", value=True, help="监控快速拉升", key="cb_monitor_rise")
            if monitor_rise:
                rise_threshold = st.slider("涨幅阈值(%)", 1.0, 10.0, rapid_rise_threshold, 0.5, key="rise_thresh")
            else:
                rise_threshold = None
        
        with col_filter2:
            monitor_fall = st.checkbox("监控跌幅", value=True, help="监控快速下跌", key="cb_monitor_fall")
            if monitor_fall:
                fall_threshold = st.slider("跌幅阈值(%)", -10.0, -1.0, -rapid_rise_threshold, 0.5, key="fall_thresh")
            else:
                fall_threshold = None
        
        with col_filter3:
            monitor_limit = st.checkbox("监控涨跌停", value=True, help="监控封板与炸板异动", key="cb_monitor_limit")
            enable_volume_filter = st.checkbox("成交额过滤", value=False, help="只显示成交额达到一定金额的异动", key="cb_vol_filter")
            if enable_volume_filter:
                volume_threshold = st.number_input("最小成交额(万元)", min_value=0, value=100, step=50, key="vol_thresh")
            else:
                volume_threshold = None
        
        # 异动监控布局：增加控制按钮
        col_ctrl1, col_ctrl2, col_ctrl3 = st.columns([2, 2, 8])
        with col_ctrl1:
            if st.button("🧹 清除异动日志", width="stretch"):
                st.session_state.abnormal_log = []
                st.session_state.processed_events = set()
        with col_ctrl2:
            monitor_paused = st.toggle("⏸️ 暂停监控更新", value=False)
            
        # 调用后端检测逻辑
        if not monitor_paused:
            # 1. 监测涨跌停（封板/炸板）
            limit_events = engine.detect_limit_movements() if monitor_limit else []
            for event in limit_events:
                # 生成指纹：股票代码 + 事件类型 + 时间(分钟级别去重)
                event_fingerprint = f"{event['stock_code']}_{event['event_type']}_{event['time'][:5]}"
                if event_fingerprint not in st.session_state.processed_events:
                    st.session_state.processed_events.add(event_fingerprint)
                    # 添加到日志开头
                    st.session_state.abnormal_log.insert(0, {
                        'time': event['time'],
                        'stock_code': event['stock_code'],
                        'stock_name': event['stock_name'],
                        'type': event['desc'],
                        'detail': f"价格: ¥{event['price']:.2f} ({event['pct_change']:+.2f}%)",
                        'color': 'red' if 'up' in event['event_type'] else 'green',
                        'timestamp': time_module.time()
                    })

            # 2. 监测快速涨跌
            abnormal_stocks = engine.detect_abnormal_movement(
                time_window_minutes=rapid_rise_window,
                rise_threshold=rise_threshold,
                fall_threshold=fall_threshold,
                volume_threshold=volume_threshold
            )
            for stock in abnormal_stocks:
                # 快速涨跌去重逻辑更严格一些：每个股票每 5 分钟只记录一次同类型异动
                # 这里使用当前回放时间的小时:分钟作为指纹的一部分
                replay_time_str = st.session_state.replay_time.strftime('%H:%M')
                event_fingerprint = f"{stock['stock_code']}_{stock['movement_type']}_{replay_time_str}"
                
                if event_fingerprint not in st.session_state.processed_events:
                    st.session_state.processed_events.add(event_fingerprint)
                    m_type_name = "🚀 快速拉升" if stock['movement_type'] == 'rise' else "📉 快速下挫"
                    st.session_state.abnormal_log.insert(0, {
                        'time': st.session_state.replay_time.strftime('%H:%M:%S'),
                        'stock_code': stock['stock_code'],
                        'stock_name': engine.get_stock_name(stock['stock_code']),
                        'type': m_type_name,
                        'detail': f"{rapid_rise_window}分钟内变动 {stock['pct_change']:+.2f}% (¥{stock['start_price']:.2f} -> ¥{stock['end_price']:.2f})",
                        'color': 'red' if stock['movement_type'] == 'rise' else 'green',
                        'timestamp': time_module.time()
                    })

        # 日志限制：只保留最近 100 条
        if len(st.session_state.abnormal_log) > 100:
            st.session_state.abnormal_log = st.session_state.abnormal_log[:100]

        # 展示异动日志
        if st.session_state.abnormal_log:
            log_df = pd.DataFrame(st.session_state.abnormal_log)
            
            # 使用原生 dataframe 渲染，增加一些样式指示
            st.dataframe(
                log_df[['time', 'stock_code', 'stock_name', 'type', 'detail']],
                column_config={
                    'time': '时间',
                    'stock_code': '代码',
                    'stock_name': '名称',
                    'type': '异动类型',
                    'detail': '详情'
                },
                hide_index=True,
                width="stretch",
                height=600
            )
            st.caption(f"💡 当前日志共 {len(st.session_state.abnormal_log)} 条记录。已自动过滤重复项。")
        # 显示当前监控条件
        conditions = []
        if monitor_limit: conditions.append("封板/炸板")
        if rise_threshold: conditions.append(f"涨幅>{rise_threshold}%")
        if fall_threshold: conditions.append(f"跌幅<{fall_threshold}%")
        condition_text = " + ".join(conditions) if conditions else "无"
        st.caption(f"⚙️ 当前监控中（窗口:{rapid_rise_window}分）: {condition_text}")
    
    with tab4:
        st.subheader("🔍 个股分时查看器")
        
        if len(engine.all_data) > 0:
            if not hasattr(engine, "search_options"):
                engine.search_options = [(code, engine.get_stock_name(code)) for code in sorted(engine.all_data)]
            selected = st.session_state.get("chart_stock")
            if selected not in engine.all_data:
                selected = None
            search = stock_search(
                key="stock_search_input", height="content",
                data={"selected": selected, "stocks": engine.search_options},
                on_pick_change=lambda: None,
            )
            if search.pick is not None and (search.pick == "" or search.pick in engine.all_data):
                selected = st.session_state.chart_stock = search.pick

            if selected:
                stock_code = selected
                stock_name = engine.get_stock_name(stock_code)

                # 获取股票数据
                stock_data = engine.all_data.get(stock_code)
                
                if stock_data is not None and not stock_data.empty:
                    opening = datetime.combine(current_date, time(9, 30))
                    controls, mode, scale, status = st.columns([2, 2, 2, 3], vertical_alignment="center")
                    controls.button("从开盘播放", on_click=restart_replay, args=(opening, True),
                                    disabled=end_datetime <= opening, width="stretch")
                    full_day = mode.toggle("查看全天", key="stock_full_day")
                    detail = scale.toggle("秒级放大", key="stock_second_detail",
                                          help="放大至最后一笔成交前的 60 秒，按秒汇总成交量。")
                    close = datetime.combine(current_date, time(15))
                    finished = full_day or current_time >= close
                    status.caption("全天行情" if full_day else f"回放至 {current_time:%H:%M:%S} · {replay_speed_multiplier}×")
                    # 逐笔数据按时间升序排列，包含回放时刻的全部成交。
                    stop = len(stock_data) if full_day else stock_data["datetime"].searchsorted(current_time, side="right")
                    display_data = stock_data.iloc[:stop]
                    period = "全天" if full_day else f"截至 {current_time:%H:%M:%S} 的"
                    detail_tab1, detail_tab2 = st.tabs(["分时图", "逐笔交易"], key="detail_tabs", on_change="rerun")
                    if display_data.empty:
                        st.info("当前时刻暂无成交，请继续播放或拖动时间轴。")
                    elif detail_tab1.open:
                        current_price = display_data["price"].iloc[-1]
                        # 确定昨收价和价格范围
                        if 'pre_close' in display_data.columns:
                            real_pre_close = display_data['pre_close'].iloc[0]
                            pct_change = (current_price - real_pre_close) / real_pre_close * 100
                        else:
                            real_pre_close = display_data['price'].iloc[0] # Fallback
                            pct_change = 0

                        # 计算基础涨跌停范围
                        base_limit = 0.2 if (stock_code.startswith('688') or stock_code.startswith('300') or stock_code.startswith('689')) else 0.1
                        if stock_code.startswith(('8', '4', '92')): base_limit = 0.3
                        
                        # 检查实际价格波动是否超过限制
                        max_price = display_data['price'].max()
                        min_price = display_data['price'].min()
                        max_dev = max(abs(max_price - real_pre_close), abs(min_price - real_pre_close)) / real_pre_close
                        limit_ratio = max(base_limit, max_dev * 1.1)
                        
                        render_intraday(display_data, stock_code, stock_name, real_pre_close,
                                        limit_ratio, "收盘" if finished else "现价", detail)
                        st.caption("逐笔明细 · B 主动买入 · S 主动卖出 · 灰色未分类。分钟源数据的回放秒数为均匀分配的估算值。")

                        # 显示统计信息
                        quote = st.columns(4)
                        quote[0].metric("收盘价" if finished else "最新价", f"{current_price:.2f}")
                        quote[1].metric("涨跌幅", f"{pct_change:+.2f}%")
                        quote[2].metric("最高价", f"{max_price:.2f}")
                        quote[3].metric("最低价", f"{min_price:.2f}")
                        if 'vol' in display_data:
                            lots = display_data['vol'].sum()
                            amount = (display_data['vol'] * display_data['price']).sum() * 100
                            st.caption(f"{period}成交量 {lots:,.0f} 手　 · 　成交额约 {amount/10000:,.1f} 万元")

                    else:
                        # 逐笔交易明细
                        st.markdown(f"**{period}交易明细（共 {len(display_data)} 笔）**")
                        
                        # 添加涨跌标识
                        tick_display = display_data.copy()
                        tick_display["买卖"] = trade_sides(display_data).map({0: "B", 1: "S", -1: "未分类"})
                        if len(tick_display) > 1:
                            tick_display['变化'] = tick_display['price'].diff()
                            tick_display['方向'] = tick_display['变化'].apply(
                                lambda x: '🔴 ↑' if x > 0 else ('🟢 ↓' if x < 0 else '⚪ ─')
                            )
                        else:
                            tick_display['方向'] = '⚪ ─'
                        
                        # 反向排序（最新的在前）
                        tick_display = tick_display.iloc[::-1]
                        
                        # 格式化列
                        tick_display['时间'] = tick_display['datetime'].dt.strftime('%H:%M:%S')
                        tick_display['价格'] = tick_display['price'].apply(lambda x: f"¥{x:.2f}")
                        tick_display['成交量'] = tick_display['vol'].apply(lambda x: f"{int(x)}")
                        
                        # 选择显示的列
                        display_cols = ['时间', '价格', '成交量', '买卖', '方向']
                        
                        # 显示数据表格（带滚动）
                        st.dataframe(
                            tick_display[display_cols],
                            column_config={
                                "时间": st.column_config.TextColumn("时间", width="medium"),
                                "价格": st.column_config.TextColumn("价格", width="medium"),
                                "成交量": st.column_config.TextColumn("成交量(手)", width="medium"),
                                "方向": st.column_config.TextColumn("方向", width="small"),
                            },
                            hide_index=True,
                            height=500,
                            width="stretch"
                        )
                        
                        # 添加下载按钮
                        st.divider()
                        csv = tick_display[display_cols].to_csv(index=False, encoding='utf-8-sig')
                        st.download_button(
                            label="📥 下载逐笔数据 (CSV)",
                            data=csv,
                            file_name=f"{stock_code}_{stock_name}_{'全天' if full_day else current_time.strftime('%H%M%S')}逐笔.csv",
                            mime="text/csv",
                            width="stretch"
                        )
                else:
                    st.warning(f"❌ 未加载股票 {stock_code} 的数据")
        else:
            st.info("暂无数据")
        
    if not tab5.open:
        return
    with tab5:
        heat_tab1, heat_tab2, heat_tab3 = st.tabs(["热度卡片", "热力图", "拉升板块"])
        
        with heat_tab1:
            render_sector_analysis(engine, snapshot, top_n=10)
        
        with heat_tab2:
            render_sector_heatmap(engine, snapshot)
        
        with heat_tab3:
            render_rapid_rise_sectors(
                engine, 
                snapshot, 
                time_window=rapid_rise_window,
                threshold=rapid_rise_threshold,
                top_n=10
            )


def render_replay_page():
    with st.sidebar:
        st.header("回放设置")
        
        # 数据目录选择 - 支持两种结构
        # 1. 新结构: data/20251222/tick/
        # 2. 旧结构: data/tick_20251222/
        
        data_dirs = []
        
        # 查找包含数据的目录
        for date_dir in Path("data").glob("*"):
            if date_dir.is_dir() and date_dir.name.isdigit() and len(date_dir.name) == 8:
                # 检查是否包含合并后的数据文件（优先）或传统的 tick 文件夹
                merged_file = date_dir / "tick_data.parquet"
                tick_dir = date_dir / "tick"
                if merged_file.exists():
                    data_dirs.append(date_dir)
                elif tick_dir.exists() and tick_dir.is_dir():
                    data_dirs.append(tick_dir)
        
        # 查找旧结构 (tick_YYYYMMDD)
        old_dirs = list(Path("data").glob("tick_*"))
        for d in old_dirs:
            if d.is_dir():
                data_dirs.append(d)
        
        if not data_dirs:
            st.error("未找到数据目录,请先下载数据!")
            st.stop()
        
        # 自定义排序键
        def get_date_key(path):
            name = path.name
            if name.startswith('tick_'): return name.replace('tick_', '')
            if name == 'tick': return path.parent.name
            return name # 目录本身就是日期名 (如 20240103)
            
        data_dirs.sort(reverse=True, key=get_date_key)
        
        def format_day(path):
            key = get_date_key(path)
            try:
                return datetime.strptime(key, "%Y%m%d").strftime("%Y-%m-%d")
            except ValueError:
                return key

        selected_dir = st.selectbox(
            "选择交易日期",
            options=data_dirs,
            format_func=format_day
        )
        
        st.divider()
        
        # 提取数据日期
        if selected_dir.name == 'tick':
            date_str = selected_dir.parent.name
        elif selected_dir.name.startswith('tick_'):
            date_str = selected_dir.name.replace("tick_", "")
        else:
            date_str = selected_dir.name
        try:
            current_date = datetime.strptime(date_str, "%Y%m%d").date()
        except:
            current_date = datetime.today().date()
            
        left, right = st.columns(2)
        start_time = left.time_input("开始时间", value=time(9, 30))
        end_time = right.time_input("结束时间", value=time(15, 0))

        replay_speed_multiplier = st.select_slider(
            "回放速度",
            options=[1, 5, 10, 30, 60, 120, 300, 600],
            value=60,
            format_func=lambda x: f"{x}x"
        )
        
        st.caption(f"每 {REFRESH_SECONDS} 秒刷新 · 每秒回放 {replay_speed_multiplier} 秒")
        st.divider()
        with st.expander("榜单与异动设置"):
            # 板块映射源选择
            current_source = SECTOR_MAPPING_CONFIG.get('source', 'iwencai')
            sector_source = st.selectbox(
                "板块映射源",
                options=["iwencai", "eastmoney"],
                index=0 if current_source == 'iwencai' else 1,
                help="选择不同的板块映射格式：iwencai（更全面）或 eastmoney（传统分类）"
            )

            # 如果设置改变，更新 config 并重新加载
            if sector_source != current_source:
                SECTOR_MAPPING_CONFIG['source'] = sector_source
                if 'engine' in st.session_state:
                    # 清空旧映射
                    st.session_state.engine.industry_map = {}
                    st.session_state.engine.concept_map = {}
                    st.session_state.engine.region_map = {}
                    # 重新加载
                    st.session_state.engine.load_sector_mappings()
                    st.toast(f"✅ 板块映射源已切换至 {sector_source}")
                    st.rerun()

            top_n_sectors = st.number_input("板块排行显示数量", min_value=5, max_value=50, value=15)

            rapid_rise_window = st.slider("异动检测时间窗口(分钟)", 1, 30, 5, help="检测股票在此时间窗口内的涨跌幅变化")
            rapid_rise_threshold = st.slider("异动幅度阈值(%)", 1.0, 10.0, 3.0, 0.5, help="默认涨跌幅阈值，可在异动监控页面单独调整")

    # 初始化引擎
    day_dir = selected_dir.parent if selected_dir.name == 'tick' else selected_dir
    sources = (day_dir / 'tick_data.parquet', day_dir / f'stock_pre_close_{date_str}.csv',
               'data/eastmoney_all_stocks.csv', *SECTOR_MAPPING_CONFIG[sector_source + '_files'].values())
    revision = tuple(stamp(path) for path in sources)
    if ('engine' not in st.session_state or st.session_state.get('current_dir') != str(selected_dir)
            or st.session_state.get('revision') != revision):
        load_start = time_module.perf_counter()
        st.session_state.initialized = False
        set_playback(False)
        with st.spinner("正在初始化复盘引擎..."):
            tick_data_file = selected_dir.parent / "tick_data.parquet"
            if tick_data_file.exists():
                st.session_state.engine = ReplayEngine(str(tick_data_file.parent / "tick"))
                #logging.info(f"使用优化格式: {tick_data_file}")
            else:
                st.session_state.engine = ReplayEngine(str(selected_dir))
            
            st.session_state.current_dir = str(selected_dir)
            st.session_state.loaded_stocks = set()
            st.session_state.data_date = current_date
            # 初始化异动日志记录
            st.session_state.abnormal_log = []
            st.session_state.processed_events = set() # 用于去重的事件指纹
        
        # 数据加载 - 使用多线程并行加载
        with st.spinner(f"正在加载 {current_date} 的全量数据..."):
            progress_bar = st.progress(0)
            status_text = st.empty()
            
            # 定义进度回调函数
            def update_progress(current, total):
                progress_bar.progress(current / total)
                status_text.text(f"⚡ 行情加载中: {current}/{total} 只股票 ({current/total*100:.1f}%)")
            
            # 使用多线程加载（8个线程并行）
            loaded_count = st.session_state.engine.load_all_stocks_parallel(
                max_workers=8, 
                progress_callback=update_progress
            )
            
            # 更新已加载股票集合
            st.session_state.loaded_stocks = set(st.session_state.engine.all_data.keys())
            
            progress_bar.empty()
            status_text.empty()
            
            # 刷新一次股票名称映射（从parquet文件中提取）
            st.session_state.engine.load_stock_names()
            
            # 智能检测数据实际起始时间
            st.session_state.engine.detect_data_time_range()
        
        st.session_state.revision = revision
        elapsed = time_module.perf_counter() - load_start
        mode = getattr(st.session_state.engine, 'cache_mode', 'legacy')
        label = {'memory': '内存缓存', 'disk': '磁盘缓存', 'build': '首次处理'}.get(mode, '常规加载')
        st.session_state.load_summary = f"{label} · {loaded_count:,} 只股票 · {elapsed:.2f} 秒"

        if 'replay_time' in st.session_state:
            del st.session_state.replay_time
            
        st.session_state.initialized = True
    
    if 'load_summary' in st.session_state:
        st.sidebar.caption(st.session_state.load_summary)
    # 检查回放时间逻辑
    engine = st.session_state.engine
    if 'replay_time' not in st.session_state or st.session_state.replay_time.date() != current_date:
        if hasattr(engine, 'data_start_time') and engine.data_start_time:
            st.session_state.replay_time = engine.data_start_time
        else:
            st.session_state.replay_time = datetime.combine(current_date, start_time)
    
    # 只有在引擎完全初始化后才渲染回放片段，防止初始化期间的 Fragment ID 错误
    if st.session_state.get('initialized', False):
        auto_refresh_display(
            engine=engine,
            current_date=current_date,
            start_time=start_time,
            end_time=end_time,
            replay_speed_multiplier=replay_speed_multiplier,
            top_n_sectors=top_n_sectors,
            rapid_rise_window=rapid_rise_window,
            rapid_rise_threshold=rapid_rise_threshold
        )
    else:
        st.info("⌛ 正在准备回放环境...")


def download_dates(today, busy):
    """Return the selected calendar dates; an incomplete interval is never submitted."""
    first = datetime(2020, 1, 1).date()
    mode = st.radio("选择方式", ["单日", "日期范围", "多选日期"], horizontal=True,
                    key="download_mode", disabled=busy, label_visibility="collapsed")
    limits = dict(disabled=busy, min_value=first, max_value=today, format="YYYY-MM-DD")
    if mode == "单日":
        return [st.date_input("下载日期", today, key="download_day", **limits)]
    if mode == "日期范围":
        left, right = st.columns(2)
        start = left.date_input("开始日期", max(first, today - timedelta(days=6)),
                                key="download_start", **limits)
        end = right.date_input("结束日期", today, key="download_end", **limits)
        if start > end:
            st.warning("结束日期不能早于开始日期。")
            return []
        return [start + timedelta(days=i) for i in range((end-start).days + 1)]
    options = [today - timedelta(days=i) for i in range((today-first).days + 1)]
    chosen = st.multiselect("下载日期", options, format_func=lambda d: d.isoformat(),
                            placeholder="输入日期搜索，可选择多个不连续的日期", key="download_days", disabled=busy)
    return sorted(set(chosen))


def run_downloads(days, workers):
    results = []
    overall = st.progress(0, text=f"总进度  0 / {len(days)} 天")
    task = st.empty()
    report = st.empty()
    for i, day in enumerate(days, 1):
        code = day.strftime("%Y%m%d")
        task.progress(0, text=f"{day} · 正在连接行情服务器")

        def update(curr, total):
            if total and (curr == total or curr % max(1, total // 100) == 0):
                text = "正在重试或合并文件" if curr == total else f"已处理 {curr:,} / {total:,} 只股票"
                task.progress(min(curr / total, 1.0), text=f"{day} · {text}")

        try:
            saved, missed, merged = StockDataDownloader().download_all_stocks(
                int(code), max_workers=workers, output_dir=f"data/{code}/tick", progress_callback=update)
            if merged:
                status = "部分完成" if missed else "已完成"
                detail = f"已获取 {saved:,} 只 · 未获取 {missed:,} 只"
            else:
                status, detail = "未生成行情", "请检查休市日期、数据源或本地文件"
        except Exception as exc:
            status, detail = "下载失败", str(exc)
        results.append({"日期": str(day), "状态": status, "详情": detail})
        st.session_state.download_report = results.copy()
        overall.progress(i / len(days), text=f"总进度  {i} / {len(days)} 天")
        report.dataframe(results, hide_index=True, width="stretch")
    task.empty()


def render_download_page():
    today = datetime.now().date()
    busy = st.session_state.get("download_busy", False)
    with st.sidebar:
        st.header("下载设置")
        workers = st.slider("并发线程数", 1, 100, 50, disabled=busy)
        st.caption("按日期依次下载，线程数仅控制当天的并发量。")
        skip = st.checkbox("跳过本地已有行情", value=True, disabled=busy,
                           help="按日期检查 tick_data.parquet。取消勾选后，已有日期也会重新合并，可能覆盖原文件。")
        st.divider()
        st.subheader("保存位置")
        st.caption("data / YYYYMMDD / tick_data.parquet")
        st.caption("完成后可在「历史复盘」中选择对应日期。")

    st.markdown(f'<div class="headline"><div><strong>数据下载</strong><span>全市场分时成交与昨收价</span></div>'
                f'<em>{today:%Y-%m-%d}</em></div>', unsafe_allow_html=True)
    with st.container(border=True, key="download_form"):
        st.subheader("选择下载日期")
        picked = download_dates(today, busy)
        weekdays = [d for d in picked if d.weekday() < 5]
        local = {d for d in weekdays if (Path("data") / d.strftime("%Y%m%d") / "tick_data.parquet").is_file()}
        queue = [d for d in weekdays if not skip or d not in local]
        counts = [("已选日期", len(picked)), ("跳过周末", len(picked)-len(weekdays)),
                  ("本地已有", len(local)), ("待下载", len(queue))]
        cells = "".join(f"<div><small>{name}</small><strong>{n}</strong></div>" for name, n in counts)
        st.markdown(f'<div class="market download-counts">{cells}</div>', unsafe_allow_html=True)
        note, action = st.columns([3, 1], vertical_alignment="center")
        note.caption("自动跳过周六、周日。节假日或尚未归档的日期可能没有行情。")
        if local and not skip:
            note.warning("本地已有的行情文件将重新合并，可能覆盖原文件。")
        if action.button(f"开始下载（{len(queue)} 天）", type="primary", width="stretch",
                         disabled=busy or not queue, key="download_submit"):
            st.session_state.download_plan = (queue, workers)
            st.session_state.download_busy = True
            st.rerun()

    if busy:
        days, threads = st.session_state.download_plan
        st.subheader("下载进度")
        try:
            run_downloads(days, threads)
        finally:
            st.session_state.download_busy = False
            st.session_state.pop("download_plan", None)
        st.rerun()

    if st.session_state.get("download_report"):
        st.subheader("最近一次下载结果")
        st.dataframe(st.session_state.download_report, hide_index=True, width="stretch")
    st.subheader("任务预览")
    if weekdays:
        rows = [{"日期": str(d), "星期": "周" + "一二三四五"[d.weekday()],
                 "本地行情": "已有文件" if d in local else "未下载",
                 "计划": "跳过" if skip and d in local else "下载并合并" if d in local else "下载"}
                for d in weekdays]
        st.dataframe(rows, hide_index=True, width="stretch", row_height=36)
    elif picked:
        st.caption("所选日期均为周末，请选择其他日期。")
    else:
        st.caption("选择日期后，这里会显示下载计划。")


def main():
    # 侧边栏导航
    st.sidebar.markdown('<div class="brand"><i><b></b><b></b><b></b></i>A股复盘</div>', unsafe_allow_html=True)
    page = st.sidebar.radio("选择功能模块", ["历史复盘", "数据下载"],
                            horizontal=True, label_visibility="collapsed", disabled=st.session_state.get("download_busy", False))
    st.sidebar.divider()
    if page == "历史复盘":
        render_replay_page()
    else:
        render_download_page()


if __name__ == "__main__":
    main()
