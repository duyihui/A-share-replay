<script setup lang="ts">
import {computed,ref} from "vue";
import {useReplay,kinds,clock} from "./replay";
const r=useReplay(), s=r.settings;
const data=computed(()=>{
  const d=r.frame?.rotation;
  return d && d.kind===s.kind && d.source===s.source ? d : undefined;
});
const order=ref("当前"), search=ref("");
function delta(v:number[]){return v[v.length-1]-(v.at(-2)??v[0])}
const rows=computed(()=>{
  const list=data.value?.rows.filter(g=>g.name.includes(search.value.trim()))??[];
  if(order.value==="峰值") list.sort((a,b)=>Math.max(...b.values)-Math.max(...a.values));
  if(order.value==="净增") list.sort((a,b)=>delta(b.values)-delta(a.values));
  return list.slice(0,s.count);
});
function open(name:string){
  r.section="板块排行";
  s.sector=name;
}
</script>
<template>
  <div class="row wrap">
    <button v-for="(label,key) in kinds" :key="key" :class="{chosen:s.kind===key}" @click="s.kind=key">{{ label }}</button>
    <select aria-label="轮动排序" v-model="order"><option>当前</option><option>净增</option><option>峰值</option></select>
    <input aria-label="筛选轮动板块" placeholder="筛选板块" v-model="search" />
  </div>
  <p>按成交价估算封板家数，每 15 分钟采样并追加当前秒。净增相对上一列，峰值取已显示时点。点击时间回看，点击板块查看当前成分股。</p>
  <template v-if="data">
    <div v-if="rows.length" class="scroll rotation">
      <table>
        <thead><tr><th>板块</th><th>净增</th>
          <th v-for="(t,i) in data.points" :key="t"><button class="link" @click="r.seek(t)">{{ i===data.points.length-1?clock(t):clock(t).slice(0,5) }}</button></th>
        </tr></thead>
        <tbody><tr v-for="g in rows" :key="g.name">
          <td><button class="link" @click="open(g.name)">{{ g.name }}</button></td>
          <td :class="delta(g.values)>0?'up':delta(g.values)<0?'down':''">{{ delta(g.values)>0?'+':'' }}{{ delta(g.values) }}</td>
          <td v-for="(n,i) in g.values" :key="i" :style="{backgroundColor:n?'rgba(224,74,55,'+Math.min(.55,.07+n*.05)+')':''}">{{ n||'·' }}</td>
        </tr></tbody>
      </table>
    </div>
    <p v-else>采样时点暂无匹配的封板板块</p>
  </template>
  <p v-else>正在计算轮动…</p>
</template>
<style scoped>
.rotation {max-height:440px;overflow:auto}
.rotation td,.rotation th {text-align:center;white-space:nowrap;padding:7px}
.rotation tr>:first-child {position:sticky;left:0;background:Canvas;color:CanvasText;text-align:left;z-index:1}
.rotation thead tr>:first-child {z-index:3}
</style>
