<script setup lang="ts">
import {computed,ref,watch} from "vue";
import {clock,color,pct,tradeCount,useReplay,type Quote,type SectorFocus} from "./replay";
const props=defineProps<{data:SectorFocus;members:Quote[]}>();
const r=useReplay();
const sequence=computed(()=>props.members.filter(x=>x.first!=null).sort((a,b)=>a.first!-b.first! || a.stock_code.localeCompare(b.stock_code)));
const simultaneous=computed(()=>sequence.value.filter(x=>x.earliest).length>1);
const link=computed(()=>props.members.find(x=>x.stock_code===r.code));
const roles=computed(()=>{
  const all=props.members;
  const top=(key:"amount"|"pct_change")=>all.reduce<Quote|undefined>((a,b)=>{
    const v=b[key];
    if(v==null || (key==="amount" && !v)) return a;
    return !a || v>a[key]! || (v===a[key] && b.stock_code<a.stock_code) ? b:a;
  },undefined);
  const p=all.find(x=>x.stock_code===props.data.pioneer);
  const g=top("pct_change"),m=top("amount");
  return [
    {title:"封板先锋",row:p,value:p?.first!=null?clock(p.first):""},
    {title:"涨幅第一",row:g,value:g?pct(g.pct_change):""},
    {title:"成交额第一",row:m,value:m?money(m.amount!):""}
  ];
});
const money=(v:number)=>v>=1e8?(v/1e8).toFixed(2)+" 亿":(v/1e4).toFixed(1)+" 万";
const x=(t:number)=>Math.max(0,Math.min(1000,(t-33900-Math.min(5340,Math.max(t-41460,0)))*1000/14760));
const points=computed(()=>{
  const tape=link.value?r.tape:undefined;
  return props.data.curve.map(([at,sector,breadth,n])=>{
    const i=tape?tradeCount(tape.times,at)-1:-1;
    const stock=tape && tape.close>0 && i>=0?(tape.prices[i]/tape.close-1)*100:null;
    return {at,sector,breadth,n,stock,x:x(at)};
  });
});
const extent=computed(()=>Math.max(1,Math.ceil(Math.max(...points.value.map(p=>Math.max(Math.abs(p.sector),Math.abs(p.stock??0)))))));
const y=(v:number)=>100-92*v/extent.value;
const traces=computed(()=>[
  {ink:"var(--link)",coords:points.value.map(p=>p.x+","+y(p.sector)).join(" ")},
  {ink:"var(--amber)",coords:points.value.filter(p=>p.stock!=null).map(p=>p.x+","+y(p.stock!)).join(" ")}
]);
const hover=ref<number>();
watch(()=>r.code,()=>hover.value=undefined);
const point=computed(()=>hover.value==null?points.value.at(-1):points.value.length?points.value.reduce((a,b)=>
  Math.abs(b.x-hover.value!)<=Math.abs(a.x-hover.value!)?b:a):undefined);
