<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { clock, color, kinds, pct, useReplay, type Mood } from "./replay";

const props = defineProps<{ mood: Mood }>();
const r = useReplay();
const tab = ref("涨停池");
const hover = ref<number>();
const level = ref<string>();
const tier = (row: { level: number; partial: boolean }) => (row.partial ? "≥" : "") + row.level;
const percent = (a: number, b: number) => b ? (100 * a / b).toFixed(1) + "%" : "—";
const change = (value: number | null) => value == null ? "暂无成交" : pct(value);
const pools = computed(() => {
  const all = props.mood.pool;
  return {
    涨停池: all.filter(x => x.sealed),
    炸板池: all.filter(x => !x.sealed),
    回封池: all.filter(x => x.sealed && x.breaks > 0),
  };
});
const selected = computed(() => pools.value[tab.value as keyof typeof pools.value] ?? []);
const previous = computed(() => props.mood.previous.filter(x => x.pct != null));
const mean = computed(() => previous.value.length
  ? previous.value.reduce((sum, x) => sum + x.pct!, 0) / previous.value.length : NaN);
const levels = computed(() => {
  const counts = new Map(props.mood.previous.map(row => [tier(row), row]));
  return [...counts].sort((a,b) => b[1].level-a[1].level).map(([key, row]) => {
    const sample = previous.value.filter(x => tier(x) === key);
    return { key, next: row.level + 1, partial: row.partial,
      total: sample.length, up: sample.filter(x => x.promoted).length };
  });
});
const byLevel = computed(() => props.mood.previous.filter(x => !level.value || tier(x) === level.value)
  .sort((a,b) => (b.pct ?? -Infinity) - (a.pct ?? -Infinity)));
const onlyMissed = ref(false);
const missed = computed(()=>byLevel.value.filter(row=>row.pct!=null && !row.promoted));
const missedMean = computed(()=>missed.value.reduce((n,row)=>n+row.pct!,0)/missed.value.length);
const yesterday = computed(()=>onlyMissed.value ? missed.value : byLevel.value);
const failed = computed(()=>new Set(props.mood.broken));
const ladder = computed(() => {
  const groups = new Map<string, Mood["pool"]>();
  for (const row of pools.value.涨停池) {
    const key = tier(row);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key)!.push(row);
  }
  return [...groups].sort((a,b) => b[1][0].level-a[1][0].level);
});
watch(() => r.day, () => { level.value = undefined; onlyMissed.value=false; hover.value = undefined; });
function openSector(name: string) {
  r.section = "板块排行";
  r.settings.sector = name;
}
const lines = [
  { index: 1, label: "涨停", ink: "var(--red)" },
  { index: 2, label: "炸板未封", ink: "var(--amber)" },
  { index: 3, label: "跌停", ink: "var(--green)" },
] as const;
// Compress lunch while keeping the last interpolated minute of the morning.
const x = (t: number) => Math.max(0, Math.min(1000,
  (t - 33900 - Math.min(5340, Math.max(0, t - 41460))) * 1000 / 14760));
const peak = computed(() => Math.max(5, Math.ceil(Math.max(...props.mood.curve.map(
  p => Math.max(p[1], p[2], p[3]))) / 5) * 5));
const rateMode = ref(false);
function rate(p:Mood["curve"][number]) {
  return p[1]+p[2] ? 100*p[2]/(p[1]+p[2]) : undefined;
}
const ratePath = computed(()=>{
  let draw=false, path="";
  for(const p of props.mood.curve) {
    const v=rate(p);
    if(v===undefined) {draw=false;continue;}
    path+=(draw?"L":"M")+x(p[0])+" "+(170-v*1.6);
    draw=true;
  }
  return path;
});
const y = (n: number) => 170 - n * 160 / peak.value;
const current = computed(() => props.mood.curve.at(-1)!);
const point = computed(() => hover.value == null ? current.value :
  props.mood.curve.reduce((a,b) => Math.abs(x(b[0])-hover.value!) <= Math.abs(x(a[0])-hover.value!) ? b : a));
function locate(e: MouseEvent) {
  const box = (e.currentTarget as SVGElement).getBoundingClientRect();
  hover.value = (e.clientX - box.left) / box.width * 1000;
}
function jump(e: MouseEvent) {
  locate(e);
  if (hover.value! <= x(current.value[0]) + 1) r.seek(point.value[0]);
  hover.value = undefined;
}
</script>

