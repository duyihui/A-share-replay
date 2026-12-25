<script setup lang="ts">
import Pulse from "./Pulse.vue";
import {computed,ref,watch} from "vue";
import {clock,color,pct,useReplay,type Cycle} from "./replay";

const props=defineProps<{data:Cycle}>();
const r=useReplay();
const basis=ref(0), wide=ref(false), hover=ref<number>(), group=ref("全部");
const ratio=(n:number,d:number)=>d?(100*n/d).toFixed(1)+"%":"—";
const x=(i:number)=>i*1000/241;
const line=computed(()=>props.data.lines[basis.value]);
const index=computed(()=>Math.min(hover.value??Infinity,line.value.length-1));
const point=computed(()=>line.value[index.value]);
const traces=computed(()=>[wide.value?3:1,wide.value?4:2].map((k,i)=>({
  ink:i?"var(--green)":"var(--red)",
  coords:line.value.map((v,j)=>v[0]?x(j)+","+(188-176*v[k]/v[0]):"").join(" ")
})));
function locate(e:MouseEvent){
  const rect=(e.currentTarget as SVGElement).getBoundingClientRect();
  const i=Math.round(241*(e.clientX-rect.left)/rect.width);
  hover.value=i>=0 && i<line.value.length?i:undefined;
}
function jump(e:MouseEvent){
  locate(e);
  if(hover.value!=null) r.seek(props.data.times[hover.value]);
  hover.value=undefined;
}
const tiers=computed(()=>{
  const sample=props.data.feedback?.sample??[];
  const buckets=new Map<string,typeof sample>([["全部",sample]]);
  for(const row of sample){
    const key=row.level>=3?"三板及以上":row.partial?"至少"+row.level+"板":row.level===1?"首板":"二板";
    if(!buckets.has(key)) buckets.set(key,[]);
    buckets.get(key)!.push(row);
  }
  return ["全部","首板","二板","三板及以上","至少1板","至少2板"].flatMap(name=>{
    const rows=buckets.get(name);
    if(!rows?.length) return [];
    const valid=rows.filter(v=>v.pct!=null);
    const mean=(k:"pct"|"opening")=>valid.reduce((n,v)=>n+v[k]!,0)/valid.length;
    return [{name,rows,total:valid.length,open:mean("opening"),now:mean("pct"),
      up:valid.filter(v=>v.promoted).length,down:valid.filter(v=>v.pct!<0).length}];
  });
});
const selected=computed(()=>tiers.value.find(g=>g.name===group.value)??tiers.value[0]);
const details=computed(()=>[...(selected.value?.rows??[])].sort((a,b)=>(b.pct??-Infinity)-(a.pct??-Infinity)));
watch(basis,()=>hover.value=undefined);
</script>
<template>
  <div class="cycle">
    <div class="row wrap">
      <h2>赚钱与亏钱效应</h2>
      <select aria-label="涨跌基准" v-model.number="basis">
        <option :value="0">相对昨收</option><option :value="1">相对当日首笔</option>
      </select>
      <label><input type="checkbox" v-model="wide"/>仅看涨跌 ≥ 5% 的占比</label>
      <small>已成交股票等权统计，每分钟更新，平盘计入分母。占比不代表账户收益。</small>
    </div>
    <Pulse :data="data" />
    <template v-if="point">
      <div class="row wrap">
        <b>{{ clock(data.times[index]) }}</b>
        <b class="up">{{ wide?"涨 ≥5%":"上涨" }} {{ point[wide?3:1] }} 只 · {{ ratio(point[wide?3:1],point[0]) }}</b>
        <b class="down">{{ wide?"跌 ≥5%":"下跌" }} {{ point[wide?4:2] }} 只 · {{ ratio(point[wide?4:2],point[0]) }}</b>
        <small>样本 {{ point[0] }} 只 · 平盘 {{ point[0]-point[1]-point[2] }} 只</small>
      </div>
      <div class="graph">
        <div class="labels"><small v-for="v in [100,80,50,20,0]" :key="v" :style="{top:(188-1.76*v-9)+'px'}">{{ v }}%</small></div>
        <svg aria-label="市场涨跌占比走势" role="img" viewBox="0 0 1000 200" preserveAspectRatio="none"
          @pointermove="locate" @pointerleave="hover=undefined" @click="jump">
          <path v-for="v in [100,80,50,20,0]" :key="v" :d="'M0 '+(188-1.76*v)+' H1000'" stroke="var(--line)" stroke-dasharray="5 4"/>
          <rect :x="x(line.length-1)" y="12" :width="1000-x(line.length-1)" height="176" fill="var(--soft)"/>
          <path :d="'M'+x(index)+' 5 V195'" stroke="var(--muted)" stroke-dasharray="3 3"/>
          <g v-for="(trace,i) in traces" :key="trace.ink">
            <polyline :points="trace.coords" fill="none" :stroke="trace.ink" stroke-width="2" vector-effect="non-scaling-stroke"/>
            <circle v-if="point[0]" :cx="x(index)" :cy="188-176*point[(wide?3:1)+i]/point[0]" r="4" :fill="trace.ink"/>
          </g>
        </svg>
        <div class="axis"><small>09:30</small><small>10:30</small><small>11:30 / 13:00</small><small>14:00</small><small>15:00</small></div>
      </div>
      <div class="row wrap signals">
        <b>阶段回看</b>
        <button v-for="v in data.events[basis]" :key="v.at" @click="r.seek(v.at)"
          :class="['冰点','分歧'].includes(v.label)?'down':'up'">{{ clock(v.at).slice(0,5) }} {{ v.label }} · {{ v.share }}%</button>
        <small v-if="!data.events[basis].length">截至当前未触发</small>
      </div>
      <details><summary>阶段使用全部上涨股占比，点击时间回看</summary>
        <p>按所选基准每五分钟判断，至少 100 只。进入 ≤20% 记为冰点，进入 ≥80% 记为高潮，优先记录这两类。上次低于 50% 且增加至少 10 个百分点记为修复，上次不低于 50% 且减少至少 10 个百分点记为分歧。午后单独起算。</p>
      </details>
    </template>
    <p v-else>09:30 起显示涨跌占比。</p>
    <div class="row wrap"><h2>昨日梯队反馈</h2><small>按今日回放秒数统计，晋级率为当前封板数除以今日有成交数。</small></div>
    <template v-if="data.feedback">
      <small>{{ data.feedback.day }} · 收盘覆盖 {{ data.feedback.coverage }} 股。「至少」表示历史不足，板数仅知下限。开盘按首笔成交估算。</small>
      <div v-if="tiers.length" class="scroll">
        <table aria-label="昨日连板梯队"><thead><tr><th>昨日梯队</th><th>成交 / 昨封</th><th>开盘均幅</th><th>当前均幅</th><th>下跌</th><th>晋级</th><th>晋级率</th></tr></thead>
          <tbody><tr v-for="g in tiers" :key="g.name" :class="{selected:selected?.name===g.name}">
            <td><button class="link" @click="group=g.name">{{ g.name }}</button></td>
            <td>{{ g.total }} / {{ g.rows.length }}</td><td :class="color(g.open)">{{ pct(g.open) }}</td>
            <td :class="color(g.now)">{{ pct(g.now) }}</td><td>{{ g.down }}</td><td>{{ g.up }}</td><td>{{ ratio(g.up,g.total) }}</td>
          </tr></tbody>
        </table>
      </div>
      <p v-else>昨日没有可统计的涨停股。</p>
      <div class="row wrap"><b>历次收盘晋级率</b>
        <small v-if="!data.feedback.rates.length">缺少更早的相邻收盘数据</small>
        <span v-for="v in data.feedback.rates" :key="v.day">{{ v.day }} · {{ v.up }}/{{ v.total }}（{{ ratio(v.up,v.total) }}）</span>
      </div>
      <div v-if="details.length" class="row wrap list">
        <button v-for="v in details" :key="v.code" @click="r.select(v.code)" :class="{active:v.code===r.code}">
          {{ r.names[v.code]||v.code }} · {{ v.partial?"≥":"" }}{{ v.level }}板
          <b :class="color(v.pct??0)">{{ v.pct==null?"未成交":pct(v.pct) }}</b>{{ v.promoted?" · 晋级":"" }}
        </button>
      </div>
    </template>
    <p v-else>缺少相邻收盘数据，或历史覆盖不足当日股票数的一半，暂不推算梯队。</p>
  </div>
</template>
<style scoped>
.cycle .row,.cycle details{margin-top:12px}
.graph{position:relative;padding-left:44px;margin-top:8px}
.labels small{position:absolute;left:0}
svg{display:block;width:100%;height:200px;cursor:crosshair}
.axis{display:flex;justify-content:space-between}
.list{max-height:220px;overflow:auto}
td,th{white-space:nowrap}
details{color:var(--muted);font-size:13px}
summary{cursor:pointer}
</style>