function move(e:MouseEvent){
  const b=(e.currentTarget as SVGElement).getBoundingClientRect();
  const pos=1000*(e.clientX-b.left)/b.width;
  hover.value=pos<=(points.value.at(-1)?.x??0)+1?pos:undefined;
}
function seek(e:MouseEvent){
  move(e);
  if(hover.value!=null && point.value) r.seek(point.value.at);
  hover.value=undefined;
}
</script>
<template>
  <section class="focus-sector">
    <div class="roles">
      <button v-for="item in roles" :key="item.title" :disabled="!item.row" :class="{active:item.row?.stock_code===r.code}"
        @click="item.row && r.select(item.row.stock_code)">
        <small>{{ item.title }}</small><b>{{ item.row?.stock_name || "暂无" }}</b><span>{{ item.value }}</span>
      </button>
    </div>
    <div class="row wrap phases">
      <b>板块成交额 {{ money(data.amount) }}</b>
      <button v-for="p in data.phases" :key="p.at" :class="p.label==='分歧'?'down':'up'"
        :title="'等权涨幅变化 '+p.gain+' 个百分点 · 上涨占比变化 '+p.spread+' 个百分点'" @click="r.seek(p.at)">
        {{ clock(p.at).slice(0,5) }} {{ p.label }}
      </button>
      <small v-if="!data.phases.length">暂无阶段信号</small>
    </div>
    <details v-if="sequence.length" class="sequence">
      <summary>触板顺序 · {{ sequence.length }} 只触板 · {{ sequence.filter(x=>x.sealed).length }} 只仍封板 · {{ sequence.filter(x=>!x.sealed).length }} 只炸板未封</summary>
      <small>按首次触板时间分组，同秒不区分先后。先触板不代表带动其他股票。</small>
      <div class="scroll">
        <div class="row wrap" v-for="x in sequence" :key="x.stock_code">
          <b>{{ x.earliest ? (simultaneous?"并列最早":"最早触板") : "后续触板" }}</b>
          <button class="link" @click="r.select(x.stock_code)">{{ x.stock_name }}</button>
          <button class="link" @click="r.select(x.stock_code);r.seek(x.first!)">{{ clock(x.first!) }}</button>
          <span :class="x.sealed?'up':'down'">{{ x.sealed?(x.breaks?"已回封":"仍封板"):"炸板未封" }}</span>
          <button class="link" v-if="x.lastBreak!=null" @click="r.select(x.stock_code);r.seek(x.lastBreak)">最近炸板 {{ clock(x.lastBreak) }}</button>
        </div>
      </div>
    </details>
    <div v-if="point">
      <div class="row wrap">
        <b>{{ clock(point.at) }}</b>
        <b class="sector">{{ r.settings.sector }} {{ pct(point.sector) }}</b>
        <template v-if="point.stock!=null">
          <b class="stock-line">{{ link?.stock_name }} {{ pct(point.stock) }}</b>
          <span :class="color(point.stock-point.sector)">相差 {{ (point.stock-point.sector).toFixed(2) }} 个百分点</span>
        </template>
        <small v-else>{{ link?"该时点暂无个股报价":"点击成分股叠加分时" }}</small>
        <small>上涨占比 {{ point.breadth.toFixed(1) }}% · {{ point.n }} 只</small>
      </div>
      <div class="trace">
        <div class="scale"><small>+{{ extent }}%</small><small>0</small><small>−{{ extent }}%</small></div>
        <svg viewBox="0 0 1000 200" preserveAspectRatio="none" role="img" aria-label="个股与板块等权涨幅对比"
          @pointermove="move" @pointerleave="hover=undefined" @click="seek">
          <path v-for="h in [8,54,100,146,192]" :key="h" :d="'M0 '+h+' H1000'" :stroke="h===100?'var(--muted)':'var(--line)'" stroke-dasharray="4 3"/>
          <path d="M512 8 V192" stroke="var(--line)"/>
          <polyline v-for="line in traces" :key="line.ink" :points="line.coords" fill="none" :stroke="line.ink" stroke-width="2" vector-effect="non-scaling-stroke"/>
          <path :d="'M'+point.x+' 0 V200'" stroke="var(--muted)" stroke-dasharray="4 3"/>
          <circle :cx="point.x" :cy="y(point.sector)" r="4" fill="var(--link)"/>
          <circle v-if="point.stock!=null" :cx="point.x" :cy="y(point.stock)" r="4" fill="var(--amber)"/>
        </svg>
        <div class="axis"><small>09:25</small><small>10:30</small><small>11:30 / 13:00</small><small>14:00</small><small>15:00</small></div>
      </div>
    </div>
    <details><summary>分钟采样 · 点击回看 · 查看角色和阶段口径</summary>
      <p>板块按当前分类中各时点已有成交的股票等权计算。成交额为逐笔价格 × 成交手数 × 100 的累计估算。先锋取仍处于估算涨停价且最早触板的个股，不判断带动关系。</p>
      <p>每 5 分钟比较一次，至少 3 只，午后重新取基准。涨幅增加 ≥0.5 个百分点且上涨占比 ≥50% 标为启动。启动后上涨占比增加 ≥10 个百分点且均涨幅走高为扩散。均涨幅减少 ≥0.5 或上涨占比减少 ≥15 个百分点为分歧。分歧后再次达到启动条件为回流。</p>
    </details>
  </section>
</template>
<style scoped>
.focus-sector{margin:12px 0;border:1px solid var(--line);border-radius:10px;padding:12px}
.roles{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:8px}
.roles button{display:flex;gap:8px;align-items:center;flex-wrap:wrap;padding:10px}
.roles span{margin-left:auto}
.phases{margin:10px 0}
.trace{position:relative;padding-left:46px}
.scale{position:absolute;top:0;left:0;height:174px;display:flex;flex-direction:column;justify-content:space-between}
svg{display:block;width:100%;height:174px;cursor:crosshair}
.axis{display:flex;justify-content:space-between}
.sector{color:var(--link)}.stock-line{color:var(--amber)}
details{margin-top:10px;color:var(--muted);font-size:13px}
summary{cursor:pointer}
.sequence{padding:9px;background:var(--soft);margin-bottom:10px}
.sequence .scroll{max-height:170px}
</style>
