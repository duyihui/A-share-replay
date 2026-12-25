<script setup lang="ts">
import Batch from "./Batch.vue";
import {exportReport,type Preset,type Signal,type Report} from "./strategyReport";
import {computed,ref,watch} from "vue";
import {api,clock,color,kinds,pct,useReplay} from "./replay";
const props=defineProps<{dirty:boolean}>();
const emit=defineEmits(["loaded"]);
const r=useReplay(), s=r.settings;
const currentRules=computed<Preset>(()=>({name:"当前条件",rules:s.rules,kind:s.kind,source:s.source,window:r.eventQuery().window}));
const key="replay.strategies.v1";
const presets=ref<Preset[]>([]), name=ref(""), selected=ref(""), message=ref("");
const here=computed(()=>presets.value.find(p=>p.name===selected.value));
let writable=true;
try{
  const list=JSON.parse(localStorage.getItem(key)??"[]");
  if(!Array.isArray(list)||!list.every(p=>typeof p?.name==="string" && Object.prototype.hasOwnProperty.call(kinds,p.kind)
    && ["checked","eastmoney","iwencai"].includes(p.source) && Number.isInteger(p.window)
    && p.window>=1 && p.window<=30 && typeof p.rules?.keyword==="string" && p.rules.keyword.length<=40
    && typeof p.rules.exclude_st==="boolean" && (p.rules.volume==null||p.rules.volume>=0)
    && ["low","high","speed","volume"].every(k=>p.rules[k]===null||Number.isFinite(p.rules[k])))) throw Error();
  presets.value=list;
}catch{writable=false;message.value="本地策略读取失败，已保留原数据";}
function persist(next:Preset[],value:string){
  try{
    localStorage.setItem(key,JSON.stringify(next));
    presets.value=next;selected.value=value;name.value=value;
    message.value=value?"已保存到本机浏览器":"已删除模板";
  }catch{message.value="保存失败，请检查浏览器存储空间";}
}
function save(){
  const label=name.value.trim();
  if(!label || props.dirty || !writable) return;
  if(presets.value.some(p=>p.name===label) && !confirm("覆盖已有策略「"+label+"」？")) return;
  persist([...presets.value.filter(p=>p.name!==label),{name:label,rules:{...s.rules},
    kind:s.kind,source:s.source,window:r.eventQuery().window}],label);
}
function remove(){
  if(here.value && confirm("删除策略「"+selected.value+"」？"))
    persist(presets.value.filter(p=>p.name!==selected.value),"");
}
function load(){
  const p=here.value;
  if(!p) return;
  Object.assign(s,{rules:{...p.rules},kind:p.kind,source:p.source,window:p.window});
  name.value=p.name;message.value="已应用 "+p.name;emit("loaded");
}
const horizon=ref(15), busy=ref(false), report=ref<Report>(), error=ref("");
const search=ref(""),page=ref(0);
const rows=computed(()=>report.value?.rows.filter(x=>x.code.includes(search.value)||(r.names[x.code]??"").includes(search.value))??[]);
watch(search,()=>page.value=0);
let version=0;
watch([()=>r.day,()=>r.now,()=>r.playing,()=>r.synced,()=>s.rules,()=>s.source,()=>s.kind,()=>s.window,horizon,()=>props.dirty],()=>{
  version++;report.value=undefined;error.value="";
});
async function run(){
  const current=++version;
  busy.value=true;report.value=undefined;error.value="";page.value=0;search.value="";
  try{
    const data=await api("backtest",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({...r.eventQuery(),rules:s.rules,horizon:horizon.value})});
    if(current===version) report.value=data;
  }catch{if(current===version) error.value="回测失败，请检查行情数据后重试";}
  finally{busy.value=false;}
}
function review(row:Signal){
  r.seek(row.at);
  void r.select(row.code);
}
</script>
<template>
  <details class="strategy">
    <summary>策略模板与信号回测</summary>
    <div class="row wrap">
      <input aria-label="策略名称" maxlength="32" placeholder="策略名称" v-model="name"/>
      <button :disabled="!writable||dirty||!name.trim()" @click="save">保存策略</button>
      <select aria-label="已存策略" v-model="selected" @change="message=''">
        <option value="">选择模板</option><option v-for="p in presets" :key="p.name">{{p.name}}</option>
      </select>
      <button :disabled="!here" @click="load">应用策略</button>
      <button :disabled="!here" @click="remove">删除策略</button>
      <small>{{message}}</small>
    </div>
    <small>模板保存已应用的筛选条件、分类、数据源和涨速窗口。修改条件后请先应用。</small>
    <div class="row wrap">
      <label>观察时长 <select v-model.number="horizon"><option v-for="n in [5,15,30]" :key="n" :value="n">{{n}} 分钟</option></select></label>
      <button class="active" :disabled="dirty||busy||r.playing||!r.synced||r.now<34200" @click="run">{{busy?"计算中…":"运行回测"}}</button>
      <small>{{r.day}} · {{r.playing?"暂停后可回测":r.now<34200?"开盘后可回测":"截至 "+clock(r.now)}}</small>
    </div>
    <small>从 09:30 起每 5 分钟采样，每股仅记首次匹配。比较信号价与观察期末最新成交价，跳过午休。胜率为已完成信号中上涨的占比，均值等权。未模拟成交、费用或可卖限制，不代表实盘收益。</small>
    <Batch :presets="presets" :active="currentRules" :horizon="horizon" :disabled="dirty||busy"/>
    <p v-if="error">{{error}}</p>
    <template v-if="report">
      <div class="row wrap result-summary">
        <button @click="exportReport([{day:r.day,preset:currentRules,report}],[],horizon,r.now)">导出单日报告</button>
        <b>信号 {{report.rows.length}} 只</b><span>已完成 {{report.completed}}</span>
        <b>胜率 {{report.completed?(report.wins*100/report.completed).toFixed(1)+"%":"—"}}</b>
        <b :class="color(report.mean??0)">平均涨跌 {{report.mean==null?"—":pct(report.mean)}}</b>
        <small>待观察 {{report.pending}} · 跨收盘或无新成交 {{report.missing}}</small>
      </div>
      <div v-if="report.rows.length" class="row wrap">
        <input v-model.trim="search" placeholder="搜索信号代码或名称"/>
        <button :disabled="!page" @click="page--">上一页</button>
        {{page+1}} / {{Math.max(1,Math.ceil(rows.length/30))}}
        <button :disabled="(page+1)*30>=rows.length" @click="page++">下一页</button>
        <small>点击时间回看，跳转后按新时间重新回测。</small>
      </div>
      <div class="scroll" v-if="rows.length">
        <table><thead><tr><th>首次信号</th><th>个股</th><th>信号价</th><th>随后 {{horizon}} 分钟</th></tr></thead>
          <tbody><tr v-for="x in rows.slice(page*30,page*30+30)" :key="x.code">
            <td><button class="link" @click="review(x)">{{clock(x.at)}}</button></td>
            <td>{{x.code}} {{r.names[x.code]}}</td><td>{{x.price.toFixed(2)}}</td>
            <td :class="color(x.ret??0)">{{x.ret==null?x.status:pct(x.ret)}}</td>
          </tr></tbody>
        </table>
      </div>
      <p v-else>暂无匹配信号</p>
    </template>
  </details>
</template>
<style scoped>
.strategy{border-block:1px solid var(--line);margin:10px 0;padding:10px 0}
summary{cursor:pointer;font-weight:600}
.row{margin:10px 0}
input,select{max-width:180px}
</style>
