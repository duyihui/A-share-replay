<script setup lang="ts">
import { computed, ref, onMounted, onUnmounted, watchEffect } from "vue";
import { useReplay, tradeCount, fmt, clock, pct, color, chartInk } from "./replay";
import { desk } from "./desk";

import { markers } from "./training";
const r = useReplay();
const props = defineProps<{ showBoards: boolean }>();
const canvas = ref<HTMLCanvasElement>();
const width = ref(700);
const cursor = ref<number>();
const left = 56,
  right = 15;
const enlarged = ref(false),
  average = ref(true),
  screen = ref<HTMLElement>();
const zoom = computed(() => r.grid && enlarged.value);
const displayed = computed(() =>
  zoom.value ? r.selected.filter((x) => x.code === r.code) : r.selected,
);
function fullscreen() {
  if (document.fullscreenElement) document.exitFullscreen();
  else screen.value?.requestFullscreen();
}
const layout = ref("auto");
const split = computed(
  () =>
    r.grid ||
    layout.value === "split" ||
    (layout.value === "auto" && r.selected.length >= 3),
);
const panelHeight = 144;
const columns = computed(() =>
  r.grid && !zoom.value
    ? Math.max(1, Math.min(r.cells >= 6 ? 3 : 2, Math.floor(width.value / 280)))
    : 1,
);
const cellWidth = computed(() => width.value / columns.value);
const cellHeight = computed(() =>
  zoom.value ? 435 : r.cells >= 6 ? 204 : 246,
);
function activate(e: MouseEvent) {
  if (!r.grid || e.shiftKey) {
    const local = e.offsetX % cellWidth.value;
    if (local < left || local > cellWidth.value - right) return;
    move(e);
    r.seek(pointerTime.value);
    return;
  }
  const item =
    displayed.value[
      Math.floor(e.offsetY / cellHeight.value) * columns.value +
        Math.floor(e.offsetX / cellWidth.value)
    ];
  if (item) r.select(item.code);
}
const chartHeight = computed(() =>
  r.grid
    ? Math.ceil(
        zoom.value ? 1 : Math.max(r.cells, r.selected.length) / columns.value,
      ) * cellHeight.value
    : split.value
      ? panelHeight * r.selected.length + 22
      : 316,
);
// Reserve the entire 11:30 minute for the original engine's interpolated trades.
const trading = (t: number) => (t < 41460 ? t : Math.max(41460, t - 5340));
const wall = (t: number) => (t < 41460 ? t : t + 5340);
const until = computed(() =>
  r.full
    ? Math.max(54000, ...r.selected.map((x) => x.tape?.times.at(-1) ?? 0))
    : r.now,
);
const range = computed(() => {
  const t = trading(until.value);
  const start = r.detail ? t - 59 : Math.min(33900, r.minimum);
  const end = r.detail ? t : Math.max(trading(54000), t);
  const marks = r.detail
    ? [start, start + 20, start + 40, end]
    : [34200, 37800, 41400, 50400, 54000].map(trading);
  return {
    start,
    end,
    marks: cellWidth.value < 460 ? [marks[0], marks[2], marks.at(-1)!] : marks,
  };
});
function x(t: number) {
  const { start, end } = range.value;
  return (
    left + ((t - start) / (end - start)) * (cellWidth.value - left - right)
  );
}
const pointerTime = computed(() => {
  if (cursor.value === undefined) return until.value;
  const { start, end } = range.value;
  return wall(Math.round(start + cursor.value * (end - start)));
});
const hoverTime = computed(() => Math.min(until.value, pointerTime.value));
function move(e: MouseEvent) {
  const pos =
    ((e.offsetX % cellWidth.value) - left) / (cellWidth.value - left - right);
  cursor.value = Math.min(1, Math.max(0, pos));
}
const series = computed(() =>
  displayed.value.map(({ code, stroke, tape }) => {
    const count = tape ? tradeCount(tape.times, until.value) : 0;
    const first = tape
      ? tradeCount(tape.times, wall(range.value.start) - 1)
      : 0;
    const base = tape?.close || tape?.prices[0] || 1;
    return { code, stroke:chartInk(stroke), tape, count, first, base };
  }),
);
const rows = computed(() =>
  series.value.map(({ code, stroke, tape, base }) => {
    if (!tape) return { code, stroke, status: "读取中" };
    const t = hoverTime.value;
    const n = tradeCount(tape.times, t);
    if (!n) return { code, stroke, status: "暂无成交" };
    const price = tape.prices[n - 1];
    const start = r.detail ? t : Math.floor(t / 60) * 60;
    let buy = 0,
      sell = 0,
      lots = 0;
    for (let i = tradeCount(tape.times, start - 1); i < n; i++) {
      const v = tape.volumes[i];
      lots += v;
      if (tape.sides[i] === 0) buy += v;
      if (tape.sides[i] === 1) sell += v;
    }
    return {
      code,
      stroke,
      price,
      change: (price / base - 1) * 100,
      buy,
      sell,
      lots,
    };
  }),
);
// Only visible trades affect the vertical scale, including when seeking backwards.
const extent = computed(() => {
  let max = 0;
  for (const { tape, count, first, base } of series.value) {
    if (!tape) continue;
    for (let i = Math.max(0, first - 1); i < count; i++)
      max = Math.max(max, Math.abs(tape.prices[i] / base - 1) * 100);
  }
  const step = max < 1 ? 0.25 : max < 5 ? 0.5 : 1;
  return Math.max(step, Math.ceil((max * 1.04) / step) * step);
});
// Cache only completed prefixes. Seeking back never draws a later sample.
const averages = new WeakMap<
  object,
  { lots: number; amount: number; values: number[] }
