<script setup lang="ts">
import { ref } from "vue";
import { lists, currentGroup, star } from "./desk";
import { useReplay, color, pct } from "./replay";
const r = useReplay();
const edit = ref(""), name = ref(""), error = ref("");
function begin(mode:string) {
  edit.value = mode;
  name.value = mode === "重命名" ? currentGroup.value.name : "";
  error.value = "";
}
function save() {
  const label = name.value.trim();
  if (!label || lists.groups.some((g,i) => g.name === label && (edit.value==="新建分组" || i!==lists.index))) {
    error.value = "请输入不重复的分组名";
    return;
  }
  if (edit.value==="新建分组") {
    lists.groups.push({name:label, codes:[]});
    lists.index = lists.groups.length-1;
  } else currentGroup.value.name = label;
  begin("");
}
function removeGroup() {
  if (!confirm("删除分组「"+currentGroup.value.name+"」及本组自选记录？其他分组不受影响。")) return;
  const old = lists.index;
  lists.index = 0;
  lists.groups.splice(old,1);
  begin("");
}
</script>
<template>
  <section class="panel watchlist">
    <div class="row wrap">
      <h2>自选股</h2>
      <select v-model.number="lists.index" aria-label="自选分组" @change="begin('')">
        <option v-for="(group,i) in lists.groups" :key="i" :value="i">{{ group.name }} · {{ group.codes.length }}</option>
      </select>
      <template v-if="!edit">
        <button @click="begin('新建分组')">新建分组</button>
        <button @click="begin('重命名')">重命名</button>
        <button v-if="lists.groups.length>1" @click="removeGroup">删除分组</button>
      </template>
      <form v-else @submit.prevent="save" class="row wrap">
        <input v-model="name" placeholder="分组名称" maxlength="20" aria-label="分组名称" @keydown.esc="begin('')" />
        <button type="submit">确定</button><button type="button" @click="begin('')">取消</button>
        <small v-if="error">{{error}}</small>
      </form>
      <small class="right">点榜单或分时图中的 ☆ 加入当前分组</small>
    </div>
    <div class="watch-items" v-if="currentGroup.codes.length">
      <div v-for="c in currentGroup.codes" :key="c" :class="{current:r.code===c}">
        <button class="watch-open" :disabled="!r.names[c]" @click="r.select(c)">
          <b>{{ r.names[c] || c }}</b> <small v-if="r.names[c]">{{ c }}</small>
          <span v-if="r.frame?.watchlist?.[c]" :class="color(r.frame.watchlist[c][1])">
            {{ r.frame.watchlist[c][0].toFixed(2) }}　{{ pct(r.frame.watchlist[c][1]) }}
          </span>
          <small v-else>{{ r.loading ? "加载中" : r.names[c] ? "暂无成交" : "当日无行情" }}</small>
        </button>
        <button class="star" :aria-label="'移出自选 '+c" @click="star(c)">★</button>
      </div>
    </div>
  </section>
</template>
