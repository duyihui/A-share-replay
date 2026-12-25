<script setup lang="ts">
import Strategy from "./Strategy.vue";
import {computed,reactive,ref,watch} from "vue";
import {useReplay,defaultRules,kinds,pct,color,fmt,clock} from "./replay";
const r=useReplay(), s=r.settings;
const draft=reactive({...s.rules}), invalid=ref(false);
const fields={low:"最低涨幅 %",high:"最高涨幅 %",speed:"最低涨速 %",volume:"最低成交量（手）"};
function apply(){
  const next={...draft};
  for(const key of Object.keys(fields) as (keyof typeof fields)[]){
    if(typeof next[key]!=="number") next[key]=null;
  }
  invalid.value=next.low!=null && next.high!=null && next.low>next.high;
  if(!invalid.value){Object.assign(draft,next);s.rules=next;}
}
const result=computed(()=>r.frame?.screened), days=computed(()=>r.frame?.comparison??[]);
const alerts=ref<string[]>([]), at=ref(0);
let previous=new Set<string>(), last=-1;
watch(()=>[r.day,s.rules,s.kind,s.source,s.window],()=>{
  previous.clear();last=-1;alerts.value=[];
});
watch(result,value=>{
  if(!value) return;
  const now=r.frame!.second;
  if(now<=last || !r.playing) alerts.value=[];
  else if(last>=0){
    const added=value.codes.filter(c=>!previous.has(c));
    if(added.length){alerts.value=added;at.value=now;}
  }
  previous=new Set(value.codes);last=now;
},{immediate:true});
const query=ref(""), byChange=ref(false);
const groups=computed(()=>{
  const [current,prior]=days.value;
  if(!current) return [];
  return Object.entries(current.scores).filter(([name])=>name.includes(query.value.trim()))
    .map(([name,score])=>({name,score,delta:prior?.scores[name]==null?null:score-prior.scores[name]}))
    .sort((a,b)=>byChange.value?(b.delta??-101)-(a.delta??-101):b.score-a.score);
});
function sector(name:string){r.section="板块排行";s.sector=name;}
</script>
<template>
  <div class="row wrap">
    <button v-for="(label,key) in kinds" :key="key" :class="{active:key===s.kind}" @click="s.kind=key">{{label}}</button>
    <small>截至 {{clock(r.now)}}</small>
  </div>
  <template v-if="r.section==='条件选股'">
    <form class="row wrap" @submit.prevent="apply">
      <label v-for="(label,key) in fields" :key="key">{{label}}
        <input type="number" step="any" :min="key==='volume'?0:undefined" v-model.number="draft[key]" placeholder="不限"/>
      </label>
      <input aria-label="选股关键词" v-model.trim="draft.keyword" maxlength="40" :placeholder="'代码 / 名称 / '+kinds[s.kind]"/>
      <label><input type="checkbox" v-model="draft.exclude_st"/>排除 ST</label>
      <button type="submit" class="active">应用条件</button>
      <button type="button" @click="Object.assign(draft,defaultRules());apply()">恢复默认</button>
    </form>
    <small v-if="invalid">最低涨幅不能超过最高涨幅，仍显示上次结果。</small>
    <small v-else-if="JSON.stringify(draft)!==JSON.stringify(s.rules)">条件已修改，点击应用后更新结果。</small>
    <Strategy :dirty="invalid || JSON.stringify(draft)!==JSON.stringify(s.rules)" @loaded="Object.assign(draft,s.rules);invalid=false"/>
    <div class="row wrap" v-if="result">
      <b>匹配 {{result.codes.length}} 只</b>
      <small>按涨幅展示前 100 只 · 近 {{s.window}} 分钟涨速 · 播放时提示相邻快照新入选，快进可能跳过短暂信号</small>
    </div>
    <div v-if="alerts.length" class="row wrap screen-alert" role="status">
      {{clock(at)}} 新入选 {{alerts.length}} 只
      <button v-for="c in alerts.slice(0,6)" :key="c" @click="r.select(c)">{{r.names[c]||c}}</button>
    </div>
    <div class="scroll screen-results" v-if="result?.rows.length">
      <table><thead><tr><th>个股</th><th>涨幅</th><th>涨速</th><th>累计成交（手）</th></tr></thead>
        <tbody><tr v-for="[code,change,speed,volume] in result.rows" :key="code">
          <td><button class="link" @click="r.select(code)">{{code}} {{r.names[code]}}</button></td>
          <td :class="color(change)">{{pct(change)}}</td><td :class="color(speed??0)">{{speed==null?"—":pct(speed)}}</td><td>{{fmt(volume)}}</td>
        </tr></tbody></table>
    </div>
    <p v-else>{{result?"暂无匹配，可放宽条件":"正在筛选…"}}</p>
  </template>
  <template v-else>
    <div class="row wrap">
      <input v-model="query" placeholder="搜索板块"/>
      <button :class="{active:!byChange}" @click="byChange=false">当前强度</button>
      <button :disabled="days.length<2" :class="{active:byChange}" @click="byChange=true">强度变化</button>
    </div>
    <small>当前快照与此前最多 5 个收盘日对比，日期可能不连续。历史日线至少覆盖千只个股，统一按当前分类，每组至少 3 只。强度满分 100，上涨占比占 40 分，涨幅达 {{s.threshold}}% 的占比和平均涨幅各占 30 分。</small>
    <p v-if="days.length===1">暂无可用历史日线，仅显示当前快照。</p>
    <div class="scroll daily-strength" v-if="days.length">
      <table><thead><tr><th>{{kinds[s.kind]}}</th><th>较前次</th><th v-for="d in days" :key="d.day">{{d.day}}</th></tr></thead>
        <tbody><tr><td>全市场涨 / 跌</td><td>—</td><td v-for="d in days" :key="d.day"><span class="up">{{d.up}}</span> / <span class="down">{{d.down}}</span></td></tr>
          <tr v-for="g in groups" :key="g.name">
            <td><button class="link" @click="sector(g.name)">{{g.name}}</button></td>
            <td :class="color(g.delta??0)">{{g.delta==null?"—":(g.delta>0?"+":"")+g.delta.toFixed(1)}}</td>
            <td v-for="d in days" :key="d.day">{{d.scores[g.name]?.toFixed(1)??"—"}}</td>
          </tr></tbody></table>
      <p v-if="!groups.length">暂无匹配的板块</p>
    </div>
  </template>
</template>
<style scoped>
form {margin:10px 0}
input[type=number]{width:82px}
table{white-space:nowrap}
</style>
