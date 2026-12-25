<script setup lang="ts">
import { computed, ref, watch, onMounted, onUnmounted } from "vue";
import DailyLibrary from "./DailyLibrary.vue";
import GlobalFlow from "./GlobalFlow.vue";
import SectorFlow from "./SectorFlow.vue";
import Stock from "./Stock.vue";
import Market from "./Market.vue";
import Downloads from "./Downloads.vue";
import Watchlist from "./Watchlist.vue";
import Training from "./Training.vue";
import { training, challenge } from "./training";
import { desk, spaces, space, setSpace, fields, labels, visible, defaults, restore, saveLayout, backup,
  drag, star, currentGroup, storageError, type Column } from "./desk";
import { useReplay, color, clock, fmt, pct, seconds } from "./replay";
import { useHoverHold, useRanking } from "./sort";
const r = useReplay(),
  s = r.settings,
  library = ref(false),
  downloads = ref(false),
  config = ref(false);
const version=ref("");
onMounted(async()=>{
  try {
    const info=await fetch("/api/service");
    if(info.ok) version.value=(await info.json()).version;
  } catch { /* Older servers have no version endpoint. */ }
});
const address=location.host;
const customize = ref(false), focus = ref(false), saved = ref(false);
const side=computed(()=>desk.side && !desk.hideMarket && !r.wide);
const ranks=computed(()=>!desk.hideRanks && !r.wide);
const split=computed(()=>side.value || ranks.value);
function switchSpace(i:number,reset=false){
  setSpace(i,reset);
  r.wide=false;
  r.section=i===2?"异动监控":"板块排行";
  s.sector="";
}
function openEvents(){
  desk.hideMarket=false;
  r.section="异动监控";
  s.sector="";
}
if(space.value===2) r.section="异动监控";
const tableWidth = computed(() => visible.value.reduce((n,k) => n+desk.widths[k], 40));
function resize(e: PointerEvent, key?: Column) {
  const start = key ? desk.widths[key] : desk.split;
  const width = (e.currentTarget as HTMLElement).parentElement!.clientWidth;
  drag(e, delta => {
    if (key) desk.widths[key] = Math.min(300, Math.max(62, Math.round(start + delta)));
    else desk.split = Math.min(58,Math.max(26,Math.round(start + 100 * delta / width)));
  });
}
function fullscreenChanged() {
  if (!document.fullscreenElement) focus.value = false;
}
async function immersive() {
  if (focus.value) {
    focus.value = false;
    if (document.fullscreenElement) await document.exitFullscreen();
    return;
  }
  customize.value = config.value = false;
  focus.value = true;
  window.scrollTo(0,0);
  try { await document.documentElement.requestFullscreen(); }
  catch { /* Keep the distraction-free layout in embedded browsers. */ }
}
watch(desk, () => saved.value = false);
const { toggle, reset, direction } = useRanking(s.stockOrder);
const presets = [
  { label: "涨幅榜", key: "pct_change", ascending: false },
  { label: "跌幅榜", key: "pct_change", ascending: true },
  { label: "涨速榜", key: "speed", ascending: false },
] as const;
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
const { held, rows: leaders, hold, release } = useHoverHold(() => r.frame?.leaders ?? [], [
  () => r.playing, () => r.day, () => r.wide, () => s.stockOrder.key,
  () => s.stockOrder.ascending, () => s.rank_count, downloads, library,
]);
watch(
  () => r.frame,
  (next, old) => {
    previous.value =
      old && next && next.second > old.second &&
      next.ranking?.every((value, i) => value === old.ranking?.[i])
        ? Object.fromEntries(old.leaders.map((x, i) => [x.stock_code, i]))
        : {};
  },
);
const movements = computed(() => {
  const result = new Map<string,string>();
  const prior = previous.value;
  if (!held.value && Object.keys(prior).length) {
    leaders.value.forEach(({stock_code:c}, i) => {
      const d = prior[c] - i;
      result.set(c, !(c in prior) ? "新" : d > 0 ? "↑"+d : d < 0 ? "↓"+(-d) : "");
    });
  }
  return result;
});
function movement(c: string) {
  return movements.value.get(c) ?? "";
}
const speeds = [1, 5, 10, 30, 60, 120, 300, 600];
function shortcut(e: KeyboardEvent) {
  if (e.key === "Escape" && focus.value && !document.fullscreenElement) focus.value = false;
  if (challenge.busy || library.value || downloads.value || r.loading || !r.stocks.length ||
      r.full || r.ticks || seconds(r.start) >= seconds(r.end) ||
      e.defaultPrevented || e.isComposing || e.altKey || e.ctrlKey || e.metaKey ||
      (e.target instanceof HTMLElement &&
        (e.target.isContentEditable || e.target.closest("input,select,textarea,summary,[role=dialog]")))) return;
  if(!challenge.active && !e.repeat && /^Digit[1-4]$/.test(e.code) && !e.shiftKey){
    switchSpace(Number(e.code.slice(-1))-1);
  } else if (e.code === "Space") {
    if (e.target instanceof Element && e.target.closest("button,a")) return;
    if (!e.repeat) r.play();
  } else if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
    r.step((e.key === "ArrowRight" ? 1 : -1) * (e.shiftKey ? 60 : 10));
  } else if (e.key === "ArrowUp" || e.key === "ArrowDown") {
    const index = speeds.indexOf(r.speed) + (e.key === "ArrowUp" ? 1 : -1);
    r.speed = speeds[index] ?? r.speed;
  } else return;
  e.preventDefault();
}
onMounted(() => window.addEventListener("keydown", shortcut));
onUnmounted(() => window.removeEventListener("keydown", shortcut));
onMounted(() => document.addEventListener("fullscreenchange", fullscreenChanged));
onUnmounted(() => document.removeEventListener("fullscreenchange", fullscreenChanged));
async function blindNext(){
  if(!r.nextDay) return;
  challenge.busy=true;
  await r.chooseDay(r.nextDay,true);
  r.seek(34200);
  if(r.names[challenge.symbol]) await r.select(challenge.symbol);
  challenge.error=r.tape?"":"该日暂无该股行情";
  challenge.busy=false;
}
function reveal(){
  if(r.playing) r.play();
  challenge.active=false;
  training.auto=challenge.priorAuto;
  const c=challenge.symbol;
  if(c) alert([r.day,r.names[c],c].join(" · "));
}
r.init();
</script>
<template>
  <main v-if="challenge.active">
    <section class="panel controls">
      <div class="row wrap">
        <h2>随机盲盘 · 标的 A</h2><strong class="clock">{{ clock(r.now) }}</strong>
        <button class="primary" :disabled="!r.synced || challenge.busy" @click="r.play()">{{ r.playing?"暂停":"播放" }}</button>
        <select v-model="r.speed" aria-label="盲盘倍速"><option v-for="v in speeds" :value="v">{{ v }}×</option></select>
        <button :disabled="!r.synced || challenge.busy" @click="r.seek(54000)">到收盘</button>
        <button :disabled="challenge.busy || r.loading || r.playing || !r.nextDay || r.now!==54000" @click="blindNext">下一本地交易日</button>
        <button class="right" :disabled="challenge.busy || r.loading" @click="reveal">结束并揭晓</button>
      </div>
      <input type="range" aria-label="盲盘进度" min="34200" max="54000" :value="r.now" :disabled="challenge.busy || r.loading" @change="r.seek(Number(($event.target as HTMLInputElement).value))" />
      <small>独立账户 · 仅显示当前时刻前的成交 · 收盘后可跳到下一本地交易日，缺失日期会跳过。刷新将退出盲盘。</small>
      <p v-if="challenge.error || r.error">{{ challenge.error || "当前行情不可用，请结束后重试" }}</p>
    </section>
    <Training v-show="!challenge.busy" />
    <Stock v-if="!challenge.busy && !!challenge.symbol && r.now>=34200" />
  </main>
  <template v-else>
  <header v-show="!focus" class="app-header">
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
        :disabled="training.enabled && training.blind"
        @click="
          if (r.playing) r.play();
          downloads = false;
          library = true;
        "
      >
        独立日线</button
      ><button
        :class="{ chosen: downloads }"
        :disabled="training.enabled && training.blind"
        @click="
          library = false;
          downloads = true;
        "
      >
        数据下载
      </button>
      <div class="right row tools">
        <button :aria-pressed="desk.dark" @click="desk.dark=!desk.dark">{{ desk.dark ? "浅色模式" : "深色模式" }}</button>
        <template v-if="!library && !downloads">
          <button :class="{chosen:desk.showList}" @click="desk.showList=!desk.showList">★ 自选 {{ currentGroup.codes.length }}</button>
          <button :class="{chosen:customize}" @click="customize=!customize">布局设置</button>
          <button @click="immersive">全屏复盘</button>
        </template>
      </div>
    </div>
  </header>
  <main :class="{immersive:focus}">
    <p class="up" v-if="storageError">{{ storageError }}</p>
    <p v-if="r.error" class="up">{{ r.error }}</p>
    <DailyLibrary v-if="library" />
    <Downloads v-else-if="downloads" />
    <template v-else>
      <section v-if="customize" class="panel custom">
        <div class="row wrap">
          <h2>布局设置</h2>
          <small>服务 {{ address }} · {{ version || "未识别版本，请使用新版启动器" }}</small>
          <label><input type="checkbox" v-model="desk.compact" />紧凑模式</label>
          <button class="right" @click="saveLayout(); saved=true">{{ saved ? "已保存" : "保存布局" }}</button>
          <button :disabled="!backup" @click="backup && restore(backup)">恢复已存布局</button>
          <button @click="switchSpace(space,true)">默认布局</button>
          <button @click="customize=false">完成</button>
        </div>
        <div class="row wrap">
          <b>榜单字段</b>
          <label v-for="k in fields" :key="k">
            <input type="checkbox" :checked="visible.includes(k)" :disabled="k==='stock_name'"
              @change="desk.hidden = visible.includes(k) ? [...desk.hidden,k] : desk.hidden.filter(x=>x!==k)" />
            {{ labels[k] }}
          </label>
          <small>拖动表头右边缘调整列宽，拖动面板分隔线调整比例。双击还原。</small>
        </div>
        <small>当前设置自动保存在本浏览器。保存布局可额外保留一份快照，恢复时不影响自选股。</small>
      </section>
      <section class="panel controls">
        <div class="row wrap">
          <select aria-label="工作区" title="数字键 1–4 切换工作区" :value="space" @change="switchSpace(Number(($event.target as HTMLSelectElement).value))">
            <option v-for="(label,i) in spaces" :key="label" :value="i">{{ label }}</option>
          </select>
          <select
            aria-label="交易日期"
            :value="r.day"
            @change="r.chooseDay(($event.target as HTMLSelectElement).value)"
          >
            <option v-for="d in r.dates.days">{{ d }}</option>
          </select>
          <strong class="clock">{{ r.now ? clock(r.preview ?? r.now) : "--:--:--" }}</strong>
          <small v-if="r.preview != null">松开跳转</small>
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
          <button :class="{chosen:training.enabled}" :aria-pressed="training.enabled"
            @click="training.enabled=!training.enabled; r.full=false">模拟训练</button>
          <small v-if="r.restored === r.now && !r.playing">已续播</small>
          <input
            type="range"
            aria-label="复盘时间轴"
            list="events"
            :min="r.minimum"
            :max="seconds(r.end)"
            :disabled="r.loading || !r.stocks.length"
            :value="r.preview ?? r.now"
            @input="r.scrub(+($event.target as HTMLInputElement).value)"
            @change="r.seek(+($event.target as HTMLInputElement).value)"
            @pointercancel="r.seek(r.now)"
            @blur="r.preview != null && r.seek(r.preview)"
          />
          <datalist id="events">
            <option v-for="t in marks" :value="t" :key="t" />
          </datalist>
          <select v-model.number="r.speed" aria-label="倍速">
            <option v-for="v in speeds" :value="v">
              {{ v }}×
            </option>
          </select>
          <button @click="config = !config">
            回放设置 {{ config ? "−" : "+" }}
          </button>
          <button v-if="focus" @click="immersive">退出全屏</button>
        </div>
        <div class="row wrap" v-if="config">
          <small>数字 1–4 切换工作区 · 空格 播放/暂停 · ← → 跳转 10 秒 · Shift + ← → 跳转 1 分钟 · ↑ ↓ 调整倍速</small>
          <label>开始 <input type="time" step="1" v-model="r.start" /></label
          ><label>结束 <input type="time" step="1" v-model="r.end" /></label>
          <label
            >映射
            <select v-model="s.source" @change="s.sector = ''">
              <option value="checked">问财（行业路径核对）</option>
              <option value="iwencai">问财（原始）</option>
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
          <label><input type="checkbox" v-model="r.restoreDaily" />按交易日恢复进度</label>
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
          <button v-if="r.stopped" class="link" @click="openEvents">
            已暂停 · {{ r.stopped }}
          </button>
          <button
            v-if="r.log.length"
            class="right link"
            @click="openEvents"
          >
            异动记录 {{ fmt(r.log.length) }} 条 ›
          </button>
        </div>
        <div class="row wrap pane-tools">
          <small>面板</small>
          <button :aria-pressed="ranks" :class="{chosen:ranks}" @click="desk.hideRanks=ranks; r.wide=false">排行</button>
          <button :aria-pressed="desk.showFlow" :class="{chosen:desk.showFlow}" @click="desk.showFlow=!desk.showFlow">{{desk.showFlow?"板块资金流":"＋ 板块资金流"}}</button>
          <button :aria-pressed="desk.showOverview" :class="{chosen:desk.showOverview}" @click="desk.showOverview=!desk.showOverview">{{desk.showOverview?"全局资金流":"＋ 全局资金流"}}</button>
          <button :aria-pressed="!desk.hideMarket" :class="{chosen:!desk.hideMarket}" @click="desk.hideMarket=!desk.hideMarket">市场分析</button>
          <button :aria-pressed="!desk.hideStats" :class="{chosen:!desk.hideStats}" @click="desk.hideStats=!desk.hideStats">市场概览</button>
          <button v-if="!desk.hideMarket" :aria-pressed="side" @click="desk.side=!side; r.wide=false">{{ side?"分析移到底部":"分析移到左侧" }}</button>
          <small class="right">数字 1–4 切换工作区 · 自动记忆布局</small>
        </div>
        <div class="metrics" v-show="!desk.hideStats">
          <div v-for="[name, k, cls] in metrics">
            <small>{{ name }}</small><b :class="cls">{{
              r.frame ? fmt(r.frame.stats[k]) : "—"
            }}</b>
          </div>
        </div>
      </section>
      <Training v-if="training.enabled" />
      <GlobalFlow v-if="desk.showOverview && r.day" :key="r.day"/>
      <SectorFlow v-if="desk.showFlow && r.day" :key="r.day"/>
      <Watchlist v-if="desk.showList" />
      <p v-if="r.loading">正在加载 {{ r.day }} 行情…</p>
      <p v-else-if="!r.day">暂无本地行情，请先下载数据。</p>
      <div
        class="workspace"
        :class="{side, single:!split}" :style="{ '--split':desk.split+'%' }"
      >
        <section v-show="ranks" class="panel ranking">
          <div class="row">
            <h2>个股排行</h2>
            <small v-if="held" class="held-label">已固定 {{ clock(held.at) }} · 移开鼠标恢复</small>
            <div class="right">
              <button
                v-for="{ label, key, ascending } in presets"
                :class="{ active: s.stockOrder.key === key && s.stockOrder.ascending === ascending }"
                @click="reset(key, ascending)"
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
            <table :style="{width:tableWidth+'px', minWidth:'100%', tableLayout:'fixed'}">
              <colgroup>
                <col style="width:40px" />
                <col v-for="k in visible" :key="k" :style="{width:desk.widths[k]+'px'}" />
              </colgroup>
              <thead>
                <tr>
                  <th>#</th>
                  <th
                    v-for="k in visible"
                    :key="k"
                    :aria-sort="direction(k)"
                  >
                    <button class="sort" @click="toggle(k)">{{ labels[k] }}</button>
                    <span class="column-grip" :title="'调整'+labels[k]+'列宽'"
                      @pointerdown.prevent="resize($event,k)" @dblclick="desk.widths[k]=defaults().widths[k]"></span>
                  </th>
                </tr>
              </thead>
              <tbody @pointerenter="hold($event, r.playing, r.now)" @pointerleave="release" @pointercancel="release">
                <tr
                  v-for="(x, i) in leaders"
                  :key="x.stock_code"
                  :class="{ selected: r.code === x.stock_code }"
                  @click="r.select(x.stock_code)"
                >
                  <td>
                    {{ i + 1 }}
                    <small
                      title="相对上一帧的同榜排名变化"
                      :class="
                        movement(x.stock_code).startsWith('↓') ? 'down' : 'up'
                      "
                      >{{ movement(x.stock_code) }}</small
                    >
                  </td>
                  <td :title="x.stock_name">
                    <button class="star" :class="{marked:currentGroup.codes.includes(x.stock_code)}"
                      :aria-label="'自选 '+x.stock_code" :aria-pressed="currentGroup.codes.includes(x.stock_code)"
                      @click.stop="star(x.stock_code)">{{ currentGroup.codes.includes(x.stock_code) ? '★' : '☆' }}</button>
                    <button class="link">{{ x.stock_name }}</button><small>{{
                      x.stock_code
                    }}</small>
                  </td>
                  <td v-if="visible.includes('price')">{{ x.price.toFixed(2) }}</td>
                  <td v-if="visible.includes('pct_change')" :class="color(x.pct_change)">{{ pct(x.pct_change) }}</td>
                  <td v-if="visible.includes('speed')" :class="color(x.speed)">
                    {{
                      r.frame?.speed_percent
                        ? pct(x.speed)
                        : (x.speed?.toFixed(2) ?? "—")
                    }}
                  </td>
                  <td v-if="visible.includes('volume')">{{ fmt(x.volume) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
        <div v-if="split" class="divider" role="separator" tabindex="0" aria-orientation="vertical"
          :aria-label="side?'调整分析宽度':'调整榜单宽度'" :aria-valuenow="desk.split" aria-valuemin="26" aria-valuemax="58"
          @pointerdown.prevent="resize($event)" @dblclick="desk.split=34"
          @keydown.left.prevent.stop="desk.split=Math.max(26,desk.split-1)"
          @keydown.right.prevent.stop="desk.split=Math.min(58,desk.split+1)"></div>
        <Stock />
        <Market v-show="!desk.hideMarket" />
      </div>
    </template>
  </main>
  </template>
</template>
