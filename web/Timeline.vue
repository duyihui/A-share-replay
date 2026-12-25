<script setup lang="ts">
import {computed,ref,watch,onUnmounted} from "vue";
import {api,clock,kinds,seconds,useReplay,type TimelineRow} from "./replay";
import {training} from "./training";
const r=useReplay(),s=r.settings;
const data=computed(()=>r.frame?.timeline);
const busy=ref(false), message=ref(""), report=ref("");
const blind=computed(()=>training.enabled && training.blind);
const disabled=computed(()=>busy.value || !r.synced || r.loading || r.preview!=null);
const signature=computed(()=>JSON.stringify([r.eventQuery(),blind.value]));
let version=0;
function reset(){
  version++;
  busy.value=false;
  message.value="";
  report.value="";
}
watch(signature,reset,{flush:"sync"});
onUnmounted(reset);
function go(at:number,code=""){
  s.event_page=0;
  r.seek(at);
  if(code) void r.select(code);
}
async function action(name:"next"|"report"){
  if(disabled.value || r.playing || (name==="next" && blind.value)) return;
  const id=++version;
  busy.value=true;
  message.value="";
  try{
    const result=await api("timeline/"+name,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(r.eventQuery())});
    if(id!==version || !r.synced || r.playing) return;
    if(name==="next"){
      if(result.at==null || result.at>seconds(r.end)) message.value="回放结束前没有下一事件";
      else go(result.at);
    }else report.value=result.text;
  }catch{if(id===version) message.value="读取失败，请确认已启动新版服务后重试";}
  finally{if(id===version) busy.value=false;}
}
watch(()=>!!data.value && r.synced && !r.playing && r.now===54000 && !blind.value,ready=>{
  if(ready && !report.value && !busy.value) void action("report");
},{immediate:true});
function download(){
  const link=document.createElement("a");
  link.href=URL.createObjectURL(new Blob(["﻿",report.value],{type:"text/plain;charset=utf-8"}));
  link.download="市场复盘-"+r.day+"-"+clock(r.now).replaceAll(":","")+".txt";
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),1000);
}
function sector(row:TimelineRow){
  go(row[0],row[3]);
  r.linkedSector=row[4];
  r.section="板块排行";
  s.sector=row[4];
}
</script>
<template>
  <section class="timeline">
    <div class="row wrap">
      <select aria-label="时间线分类方式" v-model="s.kind"><option v-for="(label,key) in kinds" :value="key">{{ label }}</option></select>
      <button v-for="v in ['重点','全部','情绪','板块','停板','涨速']" :class="{active:s.event_filter===v}" @click="s.event_filter=v">{{ v }} {{ data?.counts[v]??'—' }}</button>
    </div>
    <div class="row wrap">
      <button :disabled="disabled || data?.previous==null" @click="go(data!.previous!)">上一事件</button>
      <button :disabled="disabled || r.playing || blind" @click="action('next')">下一事件</button>
      <b>{{ clock(r.now) }}</b>
      <button class="right" :disabled="disabled || r.playing" @click="action('report')">{{ report?"重新生成":"生成市场报告" }}</button>
      <button v-if="report" @click="download">下载 TXT</button>
      <button v-if="report" @click="report=''">收起报告</button>
    </div>
    <small>普通回放在本页收盘时自动生成报告。重点包含情绪转折和板块共振。近 {{ s.window }} 分钟同板块至少 3 只涨幅达 {{ s.threshold }}%，按分钟记录首次达标，回落后可再触发。停板及涨速沿用异动过滤设置，按历史重算。</small>
    <p v-if="message || busy || blind || r.playing">{{ message || (busy?'正在读取…':blind?'盲盘训练禁用下一事件。':'暂停后可跳至下一事件或生成报告。') }}</p>
    <pre v-if="report">{{ report }}</pre>
    <template v-if="data">
      <div class="row wrap">
        <small>同秒合并跳转 · 最新时间在前 · {{ data.total }} 条</small>
        <button class="right" :disabled="!data.page || disabled" @click="s.event_page=data.page-1">较新</button>
        <small>{{ data.page+1 }} / {{ Math.max(1,Math.ceil(data.total/50)) }}</small>
        <button :disabled="(data.page+1)*50>=data.total || disabled" @click="s.event_page=data.page+1">较早</button>
      </div>
      <div class="scroll" v-if="data.rows.length" :key="s.event_filter+data.page">
        <table><thead><tr><th>回看</th><th>事件</th><th>板块 / 个股</th><th>详情</th></tr></thead>
          <tbody><tr v-for="(v,i) in data.rows" :key="i" :class="{selected:v[0]===r.now}">
            <td><button class="link" @click="go(v[0],v[3])">{{ clock(v[0]) }}</button></td>
            <td>{{ v[2] }}</td>
            <td><button v-if="v[4]" class="link" @click="sector(v)">{{ v[4] }} · </button>
              <button v-if="v[3]" class="link" @click="r.select(v[3])">{{ r.names[v[3]]||v[3] }}</button>
              <span v-else>全市场</span></td><td>{{ v[5] }}</td>
          </tr></tbody>
        </table>
      </div>
      <p v-else>截至当前时刻暂无该类事件</p>
    </template>
    <p v-else>正在建立时间线…</p>
  </section>
</template>
<style scoped>
.timeline{margin-top:12px}
.timeline>small{display:block;margin:10px 0}
pre{font:inherit;white-space:pre-wrap;line-height:1.8;max-height:390px;overflow:auto;background:var(--soft);padding:15px;border-radius:10px}
td,th{white-space:nowrap}
</style>
