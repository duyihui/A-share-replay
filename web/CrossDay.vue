<script setup lang="ts">
import { computed, ref } from "vue";
import { useReplay, clock } from "./replay";
const r = useReplay(),
  span = ref(5),
  search = ref(""),
  sort = ref("活跃天数"),
  phase = ref("");
const data = computed(() => {
  const d = r.frame?.cross;
  return d?.kind === r.settings.kind && d.source === r.settings.source
    ? d
    : null;
});
const rows = computed(() =>
  (data.value?.rows ?? [])
    .map((g) => {
      const values = g.values.slice(-span.value);
      return {
        ...g,
        values,
        active: values.filter((x) => x != null && x > 0).length,
        now: values[values.length - 1] ?? -1,
      };
    })
    .filter(
      (g) =>
        g.active &&
        g.name.includes(search.value.trim()) &&
        (!phase.value || phase.value === g.stage),
    )
    .sort(
      (a, b) =>
        (sort.value === "连续天数"
          ? b.run - a.run
          : sort.value === "今日封板"
            ? b.now - a.now
            : b.active - a.active) ||
        b.now - a.now ||
        b.run - a.run,
    ),
);
</script>
<template>
  <section v-if="data">
    <div class="row wrap">
      <b>{{ clock(data.at) }} · 封板轨迹</b>
      <button
        v-for="n in [5, 10, 20]"
        :key="n"
        :class="{ active: span === n }"
        @click="span = n"
      >
        {{ n }}日
      </button>
      <input
        v-model="search"
        placeholder="查找板块"
        aria-label="查找跨日板块"
      />
      <select v-model="sort" aria-label="跨日排序">
        <option>活跃天数</option>
        <option>连续天数</option>
        <option>今日封板</option>
      </select>
      <select v-model="phase" aria-label="跨日阶段">
        <option value="">全部阶段</option>
        <option
          v-for="v in [
            '启动',
            '延续',
            '加速',
            '分歧',
            '退潮',
            '回流',
            '沉寂',
            '待确认',
            '样本少',
          ]"
          :key="v"
        >
          {{ v }}
        </option>
      </select>
    </div>
    <p>
      历史有效 {{ data.coverage.slice(-span, -1).filter(Boolean).length }} /
      {{ span - 1 }} 日 · 今日已成交且昨收可信 {{ data.coverage[19] }} 只 ·
      {{ rows.length }} 个板块
    </p>
    <details>
      <summary>每格为封板数，今日随回放更新。查看口径</summary>
      按当前板块映射回看，历史采用日线收盘估算，今天取当前时点。2024–2026
      年跳过已公布休市日，其余年份按工作日估算，历史有效昨收覆盖不足当日回放股票数的
      80% 或板块不足 3 只均记为
      —，不跨缺口累计。活跃指至少一只封板，连续从今日倒数，最多 20 日。
      较昨日增加、持平、减少分别为加速、延续、分歧。由有到无为退潮，连续无封板为沉寂，由无到有为启动，前日有封板则记为回流。盘中状态会变化。
    </details>
    <div class="scroll" v-if="rows.length">
      <table>
        <thead>
          <tr>
            <th>板块</th>
            <th>阶段</th>
            <th>活跃</th>
            <th>连续</th>
            <th v-for="d in data.dates.slice(-span)" :key="d" :title="d">
              {{ d === r.day ? "今日" : d.slice(5) }}
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="g in rows" :key="g.name">
            <td>
              <button class="link" @click="r.settings.sector = g.name">
                {{ g.name }}
              </button>
            </td>
            <td>{{ g.stage }}</td>
            <td>{{ g.active }}</td>
            <td>{{ g.run }}</td>
            <td
              v-for="(v, i) in g.values"
              :key="i"
              :title="data.dates.slice(-span)[i]"
              :style="{
                background: v
                  ? 'rgba(232,85,65,' + Math.min(0.68, 0.1 + 0.09 * v) + ')'
                  : '',
              }"
            >
              {{ v ?? "—" }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-else>所选区间暂无匹配的封板板块。</p>
  </section>
  <p v-else>正在读取历史日线…</p>
</template>
<style scoped>
section {
  margin-top: 12px;
}
input {
  width: 105px;
}
td,
th {
  white-space: nowrap;
  text-align: center;
}
details,
p {
  font-size: 12px;
  line-height: 1.7;
  margin: 8px 0;
}
summary {
  cursor: pointer;
}
.scroll {
  max-height: 54vh;
  overflow: auto;
}
td:first-child,
th:first-child {
  position: sticky;
  left: 0;
  background: var(--panel, #182332);
}
</style>
