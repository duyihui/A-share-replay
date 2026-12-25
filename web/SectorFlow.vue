<script setup lang="ts">
import {computed,ref,watch} from "vue";
import {useReplay,kinds,clock,color,type Kind} from "./replay";
import {desk} from "./desk";
const r=useReplay(),s=r.settings;
const raw=computed(()=>r.frame?.flow);
const data=computed(()=>raw.value && "rows" in raw.value ? raw.value : null);
const netOnly=ref(false),cursor=ref<number|null>(null);
const sorts={net:"净流入优先",negative:"净流出优先",in:"流入优先",out:"流出优先"};
function reset(){
  s.flow_page=0;s.flow_name="";cursor.value=null;
}
function choose(k:Kind){s.flow_kind=k;s.flow_search="";reset();}
watch(()=>s.source,reset);
watch(()=>data.value?.selected.name,()=>cursor.value=null);
const amount=(v:number)=>Math.abs(v)>=1e8?(v/1e8).toFixed(2)+"亿":
  Math.abs(v)>=1e4?(v/1e4).toFixed(1)+"万":v.toLocaleString("zh-CN");
function mini(values:number[]){
  const low=Math.min(...values), span=Math.max(...values)-low;
  return values.map((v,i)=>[i*78/Math.max(1,values.length-1),span?23-20*(v-low)/span:13].join(",")).join(" ");
}
const palette=["#ff768c","#2ce0ac","#68cbff"];
const series=computed(()=>data.value?.points.map(([t,a,b])=>({t,v:[a,b,a-b]}))??[]);
const view=computed(()=>{
  const points=series.value, ids=netOnly.value?[2]:[0,1,2];
  const values=points.flatMap(p=>ids.map(k=>p.v[k]));
  const min=Math.min(0,...values), max=Math.max(0,...values);
  const span=max-min||1, top=max+span*.08, bottom=min-span*.08;
  const y=(v:number)=>12+236*(top-v)/(top-bottom);
  const x=(i:number)=>80+690*i/Math.max(1,points.length-1);
  const lines=ids.map(k=>{
    const path=points.map((p,i)=>(i?"L":"M")+x(i).toFixed(2)+" "+y(p.v[k]).toFixed(2)).join(" ");
    return {k,path,area:path+" L"+x(points.length-1)+" "+y(0)+" L80 "+y(0)+" Z"};
  });
  const ticks=Array.from({length:Math.min(points.length,6)},(_,i)=>Math.round(i*(points.length-1)/Math.max(1,Math.min(points.length,6)-1)));
  const grid=Array.from({length:5},(_,i)=>top-(top-bottom)*i/4);
  const index=Math.min(cursor.value??points.length-1,points.length-1);
  return {lines,x,y,ticks,grid,index,point:points[index]};
});
function inspect(e:PointerEvent){
  const svg=e.currentTarget as SVGSVGElement;
  const matrix=svg.getScreenCTM();
  if(!matrix) return;
  const {x}=new DOMPoint(e.clientX,e.clientY).matrixTransform(matrix.inverse());
  cursor.value=Math.round(Math.max(0,Math.min(1,(x-80)/690))*(series.value.length-1));
}
</script>
<template>
  <section class="panel sector-flow">
    <div class="row wrap">
      <h2>板块资金流</h2>
      <button v-for="(label,k) in kinds" :key="k" :class="{active:s.flow_kind===k}" @click="choose(k)">{{label}}</button>
      <input v-model.trim="s.flow_search" aria-label="搜索资金流板块" placeholder="搜索板块" maxlength="60" @input="reset"/>
      <select v-model="s.flow_sort" aria-label="资金流排序" @change="reset">
        <option v-for="(label,k) in sorts" :value="k" :key="k">{{label}}</option>
      </select>
      <button class="right" aria-label="移除板块资金流" @click="desk.showFlow=false">移除 ×</button>
    </div>
    <div class="flow-body" v-if="data">
      <div class="flow-list">
        <table>
          <thead><tr><th>板块</th><th>净额走势</th><th>流入</th><th>流出</th><th>净额</th></tr></thead>
          <tbody><tr v-for="g in data.rows" :key="g.name" :class="{picked:g.name===data.selected.name}" @click="s.flow_name=g.name">
            <td><button :title="g.name" class="link" @click.stop="s.flow_name=g.name">{{g.name}}</button></td>
            <td><svg viewBox="0 0 78 26" width="72" height="24" :class="color(g.buy-g.sell)" aria-hidden="true">
              <polyline :points="mini(g.trend)" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/>
            </svg></td>
            <td>{{amount(g.buy)}}</td><td>{{amount(g.sell)}}</td><td :class="color(g.buy-g.sell)"><b>{{amount(g.buy-g.sell)}}</b></td>
          </tr></tbody>
        </table>
        <div class="row pager">
          <small>共 {{data.total}} 个 · {{data.page+1}} / {{Math.ceil(data.total/10)}}</small>
          <button class="right" :disabled="!data.page" @click="s.flow_page=data.page-1;s.flow_name=''">上一页</button>
          <button :disabled="(data.page+1)*10>=data.total" @click="s.flow_page=data.page+1;s.flow_name=''">下一页</button>
        </div>
      </div>
      <div class="flow-plot">
        <div class="row wrap">
          <strong>{{data.selected.name}}</strong>
          <span>{{data.selected.count}} 只 · {{clock(data.at)}}</span>
          <button class="right" :aria-pressed="netOnly" @click="netOnly=!netOnly">{{netOnly?"显示流入流出":"仅看净额"}}</button>
          <button v-if="s.flow_name" @click="s.flow_name=''">跟随本页首位</button>
        </div>
        <div class="numbers">
          <div v-for="(label,i) in ['累计流入','累计流出','净流入']" :key="i" :style="{color:palette[i]}">
            <span>{{label}}</span><b>{{amount(view.point.v[i])}}</b>
          </div>
        </div>
        <svg class="main-chart" viewBox="0 0 800 286" role="img" aria-label="板块资金流走势"
          @pointermove="inspect" @pointerdown="inspect" @pointerleave="cursor=null" @pointercancel="cursor=null">
          <defs>
            <linearGradient v-for="(c,i) in palette" :key="i" :id="'flow-fill'+i" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" :stop-color="c" stop-opacity=".26"/><stop offset="1" :stop-color="c" stop-opacity=".015"/>
            </linearGradient>
          </defs>
          <g v-for="(v,i) in view.grid" :key="i">
            <path :d="'M80 '+view.y(v)+' H770'" stroke="#314663" stroke-dasharray="3 5"/>
            <text x="72" :y="view.y(v)+5" text-anchor="end">{{amount(Math.round(v))}}</text>
          </g>
          <g v-for="i in view.ticks" :key="i">
            <path :d="'M'+view.x(i)+' 12 V248'" stroke="#293b54"/>
            <text :x="view.x(i)" y="274" text-anchor="middle">{{clock(series[i].t).slice(0,5)}}</text>
          </g>
          <path :d="'M80 '+view.y(0)+' H770'" stroke="#67819d" stroke-width="1.3"/>
          <g v-for="line in view.lines" :key="line.k" :style="{color:palette[line.k]}">
            <path :d="line.area" :fill="'url(#flow-fill'+line.k+')'"/>
            <path :d="line.path" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linejoin="round" class="glow"/>
          </g>
          <path :d="'M'+view.x(view.index)+' 12 V248'" stroke="#c6e3ff" stroke-dasharray="4 5"/>
          <g v-for="line in view.lines" :key="line.k" :fill="palette[line.k]">
            <circle :cx="view.x(view.index)" :cy="view.y(view.point.v[line.k])" r="10" opacity=".2"/>
            <circle :cx="view.x(view.index)" :cy="view.y(view.point.v[line.k])" r="4" stroke="#fff"/>
          </g>
        </svg>
        <div class="row wrap foot">
          <span>{{cursor==null?"当前":"指针"}} {{clock(view.point.t)}}</span>
          <span class="right">分钟走势 · 末点同步回放 · 午休折叠</span>
        </div>
      </div>
    </div>
    <p v-else>{{raw && "message" in raw?raw.message:"正在汇总逐笔买卖金额…"}}</p>
    <small>按主动买入、主动卖出成交额估算流入和流出，净额为两者之差。未分类成交不计入，同一股票可计入多个板块。</small>
  </section>
