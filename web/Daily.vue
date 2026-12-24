<script setup lang="ts">
import { computed, ref, shallowRef, watch } from "vue";
import { api, useReplay, tradeCount, clock, fmt } from "./replay";
import { desk } from "./desk";
const r = useReplay();
const props = defineProps<{ code?: string; name?: string; before?: string }>();
type Bar = [
  string,
  number,
  number,
  number,
  number,
  number,
  number | null,
  string,
  (number | null)?,
  (number | null)?,
  (number | null)?,
  (number | null)?,
];
const source = shallowRef<Record<string, Bar[]>>({});
const dates = shallowRef<string[]>([]);
const count = ref(65),
  offset = ref(0),
  hover = ref(-1),
  error = ref(""),
  loading = ref(false);
const codes = computed(() =>
  props.code ? [props.code] : r.selected.slice(0, 9).map((x) => x.code),
);
const periods = [5, 10, 20, 30, 60],
  colors = computed(() => desk.dark ? ["#78b6ff","#ffbd67","#d4a1ff","#53daba","#afc0d7"]
    : ["#166ad0", "#c57b00", "#9051c6", "#008675", "#586a80"]);
const enabled = ref([5, 10, 20]);
const revision = ref(0),
  syncing = ref(false),
  notice = ref("");
async function fill() {
  const targets = [...codes.value],
    end = new Date(r.day);
  end.setUTCDate(end.getUTCDate() - 1);
  const start = new Date(end);
  start.setUTCFullYear(start.getUTCFullYear() - 1);
  syncing.value = true;
  try {
    let job = await api("daily/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        start: start.toISOString().slice(0, 10),
        end: end.toISOString().slice(0, 10),
        codes: targets,
        mode: "range",
      }),
    });
    while (job.busy) {
      await new Promise((res) => setTimeout(res, 1200));
      job = await api("daily/status");
    }
    notice.value =
      job.message +
      " · 写入 " +
      job.written +
      " 条，未获取 " +
      job.failed +
      " 项";
    revision.value++;
  } catch (e) {
    notice.value = String(e);
  } finally {
    syncing.value = false;
  }
}
let version = 0;
watch(
  () =>
    [codes.value.join(","), props.before || r.day, revision.value].join("|"),
  async () => {
    const id = ++version;
    offset.value = 0;
    hover.value = -1;
    source.value = {};
    dates.value = [];
    error.value = "";
    if (!codes.value.length) return;
    loading.value = true;
    try {
      const data = await api(
        "daily/bars?before=" +
          (props.before || r.day) +
          "&codes=" +
          codes.value.join(","),
      );
      if (version === id) {
        source.value = data.rows;
        dates.value = data.calendar;
      }
    } catch (e) {
      if (version === id) error.value = String(e);
    } finally {
      if (version === id) loading.value = false;
    }
  },
  { immediate: true },
);
const timeline = computed(() =>
  props.code ? dates.value : [...dates.value, r.day],
);
const maxOffset = computed(() =>
  Math.max(0, timeline.value.length - count.value),
);
const windowDays = computed(() => {
  const end = timeline.value.length - offset.value;
  return timeline.value.slice(Math.max(0, end - count.value), end);
});
const day = computed(
  () => windowDays.value[hover.value] || windowDays.value.at(-1),
);
const multi = computed(() => codes.value.length > 1);
const width = computed(() => (multi.value ? 440 : 800));
const height = computed(() => (multi.value ? 210 : 318));
const step = computed(() => (width.value - 65) / count.value);
const x = (i: number) =>
  width.value - 8 - (windowDays.value.length - i - 0.5) * step.value;
