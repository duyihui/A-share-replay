<script setup lang="ts">
import Simulation from "./Simulation.vue";
import {computed,ref,shallowRef,onBeforeUnmount,watch} from "vue";
import {api,clock,color,pct,useReplay} from "./replay";
import {aggregate,exportReport,type Preset,type Entry} from "./strategyReport";

const props=defineProps<{presets:Preset[];active:Preset;horizon:number;disabled:boolean}>();
const r=useReplay();
const available=computed(()=>r.dates.merged.filter(d=>d<=r.day).sort().reverse());
const days=ref(available.value.slice(0,3)), names=ref<string[]>([]);
const plans=computed(()=>[props.active,...props.presets.filter(p=>names.value.includes(p.name))
  .map(p=>({...p,name:"模板 · "+p.name}))]);
const entries=shallowRef<Entry[]>([]), failed=ref<string[]>([]);
const groups=computed(()=>aggregate(entries.value));
const state=ref(""),running=ref(false);
let controller:AbortController|undefined;
function stop(){
  controller?.abort();
  controller=undefined;
  running.value=false;
  state.value="已停止，仅保留完整日期";
}
function reset(){
  stop();state.value="";entries.value=[];failed.value=[];
}
onBeforeUnmount(stop);
watch(available,()=>{days.value=available.value.slice(0,3);});
watch(()=>props.presets,()=>{names.value=names.value.filter(n=>props.presets.some(p=>p.name===n));});
watch([days,plans,()=>props.horizon,()=>props.disabled,()=>r.now,()=>r.playing,()=>r.day],reset,{deep:true});
async function run(){
  reset();
  const task=controller=new AbortController();
  const selected=[...days.value].sort().reverse(), second=r.now;
  const list=plans.value;
  running.value=true;
  for(const day of selected){
    const part:Entry[]=[];
    for(const preset of list){
      if(task.signal.aborted) return;
      state.value=day+" · "+preset.name;
      try{
        const report=await api("backtest",{method:"POST",signal:task.signal,
          headers:{"Content-Type":"application/json"},
          body:JSON.stringify({day,second,horizon:props.horizon,kind:preset.kind,source:preset.source,
            rules:preset.rules,window:preset.window})});
        if(task.signal.aborted) return;
        part.push({day,preset,report});
      }catch{
        if(task.signal.aborted) return;
        failed.value.push(day);
        break;
      }
    }
    if(part.length===list.length) entries.value=[...entries.value,...part];
  }
  state.value="已完成 "+(selected.length-failed.value.length)+" / "+selected.length+" 天";
  running.value=false;controller=undefined;
}
const rate=(wins:number,count:number)=>count?(100*wins/count).toFixed(1)+"%":"—";
</script>
<template>
  <details class="batch">
    <summary>多日回测与策略对比</summary>
    <small>选取最多 10 个已合并日期，每天仅统计到 {{clock(r.now)}}。按已完成信号等权汇总，失败日期对所有策略排除。</small>
    <div class="row wrap choices">
      <label v-for="d in available" :key="d"><input type="checkbox" v-model="days" :value="d"
        :disabled="running||(!days.includes(d)&&days.length>=10)"/>{{d}}</label>
      <small v-if="!available.length">暂无可用的合并行情</small>
    </div>
    <div class="row wrap choices">
      <b>当前条件</b>
      <label v-for="p in presets" :key="p.name"><input type="checkbox" v-model="names" :value="p.name"
        :disabled="running||(!names.includes(p.name)&&names.length>=3)"/>{{p.name}}</label>
      <small>{{presets.length?"最多加选 3 个模板":"保存策略后可在此加选对比"}}</small>
    </div>
    <div class="row wrap">
      <button v-if="running" @click="stop">停止批量回测</button>
      <button v-else :disabled="disabled||!days.length||!r.synced||r.playing||r.now<34200" @click="run">开始批量回测</button>
      <span>{{days.length}} 天 × {{plans.length}} 套 · {{horizon}} 分钟</span>
      <small role="status">{{state}}</small>
      <button v-if="entries.length&&!running" @click="exportReport(entries,failed,horizon,r.now)">导出对比报告</button>
    </div>
    <Simulation :days="days" :active="active" :disabled="disabled||running"/>
    <p v-if="failed.length">以下日期读取失败，已排除 {{failed.join("、")}}</p>
    <div class="scroll" v-if="groups.length">
      <table><thead><tr><th>策略</th><th>天数</th><th>信号</th><th>已完成</th><th>胜率</th><th>平均涨跌</th><th>待观察</th><th>无结果</th></tr></thead>
        <tbody><tr v-for="g in groups" :key="g.preset.name">
          <td>{{g.preset.name}}</td><td>{{g.days}}</td><td>{{g.total}}</td><td>{{g.completed}}</td>
          <td>{{rate(g.wins,g.completed)}}</td><td :class="color(g.mean??0)">{{g.mean==null?"—":pct(g.mean)}}</td>
          <td>{{g.pending}}</td><td>{{g.missing}}</td>
        </tr></tbody></table>
      <details><summary>逐日表现</summary>
        <table><thead><tr><th>日期</th><th>策略</th><th>信号</th><th>已完成</th><th>胜率</th><th>平均涨跌</th></tr></thead>
          <tbody><tr v-for="{day,preset,report} in entries" :key="day+preset.name">
            <td>{{day}}</td><td>{{preset.name}}</td><td>{{report.rows.length}}</td><td>{{report.completed}}</td>
            <td>{{rate(report.wins,report.completed)}}</td><td :class="color(report.mean??0)">{{report.mean==null?"—":pct(report.mean)}}</td>
          </tr></tbody></table>
      </details>
    </div>
  </details>
</template>
<style scoped>
.batch{margin:12px 0;border-block:1px solid var(--line);padding:10px 0}
summary{font-weight:600;cursor:pointer}
.row,summary{margin:8px 0}
.choices{max-height:110px;overflow:auto}
table{white-space:nowrap}
</style>
