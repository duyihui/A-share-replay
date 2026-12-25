<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useReplay, pct, color, fmt, kinds, seconds, clock } from "./replay";
import { useHoverHold, useRanking } from "./sort";
import SectorFocus from "./SectorFocus.vue";
import Research from "./Research.vue";
import Timeline from "./Timeline.vue";
import MarketCycle from "./MarketCycle.vue";
import CrossDay from "./CrossDay.vue";
import Effects from "./Effects.vue";
import Mainline from "./Mainline.vue";
import Activity from "./Activity.vue";
import Rotation from "./Rotation.vue";
import Sentiment from "./Sentiment.vue";
const r = useReplay(),
  s = r.settings;
const page = ref(0);
const lead = ref(0);
const kind = ref(""),
  search = ref(""),
  only = ref(false);
const compact = ref(false), boardsOnly = ref(false);
const filtered = computed(() =>
  r.log.filter(
    (x) =>
      (!boardsOnly.value || x[2].includes("停")) &&
      (!kind.value || x[2] === kind.value) &&
      (!only.value || r.selected.some((v) => v.code === x[1])) &&
      (x[1] + r.names[x[1]]).includes(search.value.trim()),
  ),
);
// Rows arrive newest first. Keep every board transition, even within one second.
const records = computed(() => {
  if (!compact.value) return filtered.value;
  const last = new Map<string, {at:number; row:string[]}>();
  const result:string[][] = [];
  for (const x of filtered.value) {
    if (!["快速拉升","快速下挫"].includes(x[2])) {
      result.push(x);
      continue;
    }
    const key = x[1]+x[2], at = seconds(x[0]), prev = last.get(key);
    if (prev && prev.at - at < 60) {
      prev.row[4] = String(Number(prev.row[4])+1);
    } else {
      const row = [...x.slice(0,4),"1"];
      last.set(key,{at,row});
      result.push(row);
    }
  }
  return result;
});
watch([kind, search, only, compact, boardsOnly], () => (page.value = 0));
watch(
  () => records.value.length,
  (n) => {
    page.value = Math.min(page.value, Math.max(0, Math.ceil(n / 100) - 1));
  },
);
const mood = computed(() => r.frame?.mood);
const strong = ref(false);
const momentumRows = computed(() => {
  const list = r.frame?.momentum ?? [];
  return strong.value ? list.filter(g=>g.count>=3).sort((a,b)=>b.strength-a.strength || b.count-a.count) : list;
});
const prior = ref(new Map<string,number>());
watch([momentumRows,()=>r.frame?.second], ([,at], [old,before]) => {
  prior.value = at != null && before != null && at > before
    ? new Map(old.map((g,i)=>[g.name,i])) : new Map();
});
watch([strong,()=>s.kind,()=>s.source,()=>s.window,()=>s.threshold,()=>r.day,()=>r.section],
  ()=>{ prior.value.clear(); },{flush:"post"});