const history = computed(() =>
  Object.fromEntries(
    codes.value.map((c) => [
      c,
      new Map((source.value[c] || []).map((b) => [b[0], b])),
    ]),
  ),
);
function live(c: string): Bar | undefined {
  const t = r.selected.find((x) => x.code === c)?.tape;
  if (!t) return;
  const n = tradeCount(t.times, r.now);
  if (!n) return;
  let high = 0,
    low = Infinity,
    vol = 0,
    amount = 0;
  for (let i = 0; i < n; i++) {
    let p = t.prices[i];
    high = Math.max(high, p);
    low = Math.min(low, p);
    vol += t.volumes[i];
    amount += p * t.volumes[i] * 100;
  }
  return [
    r.day,
    t.prices[0],
    high,
    low,
    t.prices[n - 1],
    vol,
    amount,
    "回放",
    t.close,
  ];
}
const panels = computed(() =>
  codes.value.map((c) => {
    const current = props.code ? undefined : live(c);
    const get = (d: string) =>
      d === current?.[0] ? current : history.value[c]?.get(d);
    const bars = windowDays.value.map(get);
    const start = timeline.value.length - offset.value - bars.length;
    const mas = periods.map((n) =>
      bars.map((b, i) => {
        if (!b || start + i < n - 1 || !enabled.value.includes(n)) return null;
        let sum = 0;
        for (let j = 0; j < n; j++) {
          const d = timeline.value[start + i - j],
            v = get(d);
          if (
            !v ||
            (j &&
              Date.parse(timeline.value[start + i - j + 1]) - Date.parse(d) >
                864000000)
          )
            return null;
          sum += v[4];
        }
        return sum / n;
      }),
    );
    const actual = bars.filter((v): v is Bar => !!v);
    const values = mas.flat().filter((v): v is number => v !== null);
    const hi = Math.max(...actual.map((b) => b[2]), ...values),
      lo = Math.min(...actual.map((b) => b[3]), ...values);
    const pad = Math.max(0.025, (hi - lo) * 0.07),
      top = hi + pad,
      bottom = lo - pad;
    const h = height.value - 88;
    const y = (p: number) => 12 + ((top - p) / (top - bottom)) * h;
    const peak = Math.max(1, ...actual.map((b) => b[5]));
    const paths = mas.map((line) =>
      line
        .map((v, i) =>
          v === null
            ? ""
            : (i && line[i - 1] != null ? "L" : "M") + x(i) + "," + y(v),
        )
        .join(""),
    );
    return { c, bars, actual, top, bottom, y, peak, paths, mas, h };
  }),
);
const idx = computed(() =>
  hover.value < 0 ? windowDays.value.length - 1 : hover.value,
);
function zoom(by: number) {
  count.value = Math.max(12, Math.min(220, count.value + by));
  offset.value = Math.min(offset.value, maxOffset.value);
  hover.value = -1;
}
let drag: { x: number; offset: number } | undefined;
const pointer = ref({ code: "", x: 0, y: 0 });
const tip = computed(() => {
  const { code, x, y } = pointer.value;
  if (hover.value < 0 || loading.value) return;
  const b = panels.value.find((p) => p.c === code)?.bars[hover.value];
  if (!b) return;
  const prevDay =
    timeline.value[
      timeline.value.length -
        offset.value -
        windowDays.value.length +
        hover.value -
        1
    ];
  const prior =
    prevDay && Date.parse(b[0]) - Date.parse(prevDay) <= 10 * 86400000
      ? history.value[code]?.get(prevDay)?.[4]
      : undefined;
  const refPrice = b[8] || prior;
  const delta =
    b[10] ?? (refPrice ? Math.round((b[4] - refPrice) * 100) / 100 : null);
  const change =
    b[11] ?? (delta != null && refPrice ? (delta / refPrice) * 100 : null);
  const signed = (v: number | null, suffix = "") =>
    v == null ? "—" : (v > 0 ? "+" : "") + v.toFixed(2) + suffix;
  const rows = [
    ["时间", b[0] + (b[7] === "回放" ? " " + clock(r.now) : "")],
    ["开盘", b[1].toFixed(2)],
    ["收盘", b[4].toFixed(2)],
    ["最高", b[2].toFixed(2)],
    ["最低", b[3].toFixed(2)],
    ["涨跌额", signed(delta)],
    ["涨跌幅", signed(change, "%")],
    ["成交量", fmt(b[5]) + " 手"],
    [
      "成交额",
      b[6] == null
        ? "—"
        : b[6].toLocaleString("zh-CN", { maximumFractionDigits: 2 }) + " 元",
    ],
    ["换手率", b[9] == null ? "—" : b[9].toFixed(2) + "%"],
  ];
  return {
    rows,
    code,
    name: props.name || r.names[code],
    origin: b[7],
    tone: delta == null || !delta ? "" : delta > 0 ? "up" : "down",
    style: {
      left: Math.max(5, x + 278 > innerWidth ? x - 274 : x + 14) + "px",
      top: Math.max(5, Math.min(innerHeight - 324, y - 64)) + "px",
    },
  };
});
function move(e: PointerEvent, code: string) {
  pointer.value = { code, x: e.clientX, y: e.clientY };
  const el = e.currentTarget as SVGElement,
    box = el.getBoundingClientRect(),
    unit = box.width / width.value;
  if (drag) {
    offset.value = Math.min(
      maxOffset.value,
      Math.max(
        0,
        drag.offset + Math.round((e.clientX - drag.x) / unit / step.value),
      ),
    );
    hover.value = -1;
    return;
  }
  hover.value = Math.min(
    windowDays.value.length - 1,
    Math.max(
      0,
      Math.round(((e.clientX - box.left) / unit - x(0)) / step.value),
    ),
  );
}
function down(e: PointerEvent) {
  hover.value = -1;
  drag = { x: e.clientX, offset: offset.value };
  (e.currentTarget as SVGElement).setPointerCapture(e.pointerId);
}
</script>
<template>
  <Teleport to="body">
    <aside v-if="tip" class="daily-tip" role="tooltip" :style="tip.style">
      <header>
        <b>{{ tip.name }} · {{ tip.code }}</b
        ><span>{{ tip.origin }}</span>
      </header>
      <div v-for="([label, value], i) in tip.rows" :key="label">
        <span>{{ label }}</span
        ><strong :class="i === 5 || i === 6 ? tip.tone : ''">{{
          value
        }}</strong>
      </div>
    </aside>
  </Teleport>
  <div class="daily">
    <div class="row wrap">
      <b>日K · 不复权</b
      ><small
        >{{ props.code ? "历史收盘" : clock(r.now) + " 动态" }}　{{
          day
        }}</small
      >
      <label v-for="(n, i) in periods" :style="{ color: colors[i] }"
        ><input type="checkbox" :value="n" v-model="enabled" />MA{{ n }}</label
      >
      <button @click="zoom(-12)">放大</button
      ><button @click="zoom(12)">缩小</button
      ><button
        @click="
          offset = 0;
          hover = -1;
        "
      >
        最新
      </button>
    </div>
    <div v-if="!props.code" class="row wrap">
      <button @click="fill" :disabled="syncing || !codes.length">
        {{ syncing ? "下载中…" : "补齐所选股票近一年日线" }}
      </button>
      <small>{{ notice || "多源不复权 · 截止复盘日前一天" }}</small>
    </div>
    <p v-if="error" class="up">{{ error }}</p>
    <p v-else-if="loading">正在读取日线…</p>
    <div
      v-else
      class="charts"
      :style="{
        gridTemplateColumns:
          'repeat(' +
          (multi ? (codes.length <= 4 ? 2 : 3) : 1) +
          ',minmax(0,1fr))',
      }"
    >
      <div
        class="tile"
        v-for="p in panels"
        :key="p.c"
        :class="{ chosen: r.code === p.c }"
        @click="!props.code && r.select(p.c)"
      >
        <div class="row wrap">
          <b>{{ props.name || r.names[p.c] }} {{ p.c }}</b>
          <template v-if="p.bars[idx]"
            ><span :class="p.bars[idx]![4] >= p.bars[idx]![1] ? 'up' : 'down'"
              >收 {{ p.bars[idx]![4].toFixed(2) }}</span
            >
            <small
              >开 {{ p.bars[idx]![1].toFixed(2) }}　高
              {{ p.bars[idx]![2].toFixed(2) }}　低
              {{ p.bars[idx]![3].toFixed(2) }}　{{
                fmt(p.bars[idx]![5])
              }}
              手</small
            ></template
          >
          <small v-else>该日暂无成交数据</small>
        </div>
        <svg
          v-if="p.actual.length"
          :viewBox="'0 0 ' + width + ' ' + height"
          @wheel.prevent="zoom($event.deltaY > 0 ? 8 : -8)"
          @pointerdown="down"
          @pointermove="move($event, p.c)"
          @pointerup="drag = undefined"
          @pointercancel="drag = undefined"
          @pointerleave="hover = -1"
        >
          <g v-for="i in [0, 1, 2, 3, 4]">
            <path
              :d="'M55 ' + (12 + (p.h * i) / 4) + 'H' + width"
              stroke="#e6edf4"
            />
            <text x="52" text-anchor="end" :y="16 + (p.h * i) / 4">
              {{ (p.top - ((p.top - p.bottom) * i) / 4).toFixed(2) }}
            </text>
          </g>
          <template v-for="(b, i) in p.bars">
            <g
              v-if="b"
              :style="{ color: b[4] >= b[1] ? 'var(--red)' : 'var(--green)' }"
            >
              <line
                :x1="x(i)"
                :x2="x(i)"
                :y1="p.y(b[2])"
                :y2="p.y(b[3])"
                stroke="currentColor"
              />
              <rect
                :x="x(i) - step * 0.34"
                :width="step * 0.68"
                :y="p.y(Math.max(b[1], b[4]))"
                :height="Math.max(1, Math.abs(p.y(b[1]) - p.y(b[4])))"
                fill="currentColor"
              />
              <rect
                :x="x(i) - step * 0.34"
                :width="step * 0.68"
                :y="height - 24 - (41 * b[5]) / p.peak"
                :height="(41 * b[5]) / p.peak"
                fill="currentColor"
                opacity=".65"
              />
            </g>
          </template>
          <path
            v-for="(line, i) in p.paths"
            :d="line"
            :stroke="colors[i]"
            stroke-width="1.35"
            fill="none"
          />
          <text x="52" text-anchor="end" :y="height - 31">成交量</text>
          <text x="56" :y="height - 6">{{ windowDays[0] }}</text>
          <text :x="width - 8" text-anchor="end" :y="height - 6">
            {{ windowDays.at(-1) }}
          </text>
          <g v-if="hover >= 0" stroke="#65748b" stroke-dasharray="4 3">
            <line :x1="x(idx)" :x2="x(idx)" y1="6" :y2="height - 20" />
            <line
              v-if="p.bars[idx]"
              x1="55"
              :x2="width"
              :y1="p.y(p.bars[idx]![4])"
              :y2="p.y(p.bars[idx]![4])"
            />
          </g>
        </svg>
        <p v-else>此区间暂无日线</p>
        <small v-if="p.actual.length < p.bars.length"
          >区间有缺口 · 已有 {{ p.actual.length }} /
          {{ p.bars.length }} 日</small
        >
        <span v-for="(n, i) in periods" :style="{ color: colors[i] }"
          ><small v-if="p.mas[i][idx] != null"
            >　MA{{ n }} {{ p.mas[i][idx]?.toFixed(2) }}</small
          ></span
        >
      </div>
    </div>
    <small
      >滚轮缩放 · 拖动平移 · 按库内日期对齐，缺值断线。{{
        props.code ? "" : "今日K线仅累计至回放时刻。"
      }}</small
    >
  </div>