</template>
<style scoped>
.sector-flow{margin:12px 0}
.sector-flow input{width:146px}
.flow-body{display:grid;grid-template-columns:minmax(450px,38%) minmax(0,1fr);gap:16px;margin:14px 0 10px}
.flow-list{overflow:auto;min-width:0}
.flow-list td,.flow-list th{padding:5px 6px;white-space:nowrap;text-align:right}
.flow-list td:first-child,.flow-list th:first-child{text-align:left}
.flow-list td svg{display:block;margin-left:auto}
.flow-list tr{cursor:pointer}
.flow-list .link{max-width:116px;display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;padding:3px 0}
.flow-list .picked td,.flow-list tr:hover td{background:var(--selected)}
.flow-list .picked td:first-child{box-shadow:inset 3px 0 var(--link)}
.pager{margin-top:8px}
.flow-plot{padding:18px 22px;border-radius:14px;background:radial-gradient(ellipse at 85% 0%,#18395b,transparent 66%),#0c182b;color:#edf6ff;display:flex;flex-direction:column;justify-content:space-between;min-width:0}
.flow-plot strong{font-size:19px}
.flow-plot span{font-size:12px;color:#adbed4}
.flow-plot button{background:#1e3651;color:#e4f2ff;border-color:#3e5876;font-size:12px}
.numbers{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:14px 0}
.numbers b{font-size:clamp(16px,1.65vw,26px);display:block;line-height:1.5}
.numbers span{color:inherit}
.main-chart{width:100%;max-height:310px;cursor:crosshair;touch-action:pan-y}
.main-chart text{fill:#a6bcd3;font-size:14px}
.glow{filter:drop-shadow(0 0 5px currentColor)}
.foot{margin-top:8px}
@media(max-width:1100px){.flow-body{grid-template-columns:minmax(0,1fr)}.flow-plot{order:-1}.flow-list{max-height:330px}}
@media(max-width:600px){.flow-plot{padding:12px}.numbers{gap:4px}.numbers b{font-size:14px}.main-chart text{font-size:20px}}
</style>
