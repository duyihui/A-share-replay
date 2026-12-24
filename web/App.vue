<script setup lang="ts">
import { computed, ref, watch } from "vue";
import DailyLibrary from "./DailyLibrary.vue";
import Stock from "./Stock.vue";
import Market from "./Market.vue";
import Downloads from "./Downloads.vue";
import { useReplay, color, clock, fmt, pct, seconds } from "./replay";
import { useRanking } from "./sort";
import type { Quote } from "./replay";
const r = useReplay(),
  s = r.settings,
  library = ref(false),
  downloads = ref(false),
  config = ref(false);
const columns = {
  stock_name: "股票",
  price: "现价",
  pct_change: "涨跌幅",
  speed: "涨速",
  volume: "成交量(手)",
} as const;
const { sorted, toggle, reset, direction } = useRanking<Quote>(
  () => r.frame?.leaders ?? [],
  "pct_change",
);
watch(
  () => s.mode,
  (mode) => reset(mode === "speed" ? "speed" : "pct_change", mode === "loss"),
);
const metrics = [
  ["成交个股", "total_stocks", ""],
  ["上涨", "up_count", "up"],
  ["下跌", "down_count", "down"],
  ["平盘", "flat_count", ""],
  ["涨停", "limit_up_count", "up"],
  ["跌停", "limit_down_count", "down"],
];
watch(downloads, (v) => {
  if (v && r.playing) r.play();
  if (!v) r.refreshDates();
});
const marks = computed(() => [
  ...new Set(
    r.log.filter((row) => row[2].includes("停")).map((row) => seconds(row[0])),
  ),
]);
const previous = ref<Record<string, number>>({});
watch(
  () => r.frame,
  (next, old) => {
    previous.value =
      old && next && next.second > old.second
        ? Object.fromEntries(old.leaders.map((x, i) => [x.stock_code, i]))
        : {};
  },
);
function movement(c: string) {
  if (!Object.keys(previous.value).length) return "";
  if (!(c in previous.value)) return "新";
  const d =
    previous.value[c] -
    (r.frame?.leaders.findIndex((x) => x.stock_code === c) ?? 0);
  return d > 0 ? "↑" + d : d < 0 ? "↓" + -d : "";
}
async function resume() {
  const point = r.saved;
  if (!point) return;
  await r.chooseDay(point.day);
  r.seek(point.at);
  r.saved = undefined;
}
r.init();
</script>
<template>
  <header>
    <div class="row">
      <h1><i>▥</i> 复盘啦</h1>
      <button
        :class="{ chosen: !downloads && !library }"
        @click="
          downloads = false;
          library = false;
        "
      >
        历史复盘</button
      ><button
        :class="{ chosen: library }"
        @click="
          if (r.playing) r.play();
          downloads = false;
          library = true;
        "
      >
        独立日线</button
      ><button
        :class="{ chosen: downloads }"
        @click="
          library = false;
          downloads = true;
        "
      >
        数据下载
      </button>
      <small class="right">A 股 · 本地行情</small>
    </div>
  </header>
  <main>
    <p v-if="r.error" class="up">{{ r.error }}</p>
    <DailyLibrary v-if="library" />
    <Downloads v-else-if="downloads" />
    <template v-else>
      <section class="panel controls">
        <div class="row wrap">
          <select
            aria-label="交易日期"
            :value="r.day"
            @change="r.chooseDay(($event.target as HTMLSelectElement).value)"
          >
            <option v-for="d in r.dates.days">{{ d }}</option>
          </select>
          <strong class="clock">{{ clock(r.now) }}</strong>
          <button
            class="primary"
            :disabled="
              r.loading ||
              !r.stocks.length ||
              seconds(r.start) >= seconds(r.end)
            "
            @click="r.play()"
          >
            {{ r.playing ? "暂停" : "播放" }}
          </button>
          <button @click="r.seek(seconds(r.start))">重置</button>
          <input
            type="range"
            aria-label="复盘时间轴"
            list="events"
            :min="r.minimum"
            :max="seconds(r.end)"
            :value="r.now"
            @input="r.seek(+($event.target as HTMLInputElement).value)"
          />
          <datalist id="events">
            <option v-for="t in marks" :value="t" :key="t" />
          </datalist>
          <select v-model.number="r.speed" aria-label="倍速">
            <option v-for="v in [1, 5, 10, 30, 60, 120, 300, 600]" :value="v">
              {{ v }}×
            </option>
          </select>
          <button @click="config = !config">
            回放设置 {{ config ? "−" : "+" }}
          </button>
        </div>
        <div class="row wrap" v-if="config">
          <label>开始 <input type="time" step="1" v-model="r.start" /></label
          ><label>结束 <input type="time" step="1" v-model="r.end" /></label>
          <label
            >映射
            <select v-model="s.source" @change="s.sector = ''">
              <option value="iwencai">问财</option>
              <option value="eastmoney">东方财富</option>
            </select></label
          >
          <label
            >板块数量
            <input type="number" min="5" max="50" v-model.number="s.count"
          /></label>
          <label
            >异动窗口
            <input type="number" min="1" max="30" v-model.number="s.window" />
            分钟</label
          >
          <label
            >拉升阈值
            <input
              type="number"
              min="1"
              max="10"
              step="0.5"
              v-model.number="s.threshold"
            />
            %</label
          >
          <small class="up" v-if="seconds(r.start) >= seconds(r.end)"
            >结束时间须晚于开始时间</small
          >
        </div>
        <div class="row wrap">
          <label
            >遇到
            <select v-model="s.pause">
              <option value="">不自动暂停</option>
              <option
                v-for="item in [
                  '封涨停',
                  '炸涨停',
                  '封跌停',
                  '开跌停',
                  '快速拉升',
                  '快速下挫',
                ]"
              >
                {{ item }}
              </option>
            </select>
            <span v-if="s.pause"> 时暂停</span>
          </label>
          <details v-if="s.pause">
            <summary>组合暂停（另选 {{ s.extra_pause.length }} 项）</summary>
            <label
              v-for="item in [
                '封涨停',
                '炸涨停',
                '封跌停',
                '开跌停',
                '快速拉升',
                '快速下挫',
              ].filter((x) => x !== s.pause)"
              ><input type="checkbox" v-model="s.extra_pause" :value="item" />{{
                item
              }}</label
            >
          </details>
          <button
            v-if="r.saved && r.dates.days.includes(r.saved.day)"
            @click="resume"
          >
            恢复 {{ r.saved.day }} {{ clock(r.saved.at) }}
          </button>
          <small
            v-if="
              s.pause &&
              (!s.monitor ||
                (s.pause.includes('停')
                  ? !s.limits
                  : s.pause === '快速拉升'
                    ? !s.enableRise
                    : !s.enableFall))
            "
            class="up"
            >请先开启对应异动监控</small
          >
          <button v-if="r.stopped" class="link" @click="r.section = '异动监控'">
            已暂停 · {{ r.stopped }}
          </button>
          <button
            v-if="r.log.length"
            class="right link"
            @click="r.section = '异动监控'"
          >
            异动记录 {{ fmt(r.log.length) }} 条 ›
          </button>
        </div>
        <div class="metrics">
          <div v-for="[name, k, cls] in metrics">
            <small>{{ name }}</small><b :class="cls">{{
              r.frame ? fmt(r.frame.stats[k]) : "—"
            }}</b>
          </div>
        </div>
      </section>
      <p v-if="r.loading">正在加载 {{ r.day }} 行情…</p>
      <p v-else-if="!r.day">暂无本地行情，请先下载数据。</p>
      <div
        class="workspace"
        :style="r.wide ? { gridTemplateColumns: '1fr' } : {}"
      >
        <section v-show="!r.wide" class="panel ranking">
          <div class="row">
            <h2>个股排行</h2>
            <div class="right">
              <button
                v-for="(label, k) in {
                  gain: '涨幅榜',
                  loss: '跌幅榜',
                  speed: '涨速榜',
                }"
                :class="{ active: s.mode === k }"
                @click="s.mode = k"
              >
                {{ label }}
              </button>
            </div>
          </div>
          <div class="rank-tools row wrap">
            <select v-model="s.rank_count" aria-label="排行榜数量">
              <option v-for="n in [10, 20, 50, 100]" :value="n">
                前 {{ n }} 名
              </option>
            </select>
            <label class="right"
              >{{ s.window }}分钟涨速
              <select
                aria-label="5分钟涨速单位"
                v-model="s.speed_percent"
                :title="
                  s.speed_percent
                    ? '价格变化 ÷ 区间起点的价格'
                    : '价格变化 ÷ 昨收价'
                "
              >
                <option :value="false">百分点</option>
                <option :value="true">百分比 %</option>
              </select>
            </label>
          </div>
          <div class="scroll ranks">
            <table>
              <thead>
                <tr>
                  <th>#</th>
                  <th
                    v-for="(label, k) in columns"
                    :key="k"
                    :aria-sort="direction(k)"
                  >
                    <button class="sort" @click="toggle(k)">{{ label }}</button>
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="(x, i) in sorted"
                  :key="x.stock_code"
                  :class="{ selected: r.code === x.stock_code }"
                  @click="r.select(x.stock_code)"
                >
                  <td>
                    {{ i + 1 }}
                    <small
                      title="相对上次行情的原榜排名变化"
                      :class="
                        movement(x.stock_code).startsWith('↓') ? 'down' : 'up'
                      "
                      >{{ movement(x.stock_code) }}</small
                    >
                  </td>
                  <td>
                    <button class="link">{{ x.stock_name }}</button><small>{{
                      x.stock_code
                    }}</small>
                  </td>
                  <td>{{ x.price.toFixed(2) }}</td>
                  <td :class="color(x.pct_change)">{{ pct(x.pct_change) }}</td>
                  <td :class="color(x.speed)">
                    {{
                      r.frame?.speed_percent
                        ? pct(x.speed)
                        : (x.speed?.toFixed(2) ?? "—")
                    }}
                  </td>
                  <td>{{ fmt(x.volume) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
        <Stock />
      </div>
      <Market />
    </template>
  </main>
</template>
