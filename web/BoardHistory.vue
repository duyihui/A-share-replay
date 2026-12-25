<script setup lang="ts">
import {ref,computed} from "vue";
import {api,useReplay} from "./replay";
type Day={day:string;error?:string;first:string;breaks:number;sealed:boolean;last:string};
const r=useReplay(), open=ref(false), busy=ref(false), error=ref(false);
const rows=ref<Day[]>();
const valid=computed(()=>rows.value?.filter(d=>!d.error)??[]);
async function toggle(){
  open.value=!open.value;
  if(!open.value || busy.value || rows.value) return;
  busy.value=true;
  error.value=false;
  try { rows.value=await api("board-history/"+r.day+"/"+r.code); }
  catch {error.value=true;}
  finally {busy.value=false;}
}
</script>
<template>
  <div class="row wrap">
    <button :aria-expanded="open" @click="toggle">{{open?"收起历史":"涨停历史"}}</button>
    <template v-if="open">
      <small v-if="busy">正在核对历史逐笔…</small>
      <small v-else-if="error">读取失败，收起后可重试</small>
      <small v-else-if="!rows?.length">本地暂无更早的合并逐笔数据</small>
      <small v-else>有效 {{valid.length}} 天 · 触板 {{valid.filter(d=>d.first).length}} 天 · 炸板 {{valid.reduce((n,d)=>n+d.breaks,0)}} 次 · 最近 10 个可用日期内，按估算涨停价和实际记录统计</small>
    </template>
  </div>
  <div v-if="open && rows?.length" class="scroll board-history">
    <table><thead><tr><th>历史日期</th><th>首次触板</th><th>炸板次数</th><th>末笔时间</th><th>末笔状态</th></tr></thead>
      <tbody><tr v-for="d in rows" :key="d.day"><td>{{d.day}}</td>
        <td v-if="d.error" colspan="4">{{d.error}}</td>
        <template v-else><td>{{d.first||"—"}}</td><td>{{d.breaks}}</td><td>{{d.last}}</td>
          <td :class="{up:d.sealed}">{{d.sealed?"封板":d.first?"开板":"未触板"}}</td></template>
      </tr></tbody>
    </table>
  </div>
</template>
