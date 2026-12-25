<script setup lang="ts">
import {computed,shallowRef,watch,ref} from "vue";
import {api,clock,color,pct,tradeCount,useReplay,type Tape} from "./replay";
import type {Fill} from "./training";
const props=defineProps<{fill:Fill}>();
defineEmits(["close"]);
const r=useReplay(), tape=shallowRef<Tape>(), error=ref(false);
watch(()=>props.fill, async(f,_,cleanup)=>{
  const abort=new AbortController();
  cleanup(()=>abort.abort());
  tape.value=undefined;
  error.value=false;
  try {
    const data=await api("day/"+f.day+"/"+f.code,{signal:abort.signal});
    if(!abort.signal.aborted) tape.value=data;
  } catch { if(!abort.signal.aborted) error.value=true; }
},{immediate:true});
const until=computed(()=>props.fill.day===r.day?Math.min(54000,r.now):54000);
const report=computed(()=>{
  const t=tape.value,f=props.fill;
  if(!t) return;
  const first=tradeCount(t.times,f.at),end=tradeCount(t.times,until.value);
  if(first>=end) return;
  let high=first,low=first;
  for(let i=first+1;i<end;i++){
    if(t.prices[i]>t.prices[high]) high=i;
    if(t.prices[i]<t.prices[low]) low=i;
  }
  return [high,low,end-1].map((i,k)=>({
    label:["最高","最低","末笔"][k],time:t.times[i],price:t.prices[i],
    change:(Math.round(t.prices[i]*100)-f.price)*100/f.price
  }));
});
</script>
<template>
  <div class="review">
    <div class="row wrap"><b>{{ fill.name }} · {{ fill.side }} {{ (fill.price/100).toFixed(2) }}</b>
      {{ fill.day }} {{ clock(fill.at) }} → {{ clock(until) }}
      <button class="right" @click="$emit('close')">收起回顾</button>
    </div>
    <small v-if="error">无法读取该日分时行情</small>
    <small v-else-if="!tape">正在核对成交…</small>
    <small v-else-if="!report">此时段暂无后续成交</small>
    <div v-else class="row wrap">
      <span v-for="v in report" :key="v.label">{{ v.label }} {{ v.price.toFixed(2) }}
        <b :class="color(v.change)">{{ pct(v.change) }}</b> · {{ clock(v.time) }}</span>
    </div>
    <small>相对模拟成交价的当日后续波动，排除成交当秒，不计费用。{{ fill.side==="买入"?"未按持仓数量计算。":"正值表示卖出后继续上涨。" }}</small>
  </div>
</template>
<style scoped>.review {padding:8px 12px;border:1px solid var(--line);border-radius:8px;margin:6px 0}</style>
