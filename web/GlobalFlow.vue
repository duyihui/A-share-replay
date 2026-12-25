<script setup lang="ts">
import {computed,ref,nextTick,onMounted,onBeforeUnmount} from "vue";
import {clock,kinds,useReplay,type Kind} from "./replay";
import {desk} from "./desk";
const r=useReplay(),s=r.settings;
const data=computed(()=>r.frame?.flow?.overview);
const root=ref<HTMLElement>(), width=ref(1000), hover=ref("");
const resize=new ResizeObserver(([entry])=>width.value=Math.max(620,Math.floor(entry.contentRect.width)));
onMounted(()=>resize.observe(root.value!));
onBeforeUnmount(()=>resize.disconnect());
function choose(k:Kind){
  s.flow_kind=k;s.flow_name="";s.flow_page=0;s.flow_search="";
}
async function detail(name:string){
  s.flow_name=name;s.flow_search=name;s.flow_page=0;desk.showFlow=true;
  await nextTick();
  document.querySelector(".sector-flow")?.scrollIntoView({behavior:"smooth",block:"nearest"});
}
const money=(v:number)=>(v>0?"+":"")+(Math.abs(v)>=1e8?(v/1e8).toFixed(2)+"亿":Math.abs(v)>=1e4?(v/1e4).toFixed(1)+"万":String(v));
const warm=["#ad2926","#d44827","#b86809","#da8912","#977211","#a74c6c","#b76c49","#90782f","#c25837","#a44b12"];
const cool=["#00634e","#058668","#09928d","#2279b5","#405eaa","#547489","#187389","#557381","#147b67","#416fab"];
const ticks=[34200,36000,37800,39600,41400,48600,50400,52200,54000];
const chart=computed(()=>{
  const d=data.value;
  if(!d?.lines.length) return null;
  const w=width.value,h=Math.max(452,s.flow_limit*48+64),left=78,right=w-250,bottom=h-38;
  const x=(t:number)=>left+(right-left)*Math.max(0,t-34200-Math.min(5400,Math.max(0,t-41400)))/14400;
  const values=d.lines.flatMap(l=>l.values);
  const high=Math.max(0,...values),low=Math.min(0,...values);
  const rough=Math.max(1,(high-low)/8),base=10**Math.floor(Math.log10(rough));
  const step=base*([1,2,2.5,5,10].find(n=>n*base>=rough)??10);
  const top=Math.max(1,Math.ceil(high/step)),down=Math.max(1,Math.ceil(-low/step));
  const y=(v:number)=>18+(bottom-18)*(top-v/step)/(top+down);
  const grid=Array.from({length:top+down+1},(_,i)=>(top-i)*step);
  const end=x(d.times.at(-1)!);
  let up=0,dn=0;
  const lines=d.lines.map(l=>{
    const amount=l.values.at(-1)!, rank=amount>0?up++:dn++;
    const shade=(amount>0?warm:cool)[rank];
    const path=l.values.map((v,i)=>(i?"L":"M")+x(d.times[i]).toFixed(1)+" "+y(v).toFixed(1)).join(" ");
    return {name:l.name,amount,rank,shade,path,py:y(amount),label:y(amount)};
  }).sort((a,b)=>b.amount-a.amount);
  // Keep each connector in order and reserve a readable line for crowded labels.
  const gap=21, clusters:{sum:number;size:number}[]=[];
  lines.forEach((line,i)=>{
    const block={sum:line.py-i*gap,size:1};
    while(clusters.length){
      const prev=clusters.at(-1)!;
      if(prev.sum/prev.size<=block.sum/block.size) break;
      block.sum+=prev.sum;block.size+=prev.size;clusters.pop();
    }
    clusters.push(block);
  });
  let index=0;
  for(const block of clusters){
    const start=Math.max(18,Math.min(bottom-gap*(lines.length-1),block.sum/block.size));
    for(let j=0;j<block.size;j++,index++) lines[index].label=start+gap*index;
  }
  return {w,h,x,y,grid,lines,end,bottom,right,left,zero:y(0)};
});
</script>
<template>
  <section class="panel global-flow">
    <div class="row wrap">
      <h2>资金实时分时流向</h2>
      <button v-for="(label,k) in kinds" :key="k" :class="{active:s.flow_kind===k}" @click="choose(k)">{{label}}</button>
      <select v-model.number="s.flow_limit" aria-label="全局资金流数量">
        <option v-for="n in [5,8,10]" :key="n" :value="n">流入 / 流出各前 {{n}}</option>
      </select>
      <button class="right" aria-label="移除全局资金流" @click="desk.showOverview=false">移除 ×</button>
    </div>
    <div v-if="data" class="row wrap summary">
      <b>{{clock(data.times.at(-1)!)}}</b>
      <span class="up">净流入 {{data.positive}} 个{{kinds[data.kind]}}</span>
      <span class="down">净流出 {{data.negative}} 个{{kinds[data.kind]}}</span>
      <small class="right">悬停突出走势 · 点击线尾查看板块详情</small>
    </div>
    <div ref="root" class="canvas">
      <svg v-if="chart" :width="chart.w" :height="chart.h" role="img" aria-label="全局板块净资金分时流向" @mouseleave="hover=''">
        <defs>
          <linearGradient id="positive-flow" x2="0" y2="1"><stop stop-color="#ed7763" stop-opacity=".12"/><stop offset="1" stop-color="#ed7763" stop-opacity=".01"/></linearGradient>
          <linearGradient id="negative-flow" x2="0" y2="1"><stop stop-color="#06a17b" stop-opacity=".01"/><stop offset="1" stop-color="#06a17b" stop-opacity=".12"/></linearGradient>
        </defs>
        <rect :x="chart.left" y="18" :width="chart.right-chart.left" :height="chart.zero-18" fill="url(#positive-flow)"/>
        <rect :x="chart.left" :y="chart.zero" :width="chart.right-chart.left" :height="chart.bottom-chart.zero" fill="url(#negative-flow)"/>
        <g v-for="v in chart.grid" :key="v">
          <path :d="'M'+chart.left+' '+chart.y(v)+' H'+chart.right" :stroke="v?'var(--line)':'var(--muted)'" :stroke-dasharray="v?'3 4':'none'"/>
          <text :x="chart.left-9" :y="chart.y(v)+4" text-anchor="end">{{v?money(v).replace(/\.0+(亿|万)/,"$1"):"0"}}</text>
        </g>
        <g v-for="t in ticks" :key="t">
          <template v-if="chart.w>850 || t%3600===1800 || t===54000">
            <path :d="'M'+chart.x(t)+' 18 V'+chart.bottom" stroke="var(--line)" stroke-dasharray="3 5"/>
            <text :x="chart.x(t)" :y="chart.bottom+23" text-anchor="middle">{{t===41400?"11:30/13:00":clock(t).slice(0,5)}}</text>
          </template>
        </g>
        <g v-for="l in chart.lines" :key="l.name" class="trace-line"
          :class="{dim: hover && hover!==l.name && chart.lines.some(line=>line.name===hover)}"
          :style="{color:l.shade}" @mouseenter="hover=l.name" @mouseleave="hover=''" @click="detail(l.name)">
          <title>{{l.name}} {{money(l.amount)}}</title>
          <path :d="l.path" stroke="transparent" stroke-width="9" fill="none"/>
          <path :d="l.path" stroke="currentColor" :stroke-width="hover===l.name?3.8:l.rank===0?2.8:1.7" fill="none" stroke-linejoin="round"/>
          <circle :cx="chart.end" :cy="l.py" r="3" fill="currentColor"/>
          <path :d="'M'+chart.end+' '+l.py+' L'+(chart.end+23)+' '+l.label" stroke="currentColor" opacity=".55"/>
          <g class="end-label" role="button" tabindex="0" :aria-label="'查看资金流 '+l.name" @keydown.enter.stop="detail(l.name)">
            <rect :x="chart.end+23" :y="l.label-10" width="223" height="20" rx="4" fill="var(--panel)" :opacity="hover===l.name?1:.84"/>
            <text :x="chart.end+27" :y="l.label+4">{{l.name.length>10?l.name.slice(0,9)+"…":l.name}}</text>
            <text :x="chart.end+243" :y="l.label+4" text-anchor="end">{{money(l.amount)}}</text>
          </g>
        </g>
      </svg>
      <p v-else>{{data?"当前尚无非零净流入或净流出":r.frame?.flow && "message" in r.frame.flow?r.frame.flow.message:"正在汇总全市场板块…"}}</p>
    </div>
    <small>按当前净额排名，累计主动买入减主动卖出，含开盘集合竞价。未分类成交不计入，板块成分可能重叠。仅显示截至回放时刻的走势。</small>
  </section>
</template>
<style scoped>
.global-flow{margin:12px 0}
.summary{margin:14px 0 0}
.canvas{overflow-x:auto;margin:6px 0}
svg{display:block}
text{fill:var(--muted);font-size:12px}
.end-label text{fill:currentColor;font-size:13px;font-weight:600}
.trace-line{cursor:pointer;transition:opacity .12s}
.trace-line.dim{opacity:.19}
:global([data-theme=dark]) .trace-line{filter:brightness(1.65) saturate(.78)}
:global([data-theme=dark]) .end-label rect{fill:#0b121d}
</style>