<template>
  <div class="sentiment">
    <div class="row wrap stats">
      <b>触板 {{ mood.hit }}</b><b class="up">涨停 {{ mood.sealed }}</b>
      <b class="amber">炸板未封 {{ mood.broken.length }}</b>
      <b>回封 {{ pools.回封池.length }}</b><b class="down">跌停 {{ current[3] }}</b>
      <span>封板率 {{ percent(mood.sealed, mood.hit) }}</span>
      <span>炸板率 {{ percent(mood.broken.length, mood.hit) }}</span>
      <small class="right">按成交价估算，无法确认实际封单。回封计入涨停。</small>
    </div>
    <div class="columns">
      <section>
        <div class="row wrap">
          <h2>情绪走势</h2><b>{{ clock(point[0]) }}</b>
          <button @click="rateMode=!rateMode">{{ rateMode ? "查看家数" : "查看炸板率" }}</button>
          <span v-if="rateMode" class="amber">炸板未封 / 触板 {{ point[2] }}/{{ point[1]+point[2] }} · {{ percent(point[2],point[1]+point[2]) }}</span>
          <template v-else><span v-for="line in lines" :key="line.index" :style="{color:line.ink}">
            {{ line.label }} {{ point[line.index] }}
          </span></template>
          <small class="right">每分钟采样 · 点击已回放区间跳转</small>
        </div>
        <div class="plot">
          <small>{{ rateMode ? "100%" : peak }}</small><small>0</small>
          <svg viewBox="0 0 1000 180" preserveAspectRatio="none" role="img"
             :aria-label="rateMode ? '炸板率走势' : '涨停、炸板未封和跌停家数走势'" @pointermove="locate"
            @pointerleave="hover = undefined" @click="jump">
            <path v-for="v in [10,50,90,130,170]" :key="v" :d="'M0 '+v+' H1000'" stroke="#e2e9f1"/>
            <rect :x="x(current[0])" y="10" :width="1000-x(current[0])" height="160" fill="#f2f5f9" />
            <path :d="'M'+x(point[0])+' 10 V170'" stroke="#789" stroke-dasharray="5 4"/>
            <g v-if="rateMode">
              <path :d="ratePath" stroke="#d28a22" stroke-width="2" vector-effect="non-scaling-stroke" fill="none"/>
              <circle v-if="rate(point)!=null" :cx="x(point[0])" :cy="170-(rate(point)??0)*1.6" r="4" fill="#d28a22"/>
            </g>
            <template v-else><g v-for="line in lines" :key="line.index">
              <polyline fill="none" :stroke="line.ink" stroke-width="2" vector-effect="non-scaling-stroke"
                :points="mood.curve.map(p=>x(p[0])+','+y(p[line.index])).join(' ')" />
              <circle :cx="x(point[0])" :cy="y(point[line.index])" r="4" :fill="line.ink"/>
            </g></template>
          </svg>
          <div class="axis"><small>09:25</small><small>10:30</small><small>11:30 / 13:00</small><small>14:00</small><small>15:00</small></div>
        </div>
      </section>
      <section>
        <div class="row wrap"><h2>连板天梯</h2><small>回溯 {{ mood.depth }} 日 · ≥ 表示历史不足，仅知下限</small></div>
        <div class="scroll ladder">
          <div v-for="[n,list] in ladder" :key="n" class="row wrap rapid">
            <b class="up">{{ n }} 板 · {{ list.length }} 只</b>
            <button v-for="item in list" :key="item.code" class="link" @click="r.select(item.code)">
              {{ r.names[item.code] || item.code }}
            </button>
          </div>
          <small v-if="!ladder.length">当前暂无封板</small>
        </div>
      </section>
      <section>
        <div class="row wrap">
          <button v-for="(items,name) in pools" :key="name" :class="{active:tab===name}"
            @click="tab=name">{{ name }} {{ items.length }}</button>
          <button :class="{active:tab==='昨日涨停'}" @click="tab='昨日涨停';level=undefined">昨日涨停</button>
        </div>
        <template v-if="tab==='昨日涨停'">
          <p v-if="!mood.priorDay">缺少上一交易日的收盘行情，无法计算晋级。</p>
          <template v-else>
            <p>{{ mood.priorDay }} 覆盖 {{ mood.coverage }} 股 · 涨停 {{ mood.previous.length }} 只 ·
              今日有成交 {{ previous.length }} 只 · 平均涨幅 <b :class="color(mean)">{{ pct(mean) }}</b>
              · 上涨 {{ previous.filter(x => x.pct! > 0).length }} 只</p>
            <small>按昨日板数分组，晋级率 = 当前封板数 ÷ 今日有成交数。点击筛选，≥ 为下限。</small>
            <div class="row wrap promotion">
              <button v-for="l in levels" :key="l.key" :class="{active:level===l.key}"
                @click="level=level===l.key ? undefined : l.key">
                {{ l.key }} 进 {{ l.partial ? '≥' : '' }}{{ l.next }} · {{ l.up }}/{{ l.total }} {{ percent(l.up,l.total) }}
              </button>
            </div>
            <div class="row wrap">
              <label><input type="checkbox" v-model="onlyMissed" />仅看未晋级</label>
              <small>所选梯队已成交未晋级 {{ missed.length }} 只 · 均涨幅
                <b :class="color(missedMean)">{{ pct(missedMean) }}</b> · 下跌 {{ missed.filter(x=>x.pct!<0).length }} 只</small>
            </div>
            <div class="scroll">
              <table><thead><tr><th>股票</th><th>昨日连板</th><th>今日涨幅</th><th>当前晋级</th></tr></thead>
                <tbody><tr v-for="row in yesterday" :key="row.code">
                  <td><button class="link" @click="r.select(row.code)">{{ r.names[row.code] || row.code }}</button></td>
                  <td>{{ row.partial ? '≥' : '' }}{{ row.level }}</td>
                  <td :class="color(row.pct ?? 0)">{{ change(row.pct) }}</td>
                  <td>{{ row.pct == null ? '—' : row.promoted ? '已晋级' : failed.has(row.code) ? '炸板未封' : '尚未触板' }}</td>
                </tr></tbody>
              </table>
            </div>
          </template>
        </template>
        <template v-else>
          <div class="scroll">
            <table><thead><tr><th>股票</th><th>涨幅</th><th>首次封板</th><th>最近封板</th><th>炸板次数</th></tr></thead>
              <tbody><tr v-for="row in selected" :key="row.code" :class="{selected:r.code===row.code}">
                <td><button class="link" @click="r.select(row.code)">{{ r.names[row.code] || row.code }}</button> <small>{{ row.code }}</small></td>
                <td :class="color(row.pct ?? 0)">{{ change(row.pct) }}</td>
                <td><button class="link" @click="r.seek(row.first)">{{ clock(row.first) }}</button></td>
                <td><button class="link" @click="r.seek(row.last)">{{ clock(row.last) }}</button></td>
                <td>{{ row.breaks }}</td>
              </tr></tbody>
            </table>
            <p v-if="!selected.length">当前{{ tab }}为空</p>
          </div>
          <small>点股票看分时，点时间跳转。分钟行情中的秒数为估算值。</small>
        </template>
      </section>
      <section>
        <div class="row wrap"><h2>板块涨停榜</h2>
          <button v-for="(label,key) in kinds" :key="key" :class="{active:r.settings.kind===key}"
            @click="r.settings.kind=key">{{ label }}</button>
        </div>
        <div class="scroll">
          <table><thead><tr><th>板块</th><th>涨停数</th><th>最早触板的封板股</th></tr></thead>
            <tbody><tr v-for="g in mood.groups" :key="g.name">
              <td><button class="link" @click="openSector(g.name)">{{ g.name }}</button></td>
              <td class="up">{{ g.count }}</td>
              <td><button class="link" @click="r.select(g.leader)">{{ r.names[g.leader] || g.leader }}</button></td>
            </tr></tbody>
          </table>
          <p v-if="!mood.groups.length">当前暂无板块封板记录</p>
        </div>
      </section>
    </div>
  </div>
</template>
<style scoped>
.stats { margin: 16px 0; padding: 12px; border-radius: 8px; background: #f5f8fc; gap: 18px; }
.amber { color: #a45f09; }
.columns { display:grid; grid-template-columns:minmax(0, 3fr) minmax(0, 2fr); gap:16px; }
section { min-width:0; border:1px solid var(--line); border-radius:10px; padding:14px; }
.plot { position:relative; padding-left:34px; margin-top:8px; }
.plot > small { position:absolute; left:0; top:2px; }
.plot > small + small { top:162px; }
svg { width:100%; height:180px; cursor:crosshair; overflow:visible; }
.axis { display:flex; justify-content:space-between; }
.ladder { max-height:206px; }
.promotion { margin-top:10px; }
.promotion button { font-size:12px; }
@media(max-width:1100px){.columns{grid-template-columns:1fr}}
</style>
