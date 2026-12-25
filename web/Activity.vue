<script setup lang="ts">
import {computed,ref} from "vue";
import {useReplay,clock,pct,color} from "./replay";
const r=useReplay(), s=r.settings;
const order=ref<"amount"|"recent"|"delta">("amount");
const opened=ref("");
const data=computed(()=>{
  const value=r.frame?.activity;
  return value?.kind===s.kind && value.source===s.source?value:null;
});
const hot=computed(()=>{
  const value=r.frame?.prior_hot;
  return value?.kind===s.kind && value.source===s.source?value:null;
});
const cohorts=computed(()=>hot.value?.rows.map(g=>{
  const average=(key:"opening"|"pct")=>g.sample.length?g.sample.reduce((sum,x)=>sum+x[key],0)/g.sample.length:NaN;
  return {...g,opening:average("opening"),current:average("pct"),sealed:g.sample.filter(x=>x.hit).length};
})??[]);
const ranked=computed(()=>[...(data.value?.rows??[])].sort((a,b)=>
  (b[order.value]??-101)-(a[order.value]??-101)).slice(0,s.count));
const money=(v:number)=>(v/1e8).toFixed(2);
const pp=(v:number|null)=>v==null?"—":(v>0?"+":"")+v.toFixed(3);
function line(values:(number|null)[]){
  const valid=values.filter((v):v is number=>v!=null);
  const low=Math.min(...valid), span=Math.max(.001,Math.max(...valid)-low);
  return values.map((v,i)=>v==null?"":(i*120/Math.max(1,values.length-1))+","+(27-(v-low)*23/span)).join(" ");
}
function seek(e:MouseEvent){
  const times=data.value?.points;
  if(!times?.length) return;
  const rect=(e.currentTarget as SVGElement).getBoundingClientRect();
  const i=Math.round((e.clientX-rect.left)/rect.width*(times.length-1));
  if(times[i]!=null) r.seek(times[i]);
}
</script>
<template>
  <section v-if="r.section==='成交占比'" class="turnover">
    <div class="row wrap">
      <select aria-label="成交占比排序" v-model="order">
        <option value="amount">累计成交额</option><option value="recent">区间成交额</option><option value="delta">占比增幅</option>
      </select>
      <template v-if="data"><b>{{ clock(data.at) }} · 全市场 {{ money(data.market) }} 亿元</b>
        <small>区间起点 {{ clock(data.base) }} · 近 5 个交易分钟，开盘不足时从首个采样点起算</small></template>
    </div>
    <small>按本地分时逐笔估算，每分钟更新。板块可重叠，成交额不表示净流入。趋势每 5 分钟采样，各行独立缩放，点击回看。</small>
    <div class="scroll" v-if="data">
      <table><thead><tr><th>板块</th><th>累计（亿）</th><th>市场占比</th><th>区间（亿）</th><th>占比变化（百分点）</th><th>占比走势</th></tr></thead>
        <tbody><tr v-for="g in ranked" :key="g.name">
          <td><button class="link" @click="s.sector=g.name">{{ g.name }}</button></td>
          <td>{{ money(g.amount) }}</td><td>{{ g.share.toFixed(3) }}%</td><td>{{ money(g.recent) }}</td>
          <td :class="color(g.delta??0)">{{ pp(g.delta) }}</td>
          <td><svg role="img" :aria-label="g.name+'成交占比走势'" viewBox="0 0 120 30" @click="seek">
            <polyline :points="line(g.trend)" fill="none" stroke="var(--link)" stroke-width="1.6"/>
            <circle v-if="g.trend.length===1" cx="2" cy="26" r="2" fill="var(--link)"/>
          </svg></td>
        </tr></tbody>
      </table>
      <p v-if="!ranked.length">当前尚无成交额数据</p>
    </div>
    <p v-else>正在核对成交额…</p>
  </section>
  <section v-else class="yesterday">
    <template v-if="hot">
      <p>{{ hot.day }} · 上一交易日覆盖 {{ hot.coverage }} 股。按昨日估算涨停数排序，今日数据仅统计其中已成交的股票，开盘取首笔价格。</p>
      <div class="scroll"><table>
        <thead><tr><th>板块</th><th>昨日涨停</th><th>今日有成交</th><th>平均开盘溢价</th><th>当前平均涨幅</th><th>当前封板</th><th>个股反馈</th></tr></thead>
        <tbody><template v-for="g in cohorts" :key="g.name">
          <tr><td><button class="link" @click="s.sector=g.name">{{ g.name }}</button></td><td>{{ g.total }}</td>
            <td>{{ g.sample.length }}</td><td :class="color(g.opening)">{{ pct(g.opening) }}</td>
            <td :class="color(g.current)">{{ pct(g.current) }}</td><td>{{ g.sealed }}</td>
            <td><button :disabled="!g.sample.length" @click="opened=opened===g.name?'':g.name">{{ opened===g.name?'收起':'展开' }}</button></td>
          </tr>
          <tr v-if="opened===g.name"><td colspan="7"><div class="row wrap">
            <button v-for="x in g.sample" :key="x.code" @click="r.select(x.code)">{{ r.names[x.code]||x.code }} · 开 {{ pct(x.opening) }} · 现 {{ pct(x.pct) }} {{ x.hit?'封板':'' }}</button>
          </div></td></tr>
        </template></tbody>
      </table></div>
      <p v-if="!cohorts.length">暂无可匹配的昨日涨停板块</p>
    </template>
    <p v-else>{{ r.synced?'相邻交易日收盘数据缺失或覆盖数不足当日分时股票数的一半。':'正在核对上一交易日…' }}</p>
  </section>
</template>
<style scoped>
section{margin-top:12px}
svg{display:block;width:120px;height:30px;cursor:crosshair;margin-left:auto}
td,th{white-space:nowrap}
td{padding-block:5px}
</style>
