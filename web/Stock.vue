<script setup lang="ts">
import { ref, computed, watch, watchEffect, onBeforeUnmount } from "vue";
import BoardHistory from "./BoardHistory.vue";
import { kinds, type Kind, useReplay, clock, color, pct, fmt, tradeCount, chartInk } from "./replay";
import Daily from "./Daily.vue";
import { challenge, training, markers } from "./training";
const view = ref("分时");
watch(view, (v) => {
  if (v !== "分时") r.full = false;
});
import Comparison from "./Comparison.vue";
import render from "../intraday.js";
import { desk, currentGroup, star } from "./desk";
const showBoards = ref(true);
const r = useReplay(),
  host = ref<HTMLElement>(),
  query = ref(""),
  active = ref(0),
  open = ref(false),
  search = ref<HTMLInputElement>(),
  page = ref(0);
watch(() => r.grid, (grid) => {
  if (grid && view.value === "日K") view.value = "分时";
});
const affiliations=computed(()=>{
  const a=r.frame?.affiliation;
  return a && a.code===r.code && a.source===r.settings.source ? a.groups : undefined;
});
function pickSector(event:Event){
  const el=event.target as HTMLSelectElement;
  const [kind,...name]=el.value.split("|");
  if(kind) linkSector(kind as Kind,name.join("|"));
  el.value="";
}
function linkSector(kind:Kind,name:string){
  desk.hideMarket=false;
  r.wide=false;
  r.follow=false;
  r.section="板块排行";
  r.settings.kind=kind;
  if(r.settings.sector!==name) r.linkedSector=name;
  r.settings.sector=name;
}
const matches = computed(() => {
  const q = query.value.trim().toUpperCase();
  return q
    ? r.stocks.filter(
        ([c, n]) => c.startsWith(q) || n.toUpperCase().startsWith(q),
      )
    : [];
});
const drag = ref("");
function swap(c: string) {
  const list = [...r.selected],
    a = list.findIndex((x) => x.code === drag.value),
    b = list.findIndex((x) => x.code === c);
  if (a >= 0 && b >= 0) {
    [list[a], list[b]] = [list[b], list[a]];
    r.selected = list;
  }
  drag.value = "";
}
function pick(c: string) {
  open.value = false;
  query.value = "";
  r.select(c);
}
function move(d: number) {
  active.value = Math.max(
    0,
    Math.min(matches.value.length - 1, active.value + d),
  );
  document
    .getElementById("opt" + active.value)
    ?.scrollIntoView({ block: "nearest" });
}
watch(
  () => r.code,
  () => {
    page.value = 0;
    query.value = "";
  },
);
const visible = computed(() => {
  const data = r.tape;
  if (!data) return;
  const lo = r.full ? data.times.length : tradeCount(data.times, r.now);
  if (!lo) return;
  const prices = data.prices.slice(0, lo),
    volumes = data.volumes.slice(0, lo);
  const price = prices[lo - 1],
    close = data.close || prices[0],
    high = Math.max(...prices),
    low = Math.min(...prices);
  const limit = Math.max(
    /^(688|300|301|689)/.test(r.code)
      ? 0.2
      : /^(8|4|92)/.test(r.code)
        ? 0.3
        : 0.1,
    (Math.max(high - close, close - low) * 1.1) / close,
  );
  return {
    code: r.code,
    title: challenge.active ? "标的 A" :
      r.code +
      " " +
      r.names[r.code] +
      " · " +
      (r.full || r.now >= 54000 ? "收盘" : "现价"),
    prices,
    volumes,
    limit,
    close,
    price,
    high,
    low,
    change: 100 * (price / close - 1),
    times: data.times.slice(0, lo),
    boards: (data.boards ?? []).filter(([i]) => i < lo),
    sides: data.sides.slice(0, lo),
    lots: volumes.reduce((a, b) => a + b, 0),
    amount: volumes.reduce((a, b, i) => a + b * prices[i], 0) / 100,
  };
});
let dispose: (() => void) | undefined;
watchEffect(
  () => {
    dispose?.();
    if (!host.value || !visible.value) return;
    let shadow =
      host.value.shadowRoot || host.value.attachShadow({ mode: "open" });
    dispose = render({
      parentElement: shadow,
      data: { ...visible.value, detail: r.detail, seek: (at:number, detail=false) => {
          r.seek(at);
          if (detail) { page.value=0; r.ticks=true; }
        }, dark: desk.dark, compact: desk.compact,
        fills: markers(r.code,r.day,r.now),
        boards: showBoards.value ? visible.value.boards : [] },
    });
  },
  { flush: "post" },
);
onBeforeUnmount(() => dispose?.());
const header = ["时间", "价格", "成交量(手)", "买卖", "价格方向"];
function row(i: number) {
  const t = visible.value!;
  const delta = t.prices[i] - t.prices[i - 1];
  return [
    clock(t.times[i]),
    t.prices[i].toFixed(2),
    t.volumes[i],
    ["B", "S"][t.sides[i]] || "未分类",
    delta > 0 ? "↑" : delta < 0 ? "↓" : "—",
  ];
}
const pages = computed(() =>
  Math.ceil((visible.value?.times.length || 0) / 100),
);
watch(pages, (n) => (page.value = Math.max(0, Math.min(page.value, n - 1))));
const rows = computed(() =>
  visible.value?.times.slice(page.value * 100, page.value * 100 + 100)
    .map((_, i) => row(visible.value!.times.length - 1 - i - page.value * 100)),
);
function csv() {
  const t = visible.value!;
  const content = [
    header,
    ...t.times.map((_, i) => row(t.times.length - 1 - i)),
  ]
    .map((x) => x.join(","))
    .join("\r\n");
  const link = document.createElement("a");
  link.href = URL.createObjectURL(
    new Blob(["\ufeff", content], { type: "text/csv;charset=utf-8" }),
  );
  link.download =
    r.day +
    "_" +
    r.code +
    "_" +
    (r.full ? "全天" : clock(r.now).replaceAll(":", "")) +
    ".csv";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
</script>
<template>
  <section v-if="challenge.active" class="panel stock">
    <div v-if="visible" ref="host" style="min-height:438px"></div>
    <p v-else>等待可见成交…</p>
  </section>
  <section v-else class="panel stock">
    <div class="row wrap">
      <h2>个股分时</h2>
      <button
        :class="{ active: r.grid }"
        :aria-pressed="r.grid"
        @click="r.toggleGrid"
      >
        {{ r.grid ? "返回对比布局" : "多股同屏" }}
      </button>
      <button
        :class="{ active: r.comparing }"
        :aria-pressed="r.comparing"
        @click="
          r.toggleCompare();
          if (r.comparing) search?.focus();
        "
        title="对比模式下，搜索选股或点击榜单即可追加。退出后只保留当前股票。"
      >
        {{ r.comparing ? "退出对比" : "＋ 添加对比" }}
      </button>
      <div class="search">
        <input
          ref="search"
          type="search"
          v-model="query"
          :placeholder="
            r.comparing ? '搜索并添加对比股票' : '搜索名称或代码，如 东方、600'
          "
          @input="
            open = true;
            active = 0;
          "
          @focus="open = true"
          @blur="open = false"
          @keydown.down.prevent="move(1)"
          @keydown.up.prevent="move(-1)"
          @keydown.esc="open = false"
          @keydown.enter="
            !$event.isComposing &&
            open &&
            matches[active] &&
            pick(matches[active][0])
          "
        />
        <div v-if="open && query" class="results">
          <button
            v-for="([c, n], i) in matches"
            :id="'opt' + i"
            :key="c"
            :class="{ active: i === active }"
            @mousedown.prevent
            @click="pick(c)"
          >
            {{ n }}　{{ c }}
            {{
              r.comparing && r.selected.some((item) => item.code === c)
                ? " · 已添加"
                : ""
            }}</button
          ><small v-if="!matches.length">无匹配股票</small>
        </div>
      </div>
    </div>
    <div v-if="r.grid" class="row wrap">
      <button
        v-for="n in [2, 4, 6, 9]"
        :class="{ active: r.cells === n }"
        :disabled="n < r.pinned.length"
        @click="
          r.cells = n;
          if (r.selected.length > n) {
            const keep = [
              ...new Set([...r.pinned, ...r.selected.map((x) => x.code)]),
            ].slice(0, n);
            r.selected = r.selected.filter((x) => keep.includes(x.code));
            if (!keep.includes(r.code)) r.code = keep[0];
          }
        "
      >
        {{ n }} 股
      </button>
      <button
        :disabled="!r.candidates.length"
        @click="r.fillGrid()"
        title="保留固定股票，其余位置按排名替换"
      >
        载入{{ r.settings.sector || "当前榜单" }}前 {{ r.cells }}
      </button>
      <label><input type="checkbox" v-model="r.follow" />跟随排名</label>
      <button class="right" @click="r.wide = !r.wide">
        {{ r.wide ? (desk.hideRanks?"恢复布局":"显示榜单") : "展开同屏" }}
      </button>
    </div>
    <div v-if="r.comparing" class="row wrap">
      <small>{{
        r.grid
          ? "拖动标签换位，点 ☆ 固定个股，跟随排名时只替换未固定股票。"
          : "搜索或点击榜单添加股票，点击名称切换逐笔明细的对象。"
      }}</small>
      <div
        v-for="item in r.selected"
        :key="item.code"
        class="chip"
        :draggable="r.grid"
        @dragstart="drag = item.code"
        @dragover.prevent
        @drop.prevent="swap(item.code)"
        :class="{ current: r.code === item.code }"
      >
        <button
          v-if="r.grid"
          :aria-label="'固定' + r.names[item.code]"
          :aria-pressed="r.pinned.includes(item.code)"
          @click="
            r.pinned = r.pinned.includes(item.code)
              ? r.pinned.filter((c) => c !== item.code)
              : [...r.pinned, item.code]
          "
        >
          {{ r.pinned.includes(item.code) ? "★" : "☆" }}
        </button>
        <button @click="r.select(item.code)">
          <i :style="{ background: chartInk(item.stroke) }"></i>{{ r.names[item.code] }}
        </button>
        <button
          :aria-label="'移除' + r.names[item.code]"
          @click="r.remove(item.code)"
        >
          ×
        </button>
      </div>
    </div>
    <div class="row wrap" v-if="r.code">
      <b
        >{{ r.names[r.code] }} <small>{{ r.code }}</small></b
      >
      <button class="star" :class="{marked:currentGroup.codes.includes(r.code)}"
        :title="'自选分组 · '+currentGroup.name" :aria-pressed="currentGroup.codes.includes(r.code)"
        @click="star(r.code)">{{ currentGroup.codes.includes(r.code) ? '★ 已自选' : '☆ 加自选' }}</button>
      <select aria-label="关联板块" v-if="affiliations" :value="''"
        @change="pickSector($event)">
        <option value="">关联板块</option>
        <optgroup v-for="(label,k) in kinds" :key="k" :label="label">
          <option v-for="name in affiliations[k]" :key="name" :value="k+'|'+name">{{ name }}</option>
        </optgroup>
      </select>
      <button @click="r.play(34200)">从开盘播放</button
      ><label
        ><input
          type="checkbox"
            :disabled="r.playing || view !== '分时' || (training.enabled && training.blind)"
          v-model="r.full"
        />查看全天</label
      >
      <label><input type="checkbox" v-model="r.detail" />秒级放大</label>
      <label v-if="view !== '日K' && !r.ticks"><input type="checkbox" v-model="showBoards" />封板标记</label>
      <button class="right" @click="r.ticks = !r.ticks">
        {{
          r.ticks
            ? r.selected.length > 1
              ? "返回对比"
              : "返回分时图"
            : "逐笔交易"
        }}
      </button>
    </div>
    <BoardHistory v-if="r.code && !r.ticks" :key="r.day+r.code"/>
    <div v-if="r.code && !r.ticks" class="row wrap">
      <button
        v-for="v in ['分时', '日K', '上下联动', '左右联动']"
        :class="{ active: view === v }"
        @click="view = v"
      >
        {{ v }}
      </button>
    </div>
    <div :class="{ paired: view === '左右联动' && !r.ticks }">
      <Daily v-if="view !== '分时' && r.code && !r.ticks" />
      <div v-if="view !== '日K' || r.ticks || !r.code" style="min-width: 0">
        <div class="board-strip" v-if="!r.ticks && visible && showBoards && visible.boards.length">
          <small title="按成交价是否等于估算涨停价推断，不代表实际封单状态">触板推算</small>
          <button v-for="[i,label] in visible.boards" :key="i"
            :class="{ broken: label === '炸板', resealed: label === '回封' }"
            @click="r.seek(visible.times[i])">{{ label }} {{ clock(visible.times[i]) }}</button>
        </div>
        <Comparison :show-boards="showBoards"
          v-if="
            (r.selected.length > 1 || (r.grid && r.selected.length)) && !r.ticks
          "
        />
        <div class="empty" v-else-if="!visible">
          {{
            !r.code
              ? "点击榜单股票名称，或输入名称及代码查看分时图"
              : !r.tape
                ? "正在读取成交记录…"
                : "当前时刻暂无成交"
          }}
        </div>
        <template v-else>
          <template v-if="!r.ticks">
            <small>点击分时图跳转并暂停 · Shift + 点击查逐笔 · 悬停查看成交</small>
            <div ref="host" style="min-height: 438px"></div>
          </template>
          <template v-else>
            <div class="row">
              <small>{{ fmt(visible.times.length) }} 笔</small
              ><button @click="csv">导出 CSV</button>
              <button :disabled="!page" @click="page--">上一页</button
              >{{ page + 1 }} / {{ pages
              }}<button :disabled="page + 1 >= pages" @click="page++">
                下一页
              </button>
            </div>
            <div class="scroll">
              <table>
                <thead>
                  <tr>
                    <th v-for="v in header">{{ v }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="(x,i) in rows">
                    <td><button class="link" title="回到该秒分时" @click="r.seek(visible.times[visible.times.length-1-page*100-i]); r.ticks=false; view='分时'">{{ x[0] }}</button></td>
                    <td v-for="v in x.slice(1)">{{ v }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </template>
          <div class="row wrap summary">
            <span
              >{{ r.full || r.now >= 54000 ? "收盘价" : "最新价" }}
              <b :class="color(visible.change)"
                >{{ visible.price.toFixed(2) }}　{{ pct(visible.change) }}</b
              ></span
            >
            <span :class="{amber:r.tape?.close_source==='首笔估算'}" :title="r.tape?.close_source">{{ r.tape?.close_source==='首笔估算'?'昨收缺失 · 首笔估算':'昨收' }} {{ visible.close.toFixed(2) }}</span
            ><span>最高 {{ visible.high.toFixed(2) }}</span
            ><span>最低 {{ visible.low.toFixed(2) }}</span>
            <span>{{ fmt(visible.lots) }} 手</span
            ><span>约 {{ fmt(+visible.amount.toFixed(1)) }} 万元</span>
          </div>
          <small
            >B 主动买入 · S 主动卖出 ·
            灰色未分类　分钟数据的回放秒数为估算值</small
          >
        </template>
      </div>
    </div>
  </section>
</template>
<style scoped>
.paired {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}
@media (max-width: 1100px) {
  .paired {
    grid-template-columns: 1fr;
  }
}
.chip {
  display: flex;
  border: 1px solid #dce3ec;
  border-radius: 7px;
  overflow: hidden;
}
.chip.current {
  border-color: #6895cf;
  background: #eff6ff;
}
.chip button {
  padding: 4px 6px;
  border: 0;
  background: transparent;
  font-size: 13px;
}
.chip i {
  display: inline-block;
  padding: 0;
  width: 10px;
  height: 10px;
  border-radius: 50%;
  margin-right: 5px;
}
.search {
  min-width: 130px;
}
.stock > .row:first-child {
  flex-wrap: wrap;
}
</style>
