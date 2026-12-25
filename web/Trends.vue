<script setup lang="ts">
import { computed, ref } from "vue";
import { useReplay, color, pct } from "./replay";
const r = useReplay(),
  span = ref(5),
  group = ref("昨日涨停");
const points = computed(() =>
  (r.frame?.trends ?? [])
    .slice(-span.value)
    .map((x) => ({ ...x, ...x.groups[group.value] })),
);
const valid = computed(() => points.value.filter((x) => x.n));
const average = computed(
  () =>
    valid.value.reduce((sum, x) => sum + (x.mean ?? 0), 0) / valid.value.length,
);
const scale = computed(() =>
  Math.max(1, ...valid.value.map((x) => Math.abs(x.mean ?? 0))),
);
</script>
<template>
  <section v-if="points.length">
    <div class="row wrap">
      <b>历史收盘 · 次日表现</b>
      <select aria-label="历史分组" v-model="group">
        <option>昨日涨停</option>
        <option>首板</option>
        <option>连板</option>
      </select>
      <button
        v-for="n in [5, 10, 20]"
        :key="n"
        :class="{ active: n === span }"
        @click="span = n"
      >
        {{ n }}日
      </button>
      <span>有效 {{ valid.length }} / {{ span }} 日</span>
      <b v-if="valid.length" :class="color(average)">日均 {{ pct(average) }}</b>
    </div>
    <small
      >仅取回放日前的交易日，按上一交易日分组（2024–2026
      年外按工作日估算），统计次日相对昨收涨幅，各有效日等权。日线覆盖不足
      80%不跨日拼接。回封需逐笔确认，仅在下方展示。</small
    >
    <div class="strip">
      <div
        v-for="x in points"
        :key="x.day"
        :title="x.day + ' · 有效日线 ' + x.coverage + ' 只'"
      >
        <b>{{ x.day.slice(5) }}</b>
        <div class="plot">
          <i
            v-if="x.mean != null"
            :style="{
              height: (Math.abs(x.mean) / scale) * 48 + '%',
              bottom: x.mean >= 0 ? '50%' : 'auto',
              top: x.mean < 0 ? '50%' : 'auto',
              background: x.mean >= 0 ? '#e45e53' : '#22ad87',
            }"
          />
        </div>
        <strong v-if="x.mean != null" :class="color(x.mean)">{{
          pct(x.mean)
        }}</strong>
        <span v-else>{{
          !x.valid
            ? "缺数据"
            : group !== "昨日涨停" && !x.classified
              ? "板数未知"
              : "无样本"
        }}</span>
        <small v-if="x.n">{{ x.n }}只 · 涨{{ x.win }}%</small>
      </div>
    </div>
  </section>
</template>
<style scoped>
section {
  margin: 14px 0;
}
small {
  display: block;
  line-height: 1.7;
  margin: 6px 0;
}
.strip {
  display: flex;
  overflow: auto;
  gap: 4px;
}
.strip > div {
  flex: 1 0 96px;
  text-align: center;
  font-size: 12px;
}
.plot {
  height: 64px;
  position: relative;
  background: linear-gradient(
    transparent 49%,
    #8595a855 49%,
    #8595a855 51%,
    transparent 51%
  );
}
i {
  position: absolute;
  width: 25%;
  left: 37.5%;
}
</style>
