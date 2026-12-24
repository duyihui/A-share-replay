"""Persistent intraday chart with per-trade prices and volumes."""
from pathlib import Path

import pandas as pd
import streamlit as st

chart = st.components.v2.component(
    "intraday_trade_tape",
    js=Path(__file__).with_name("intraday.js").read_text(encoding="utf8"),
)


def trade_sides(ticks):
    if "buyorsell" not in ticks:
        return pd.Series(-1, index=ticks.index)
    side = pd.to_numeric(ticks["buyorsell"], errors="coerce")
    return side.where(side.isin([0, 1]), -1).astype(int)


def render_intraday(ticks, code, name, close, limit, label, detail):
    seconds = (ticks.datetime - ticks.datetime.dt.normalize()).dt.total_seconds().astype(int)
    chart(key="intraday_canvas", height=440, data={
        "title": f"{code} {name} · {label}", "code": code, "detail": detail,
        "close": float(close), "limit": float(limit),
        "times": seconds.tolist(), "prices": ticks.price.tolist(),
        "volumes": ticks.vol.astype(int).tolist(), "sides": trade_sides(ticks).tolist(),
    })