>();
function paint() {
  const dark = desk.dark, muted = dark ? "#afc0d7" : "#65748b";
  const red = dark ? "#ff7783" : "#c93342", green = dark ? "#46d5a3" : "#00825d";
  const el = canvas.value;
  if (!el || el.clientWidth < 100) return;
  width.value = el.clientWidth;
  const w = cellWidth.value;
  const height = chartHeight.value;
  const scale = window.devicePixelRatio || 1;
  if (
    el.width !== Math.round(width.value * scale) ||
    el.height !== Math.round(height * scale)
  ) {
    el.width = Math.round(width.value * scale);
    el.height = Math.round(height * scale);
  }
  const ctx = el.getContext("2d")!;
  ctx.setTransform(scale, 0, 0, scale, 0, 0);
  ctx.clearRect(0, 0, width.value, height);
  ctx.font = "12px system-ui";
  function line(
    x1: number,
    y1: number,
    x2: number,
    y2: number,
    stroke = dark ? "#304259" : "#e6edf4",
  ) {
    ctx.strokeStyle = stroke;
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.lineTo(x2, y2);
    ctx.stroke();
  }
  const px = x(trading(hoverTime.value));
  const panels = split.value
    ? series.value.map((item) => [item])
    : [series.value];
  panels.forEach((items, index) => {
    ctx.save();
    if (r.grid) {
      ctx.translate(
        (index % columns.value) * w,
        Math.floor(index / columns.value) * cellHeight.value,
      );
      const active = items[0].code === r.code;
      ctx.fillStyle = dark ? (active ? "#203653" : "#111d2f") : active ? "#f3f8ff" : "#fbfcfe";
      ctx.beginPath();
      ctx.roundRect(3, 3, w - 6, cellHeight.value - 6, 8);
      ctx.fill();
      ctx.strokeStyle = active ? "#7ba6e1" : dark ? "#304259" : "#dfe6ee";
      ctx.stroke();
    }
    const top = r.grid ? 43 : split.value ? index * panelHeight + 32 : 14;
    const bottom = r.grid
      ? cellHeight.value - 62
      : split.value
        ? (index + 1) * panelHeight - 8
        : 286;
    let span = extent.value;
    if (r.grid && r.settings.axis !== "shared") {
      const { code, tape, base, first, count } = items[0];
      let max = 0;
      if (tape)
        for (let i = Math.max(0, first - 1); i < count; i++)
          max = Math.max(max, Math.abs(tape.prices[i] / base - 1) * 100);
      const rule = /^(30|68)/.test(code)
        ? 20
        : /^(8|4|92)/.test(code)
          ? 30
          : r.names[code]?.includes("ST")
            ? 5
            : 10;
      span =
        r.settings.axis === "fixed"
          ? Math.max(rule, Math.ceil(max - 0.00001))
          : Math.max(0.25, Math.ceil(max * 4.2) / 4);
    }
    const y = (change: number) =>
      top + ((1 - change / span) * (bottom - top)) / 2;
    if (split.value) {
      const row = rows.value[index];
      ctx.fillStyle = row.stroke;
      ctx.textAlign = "left";
      ctx.font = "600 13px system-ui";
      ctx.fillText(
        r.names[row.code] + "  " + row.code,
        r.grid ? 13 : left,
        top - 14,
        Math.max(50, w - (r.grid ? 13 : left) - right - 122),
      );
      ctx.textAlign = "right";
      ctx.fillStyle =
        !r.grid || !row.change
          ? (dark ? "#dfe8f5" : "#243953")
          : row.change > 0
            ? red
            : green;
      ctx.fillText(
        row.change === undefined
          ? row.status!
          : "¥" + row.price.toFixed(2) + "   " + pct(row.change),
        w - right,
        top - 14,
        118,
      );
      ctx.font = "12px system-ui";
    }
    for (let i = -2; i <= 2; i += split.value ? 2 : 1) {
      const v = (span * i) / 2,
        py = y(v);
      line(left, py, w - right, py, i === 0 ? "#92a4bc" : undefined);
      ctx.textAlign = "right";
      ctx.fillStyle = i > 0 ? red : i < 0 ? green : muted;
      ctx.fillText(v.toFixed(2) + "%", left - 6, py + 4);
    }
    for (const m of range.value.marks) {
      const px = x(m);
      line(px, top, px, bottom);
      ctx.textAlign = "center";
      ctx.fillStyle = muted;
      const label = r.detail
        ? clock(wall(m))
        : m === 41400
          ? "11:30 / 13:00"
          : clock(wall(m)).slice(0, 5);
      if (r.grid || index === panels.length - 1)
        ctx.fillText(label, Math.min(w - 34, px), bottom + (r.grid ? 51 : 21));
    }
    if (r.grid) {
      const { tape, first, count } = items[0];
      if (tape) {
        const bins = new Map<number, { volume: number; up: boolean }>();
        for (let i = first; i < count; i++) {
          const col = Math.round(x(trading(tape.times[i])));
          bins.set(col, {
            volume: (bins.get(col)?.volume || 0) + tape.volumes[i],
            up: tape.prices[i] >= (tape.prices[i - 1] ?? items[0].base),
          });
        }
        const peak = Math.max(1, ...Array.from(bins.values(), (b) => b.volume));
        ctx.fillStyle = muted;
        ctx.textAlign = "right";
        ctx.fillText("量", left - 6, bottom + 28);
        for (const [col, b] of bins) {
          ctx.fillStyle = b.up ? "#e79199" : "#68bba8";
          ctx.fillRect(
            col,
            bottom + 34,
            1,
            -Math.max(1, (25 * b.volume) / peak),
          );
        }
      }
    }
    ctx.save();
    ctx.beginPath();
    ctx.rect(left - 4, top - 4, w - right - left + 8, bottom - top + 8);
    ctx.clip();
    for (const { code, stroke, tape, first, count, base } of items) {
      if (!tape || !count) continue;
      if (r.grid && average.value) {
        ctx.strokeStyle = dark ? "#ffbd67" : "#c18010";
        ctx.lineWidth = 1.35;
        ctx.beginPath();
        let state = averages.get(tape);
        if (!state) {
          state = { lots: 0, amount: 0, values: [] };
          averages.set(tape, state);
        }
        for (let i = state.values.length; i < count; i++) {
          state.lots += tape.volumes[i];
          state.amount += tape.prices[i] * tape.volumes[i];
          state.values.push(state.amount / state.lots);
        }
        for (let i = Math.max(0, first - 1); i < count; i++) {
          if (Number.isFinite(state.values[i]))
            ctx.lineTo(
              Math.max(left, x(trading(tape.times[i]))),
              y((state.values[i] / base - 1) * 100),
            );
        }
        ctx.stroke();
      }
      ctx.strokeStyle = stroke;
      ctx.lineWidth = code === r.code ? 2.2 : 1.5;
      ctx.beginPath();
      if (first > 0)
        ctx.moveTo(left, y((tape.prices[first - 1] / base - 1) * 100));
      for (let i = first; i < count; i++) {
        ctx.lineTo(
          x(trading(tape.times[i])),
          y((tape.prices[i] / base - 1) * 100),
        );
      }
      const py = y((tape.prices[count - 1] / base - 1) * 100);
      ctx.lineTo(x(trading(until.value)), py);
      ctx.stroke();
      for (const f of markers(code,r.day,r.now)) {
        const buy=f.side==="买入";
        ctx.save();
        ctx.fillStyle=buy ? red : "#00835b";
        ctx.font="bold 14px system-ui";
        ctx.fillText(buy?"B":"S",x(trading(f.at)),y((f.price/100/base-1)*100));
        ctx.restore();
      }
      if (props.showBoards) {
        for (const [i, label] of tape.boards ?? []) {
          if (i < first || i >= count) continue;
          ctx.fillStyle = label === "炸板" ? (dark ? "#ffbd67" : "#b56309")
            : label === "回封" ? (dark ? "#d4a1ff" : "#7651bb") : red;
          ctx.beginPath();
          ctx.arc(x(trading(tape.times[i])), y((tape.prices[i] / base - 1) * 100), 3.5, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    }
    if (cursor.value !== undefined) {
      ctx.setLineDash([4, 3]);
      line(px, top, px, bottom, "#65748b");
      const value = split.value ? rows.value[index]?.change :
        rows.value.find(row => row.code === r.code)?.change;
      if (value !== undefined)
        line(left, y(value), w - right, y(value), "#8799af");
      ctx.setLineDash([]);
    }
    for (const row of split.value ? [rows.value[index]] : rows.value) {
      if (row.change === undefined) continue;
      ctx.beginPath();
      ctx.arc(px, y(row.change), 3.5, 0, Math.PI * 2);
      ctx.fillStyle = row.stroke;
      ctx.fill();
      ctx.strokeStyle = "white";
      ctx.lineWidth = 1;
      ctx.stroke();
    }
    ctx.restore();
    ctx.restore();
  });
  if (r.grid)
    for (let i = series.value.length; i < (zoom.value ? 1 : r.cells); i++) {
      const x = (i % columns.value) * w,
        y = Math.floor(i / columns.value) * cellHeight.value;
      ctx.fillStyle = dark ? "#1b2b42" : "#f6f8fb";
      ctx.fillRect(x + 4, y + 4, w - 8, cellHeight.value - 8);
      ctx.fillStyle = "#718398";
      ctx.textAlign = "center";
      ctx.fillText("搜索或点击榜单添加", x + w / 2, y + cellHeight.value / 2);
    }
}
let observer: ResizeObserver;
onMounted(() => {
  observer = new ResizeObserver(paint);
  observer.observe(canvas.value!);
});
watchEffect(paint, { flush: "post" });
onUnmounted(() => observer.disconnect());
</script>
<template>
  <div class="comparison" ref="screen">
    <div class="row wrap">
      <b>涨跌幅对比</b
      ><small
        >各股昨收为 0% ·
        {{ r.detail ? "最近 60 个交易秒" : "全天时间轴" }}</small
      >
      <template v-if="r.grid">
        <select v-model="r.settings.axis" aria-label="同屏坐标">
          <option value="auto">独立自适应</option>
          <option value="shared">统一涨跌幅</option>
          <option value="fixed">涨跌停参考范围</option>
        </select>
        <label style="color: var(--amber)"
          ><input type="checkbox" v-model="average" />均价</label
        >
        <button @click="fullscreen">切换全屏</button>
        <button @click="r.play()">
          {{ r.playing ? "暂停回放" : "继续回放" }}
        </button>

        <small
          >双击{{ zoom ? "还原" : "放大" }} · Shift 点击跳转</small
        > </template
      ><select v-else v-model="layout" aria-label="对比布局">
        <option value="auto">自动布局</option>
        <option value="split">上下分图</option>
        <option value="overlay">叠加对比</option>
      </select>
      <small v-if="!r.grid">点击跳转并暂停</small>
      <small v-if="showBoards">红 · 涨停　橙 · 炸板　紫 · 回封</small>
      <small v-if="pointerTime > until">可跳至 {{ clock(pointerTime) }}</small>
      <strong class="right">{{ clock(hoverTime) }}</strong>
    </div>
    <canvas
      ref="canvas"
      :style="{ height: chartHeight + 'px' }"
      aria-label="多股分时涨跌幅对比"
      @click="activate"
      @dblclick="enlarged = !enlarged"
      @pointermove="move"
      @pointerleave="cursor = undefined"
      @pointercancel="cursor = undefined"
    ></canvas>
    <div class="scroll">
      <table>
        <thead>
          <tr>
            <th>股票</th>
            <th>价格</th>
            <th>涨跌幅</th>
            <th>{{ r.detail ? "本秒" : "本分钟" }}成交(手)</th>
            <th class="up">B 买</th>
            <th class="down">S 卖</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="item in rows"
            :key="item.code"
            :data-code="item.code"
            :class="{ selected: item.code === r.code }"
            @click="r.select(item.code)"
          >
            <td>
              <button class="link">
                <span :style="{ background: item.stroke }"></span
                >{{ r.names[item.code] }}
              </button>
              <small>{{ item.code }}</small>
              <button v-if="!item.status" class="link" @click.stop="r.select(item.code); r.seek(hoverTime); r.ticks=true">逐笔</button>
            </td>
            <td v-if="item.status" colspan="5">{{ item.status }}</td>
            <template v-else>
              <td>{{ item.price?.toFixed(2) }}</td>
              <td :class="color(item.change!)">{{ pct(item.change!) }}</td>
              <td>{{ fmt(item.lots!) }}</td>
              <td class="up">{{ fmt(item.buy!) }}</td>
              <td class="down">{{ fmt(item.sell!) }}</td>
            </template>
          </tr>
        </tbody>
      </table>
    </div>
    <small
      >移动光标同步查看各股截至该时刻的成交。总量包含未分类成交，分钟数据的秒数为估算值。</small
    >
  </div>
</template>
<style scoped>
.comparison:fullscreen {
  background: white;
  padding: 16px;
  overflow: auto;
}
canvas {
  display: block;
  width: 100%;
  cursor: crosshair;
  touch-action: pan-y;
}
.comparison select {
  font-size: 13px;
  padding: 4px 6px;
}
.comparison .scroll {
  margin: 0 0 8px;
  max-height: 260px;
}
.comparison tr {
  cursor: pointer;
}
.link span {
  display: inline-block;
  width: 16px;
  height: 4px;
  margin: 0 6px 3px 0;
  border-radius: 4px;
}
.right {
  color: #245896;
}
</style>