</template>
<style scoped>
.daily-tip {
  position: fixed;
  pointer-events: none;
  z-index: 10000;
  width: min(260px, 96vw);
  background: #fff;
  border: 1px solid #c6d3e2;
  box-shadow: 0 6px 24px #14253f26;
  border-radius: 9px;
  overflow: hidden;
  font:
    13px/26px "Microsoft YaHei UI",
    sans-serif;
  font-variant-numeric: tabular-nums;
  padding-bottom: 7px;
}
.daily-tip header,
.daily-tip > div {
  display: flex;
  justify-content: space-between;
  padding: 0 13px;
}
.daily-tip header {
  line-height: 36px;
  margin: 0 0 6px;
  background: #1c344f;
  color: white;
}
.daily-tip > div span {
  color: #63758a;
}
.daily-tip > div:nth-child(7),
.daily-tip > div:nth-child(9) {
  border-top: 1px solid #e8edf3;
}

.daily {
  min-width: 0;
  container-type: inline-size;
}
.charts {
  display: grid;
  gap: 8px;
  margin: 10px 0;
}
.tile {
  background: white;
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 9px;
  min-width: 0;
}
.chosen {
  border-color: #7ba6e1;
}
svg {
  cursor: crosshair;
  width: 100%;
  display: block;
  touch-action: none;
  user-select: none;
}
text {
  font: 12px system-ui;
  fill: #65748b;
}
.tile small {
  font-size: 12px;
}
span small {
  color: inherit;
}
@container (max-width:720px) {
  .charts {
    grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
  }
  .tile:only-child {
    grid-column: 1/-1;
  }
}
@container (max-width:480px) {
  .charts {
    grid-template-columns: 1fr !important;
  }
}
</style>