function rankMove(name:string,i:number) {
  const old = prior.value.get(name);
  return old == null || i === old ? "" : old > i ? "↑"+(old-i) : "↓"+(i-old);
}
const sort = ref("涨幅降序");
const { held, rows, hold, release } = useHoverHold(() => r.frame, [
  () => r.day, () => r.playing, () => r.section, () => s.kind, () => s.source,
  () => s.sector, () => s.sectorOrder.key, () => s.sectorOrder.ascending, () => s.count, sort,
]);
const members = computed(() =>
  [...(rows.value?.sector === s.sector ? rows.value.members : [])].sort((a, b) =>
    sort.value === "成交额" ? (b.amount??0)-(a.amount??0) : sort.value === "成交量"
      ? b.volume - a.volume
      : sort.value === "涨幅降序"
        ? b.pct_change - a.pct_change
        : a.pct_change - b.pct_change,
  ),
);
const groups = computed(() => rows.value?.sectors[s.kind] || []);
// Select once on entry, never chase changing leaders while the user studies a stock.
watch(() => s.sector, (name, _, cleanup) => {
  const linked=r.linkedSector===name;
  r.linkedSector="";
  if (!name || r.comparing || linked) return;
  const stop = watch(members, (list) => {
    if (!list.length) return;
    stop();
    if (!r.comparing) void r.select(list[0].stock_code);
  });
  cleanup(stop);
});
function showGroup() {
  if (!r.grid) r.toggleGrid();
  r.follow = false;
  r.ticks = false;
  r.fillGrid(members.value);
}
const columns = {
  sector: "板块",
  avg_pct_change: "平均涨跌幅",
  stock_count: "成分股",
  total_volume: "总成交量（手）",
} as const;
const { toggle, direction } = useRanking(s.sectorOrder);
const extremes = computed(() => members.value.filter(x => Math.abs(x.pct_change) > 30));
const breadth = computed(() => {
  const values = members.value.map(x=>x.pct_change).filter(Number.isFinite).sort((a,b)=>a-b);
  const n = values.length, mid = Math.floor(n/2);
  if (!n) return;
  return {
    positive: (100 * values.filter(v=>v>0).length / n).toFixed(1),
    median: (values[mid]+values[Math.floor((n-1)/2)])/2,
  };
});
const summary = computed(() => {
  const m = members.value,
    n = m.length;
  return [
    n ? pct(m.reduce((a, b) => a + b.pct_change, 0) / n) : "—",
    m.filter((x) => x.pct_change > 0).length,
    m.filter((x) => x.pct_change < 0).length,
    fmt(m.reduce((a, b) => a + b.volume, 0)),
  ];
});
</script>
<template>
  <section class="panel market">
    <nav>
      <button
        v-for="v in [
          '板块排行',
          '板块涨速',
          '板块轮动',
          '主线追踪',
          '跨日主线',
          '赚钱效应',
          '成交占比',
          '昨日热点',
          '短线情绪',
          '情绪周期',
          '板块热度',
          '热力图',
          '拉升板块',
          '条件选股',
          '多日对比',
          '事件时间线',
          '异动监控',
        ]"
        :class="{ chosen: r.section === v }"
        @click="
          r.section = v;
          s.sector = '';
        "
      >
        {{ v }}
      </button>
    </nav>
    <small v-if="held" class="held-label">已固定 {{ clock(held.at) }} · 移开鼠标恢复</small>
    <div class="row wrap" v-if="r.section==='异动监控'">
      <label><input type="checkbox" v-model="s.resonance" />板块共振提醒</label>
      <small v-if="s.resonance">按{{ kinds[s.kind] }} · 近 {{ s.window }} 分钟同板块至少 3 只涨幅 ≥ {{ s.threshold }}% · {{ s.monitor?"当前快照":"监控已暂停" }}</small>
    </div>
    <div v-if="!s.sector && ((r.section==='异动监控' && s.resonance && s.monitor) || r.section==='板块涨速') && r.frame?.resonance?.length">
      <div v-for="g in r.frame.resonance" :key="g.name" class="row wrap rapid">
        <b class="up">{{ g.linked?"选股共振":g.count>=5 && g.count/g.total>=0.2?"强共振":"集体拉升" }}</b>
        <button @click="r.section='板块涨速';s.sector=g.name">{{ g.name }} · {{ g.count }}/{{ g.total }} 只</button>
        <button v-for="[code,v] in g.leaders" :key="code" class="link" @click="r.select(code)">{{ r.names[code] }} {{ pct(v) }}</button>
      </div>
    </div>
    <Research v-if="r.section==='条件选股'||r.section==='多日对比'" :key="r.section"/>
    <Effects v-else-if="r.section==='赚钱效应'" :key="r.day"/>
    <Timeline v-else-if="r.section==='事件时间线'" />
    <template v-else-if="r.section==='情绪周期'">
      <MarketCycle v-if="r.frame?.cycle" :data="r.frame.cycle" :key="r.day"/>
      <p v-else>正在计算全市场涨跌分布…</p>
    </template>
    <Rotation v-else-if="r.section === '板块轮动'" />
    <template v-else-if="r.section === '短线情绪'">
      <Sentiment v-if="mood" :mood="mood" />
      <p v-else>正在核对历史收盘行情…</p>
    </template>
    <template v-else-if="r.section === '异动监控'">
      <div class="row wrap">
        <label
          ><input type="checkbox" v-model="s.enableRise" />拉升 ≥
          <input
            type="number"
            min="1"
            max="10"
            step=".5"
            v-model.number="s.rise"
          />
          %</label
        >
        <label
          ><input type="checkbox" v-model="s.enableFall" />下跌 ≥
          <input
            type="number"
            min="1"
            max="10"
            step=".5"
            v-model.number="s.fall"
          />
          %</label
        >
        <label><input type="checkbox" v-model="s.limits" />封板 / 炸板</label>
        <label
          ><input type="checkbox" v-model="s.enableAmount" />成交额 ≥
          <input type="number" min="0" step="50" v-model.number="s.amount" />
          万元</label
        >
        <button @click="s.monitor = !s.monitor">
          {{ s.monitor ? "暂停监控" : "恢复监控" }}
        </button>
        <button
          @click="
            r.clearEvents();
            page = 0;
          "
        >
          清空记录
        </button>
        <label
          ><select v-model="kind" aria-label="异动类型">
            <option value="">全部异动</option>
            <option
              v-for="v in [
                '封涨停',
                '炸涨停',
                '封跌停',
                '开跌停',
                '快速拉升',
                '快速下挫',
              ]"
            >
              {{ v }}
            </option>
          </select>
          <input v-model="search" type="search" placeholder="代码或名称" />
          <input type="checkbox" v-model="only" />仅已选股票</label
        ><label
          >点击时间跳转<select v-model="lead">
            <option v-for="v in [0, 30, 60, 300]" :value="v">
              {{ v ? "提前 " + v + " 秒" : "到事件时刻" }}
            </option>
          </select></label
        >
        <label><input type="checkbox" v-model="boardsOnly" />仅停板事件</label>
        <label title="同股同向快速拉升或下挫，保留最近一条和次数，停板事件逐条显示">
          <input type="checkbox" v-model="compact" />合并 60 秒内同向异动
        </label>
        <button :disabled="page === 0" @click="page--">上一页</button>
        <small
          >{{ page + 1 }} /
          {{ Math.max(1, Math.ceil(records.length / 100)) }}</small
        >
        <button :disabled="(page + 1) * 100 >= records.length" @click="page++">
          下一页
        </button>
      </div>
      <div class="scroll">
        <table>
          <thead>
            <tr>
              <th>时间</th>
              <th>股票</th>
              <th>异动</th>
              <th>详情</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in records.slice(page * 100, page * 100 + 100)">
              <td>
                <button
                  class="link"
                  @click="
                    r.seek(seconds(row[0]) - lead);
                    r.select(row[1]);
                    page = 0;
                  "
                >
                  {{ row[0] }}
                </button>
              </td>
              <td>
                <button class="link" @click="r.select(row[1])">
                  {{ r.names[row[1]] }} {{ row[1] }}
                </button>
              </td>
              <td :class="/涨|拉升/.test(row[2]) ? 'up' : 'down'">
                {{ row[2] }}<small v-if="Number(row[4]) > 1"> ×{{ row[4] }}</small>
              </td>
              <td>{{ row[3] }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-if="!records.length">当前没有异动记录</p>
    </template>
    <template v-else-if="s.sector">
      <div class="row wrap">
        <button @click="s.sector = ''">← 返回</button>
        <h2>{{ s.sector }}</h2>
        <button :disabled="!members.length" @click="showGroup" title="保留固定股票，其余按当前成分股排序载入">同屏看板块</button>
        <span title="已成交成分股涨跌幅的算术平均值">等权涨跌幅 {{ summary[0] }}</span
        ><span class="up">上涨 {{ summary[1] }}</span
        ><span class="down">下跌 {{ summary[2] }}</span
        >共 {{ members.length }} 只 · {{ summary[3] }} 手
        <span v-if="breadth" title="按当前已成交成分股统计">上涨占比 {{ breadth.positive }}% · 中位数 <b :class="color(breadth.median)">{{ pct(breadth.median) }}</b></span>
        <select v-model="sort">
          <option>涨幅降序</option>
          <option>涨幅升序</option>
          <option>成交量</option>
          <option>成交额</option>
        </select>
      </div>
      <SectorFocus v-if="rows?.focus && rows.sector===s.sector && rows.focus.kind===s.kind && rows.focus.source===s.source"
        :key="s.sector" :data="rows.focus" :members="members" />
      <details v-if="extremes.length">
        <summary>含 {{ extremes.length }} 只涨跌幅超过 ±30% 的股票，按实际涨跌幅计入均值</summary>
        <button v-for="x in extremes" :key="x.stock_code" class="link" @click="r.select(x.stock_code)">
          {{ x.stock_name }} {{ pct(x.pct_change) }}
        </button>
      </details>
      <div class="scroll">
        <table>
          <thead>
            <tr>
              <th>股票</th>
              <th>最新价</th>
              <th>涨跌幅</th>
              <th>成交量（手）</th><th>成交额（万）</th><th>首次触板</th><th>炸板次数</th><th title="最近一次封板至当前，扣除午休及开盘前时间">连续封板</th>
            </tr>
          </thead>
          <tbody @pointerenter="hold($event, r.playing, r.now)" @pointerleave="release" @pointercancel="release">
            <tr v-for="x in members" :key="x.stock_code" :class="{ selected: x.stock_code === r.code }">
              <td>
                <button class="link" @click="r.select(x.stock_code)">
                  {{ x.stock_name }} {{ x.stock_code }}
                </button>
              </td>
              <td>{{ x.price.toFixed(2) }}</td>
              <td :class="color(x.pct_change)">{{ pct(x.pct_change) }}</td>
              <td>{{ fmt(x.volume) }}</td>
              <td>{{ x.amount==null?"—":fmt(Math.round(x.amount/10000)) }}</td>
              <td><button v-if="x.first!=null" class="link" @click="r.seek(x.first)">{{ clock(x.first) }} · {{ x.sealed?"封板":"已开" }}</button><span v-else>—</span></td>
              <td>{{ x.breaks??"—" }}</td><td>{{ x.duration==null?"—":clock(x.duration) }}</td>
            </tr>
          </tbody>
        </table>
      </div></template
    >
    <template v-else>
      <div class="row wrap">
        <button
          v-for="(label, k) in kinds"
          :class="{ active: s.kind === k }"
          @click="s.kind = k"
        >
          {{ label }}
        </button>
        <small v-if="r.section === '拉升板块'"
          >{{ s.window }} 分钟内涨幅 ≥ {{ s.threshold }}%</small
        >
        <small v-else>点击查看成分股{{ r.comparing ? "" : "，联动首位个股分时" }}</small>
      </div>
      <CrossDay v-if="r.section==='跨日主线'" :key="r.day+s.kind+s.source"/>
      <Mainline v-else-if="r.section==='主线追踪'" />
      <Activity v-else-if="r.section==='成交占比' || r.section==='昨日热点'" />
      <template v-else-if="r.section === '板块涨速'">
        <small
          >近 {{ s.window }} 个交易分钟等权涨速 · 3 只及以上涨幅达到
          {{ s.threshold }}% 时预警</small
        >
        <div class="row wrap">
          <button :class="{chosen:!strong}" @click="strong=false">按涨速</button>
          <button :class="{chosen:strong}" @click="strong=true">按综合强度</button>
          <small v-if="strong">至少 3 只成交 · 区间上涨占比 40 分，达标占比 30 分，均涨速相对阈值 0–30 分</small>
        </div>
        <div class="scroll">
          <table>
            <thead>
              <tr>
                <th>板块</th>
                <th title="相对上一帧">名次</th>
                <th>强度</th><th>上涨占比</th>
                <th>区间涨速</th>
                <th>拉升家数</th>
                <th>成交家数</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="(g,i) in momentumRows.slice(0, s.count)"
                :key="g.name"
              >
                <td>
                  <button class="link" @click="s.sector = g.name">
                    {{ g.name }}
                  </button>
                </td>
                <td>{{ i+1 }} {{ rankMove(g.name,i) }}</td>
                <td>{{ g.strength }}</td><td>{{ (100*g.breadth).toFixed(0) }}%</td>
                <td :class="color(g.speed)">{{ pct(g.speed) }}</td>
                <td>{{ g.rising }}</td>
                <td>{{ g.count }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
      <div class="heat" v-else-if="r.section === '热力图'">
        <button
          v-for="g in groups"
          @click="s.sector = g.sector"
          :style="{
            background: g.avg_pct_change >= 0 ? '#c93342' : '#008966',
            flexGrow: Math.sqrt(g.stock_count),
            opacity: Math.min(1, 0.7 + Math.abs(g.avg_pct_change) / 12),
          }"
        >
          {{ g.sector }}<strong>{{ pct(g.avg_pct_change) }}</strong
          >{{ g.stock_count }} 只
        </button>
      </div>
      <template v-else-if="r.section === '拉升板块'">
        <div
          class="row wrap rapid"
          v-for="[name, codes] in r.frame?.rapid[s.kind]"
        >
          <button @click="s.sector = name">
            {{ name }} · {{ codes.length }} 只</button
          ><button class="link" v-for="c in codes" @click="r.select(c)">
            {{ r.names[c] }}
          </button>
        </div>
        <p v-if="!r.frame?.rapid[s.kind]?.length">
          暂无符合条件的拉升板块
        </p></template
      >
      <div v-else-if="r.section === '板块热度'" class="heat cards">
        <button v-for="g in groups.slice(0, 10)" @click="s.sector = g.sector">
          {{ g.sector
          }}<strong :class="color(g.avg_pct_change)">{{
            pct(g.avg_pct_change)
          }}</strong
          >{{ g.stock_count }} 只 ·
          {{ fmt(Math.round(g.total_volume / 10000)) }} 万手
        </button>
      </div>
      <div v-else class="scroll">
        <table>
          <thead>
            <tr>
              <th
                v-for="(label, k) in columns"
                :key="k"
                :aria-sort="direction(k)"
              >
                <button class="sort" @click="toggle(k)">{{ label }}</button>
              </th>
            </tr>
          </thead>
          <tbody @pointerenter="hold($event, r.playing, r.now)" @pointerleave="release" @pointercancel="release">
            <tr v-for="g in groups.slice(0, s.count)" :key="g.sector">
              <td>
                <button class="link" @click="s.sector = g.sector">
                  {{ g.sector }}
                </button>
              </td>
              <td :class="color(g.avg_pct_change)">
                {{ pct(g.avg_pct_change) }}
              </td>
              <td>{{ g.stock_count }}</td>
              <td>{{ fmt(g.total_volume) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-if="!groups.length && !['拉升板块','跨日主线','主线追踪','昨日热点','成交占比'].includes(r.section)">暂无板块数据</p>
    </template>
  </section>
</template>
