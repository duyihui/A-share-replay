<script setup lang="ts">
import { computed } from "vue";
import { clock, color } from "./replay";
import type { Fill } from "./training";
const props = defineProps<{ fills: Fill[]; realized: { profit: number }[] }>();
defineEmits<{ jump: [day: string, at: number, code: string] }>();
const minute = (t: number) => t - (t >= 46800 ? 5400 : 0);
const amount = (n: number) => (n / 100).toFixed(2);
const report = computed(() => {
  const prior = new Map<string, Fill>();
  const repeat: Fill[] = [],
    after: Fill[] = [];
  let previous: Fill | undefined,
    loss = false,
    sold = 0,
    buys = 0,
    fees = 0,
    untagged = 0,
    streak = 0,
    worst = 0;
  const periods = ["开盘前半小时", "上午其余", "下午前半小时", "下午其余"].map(
    (name) => ({ name, buy: 0, sell: 0, net: 0 }),
  );
  for (const f of props.fills) {
    const group =
      periods[f.at < 36000 ? 0 : f.at < 46800 ? 1 : f.at < 48600 ? 2 : 3];
    fees += f.fee ?? 0;
    if (f.side === "买入") {
      group.buy++;
      buys++;
      if (!f.tag?.trim()) untagged++;
      const last = prior.get(f.code);
      if (last?.day === f.day && minute(f.at) - minute(last.at) <= 300)
        repeat.push(f);
      if (
        previous?.day === f.day &&
        loss &&
        minute(f.at) - minute(previous.at) <= 300
      )
        after.push(f);
      prior.set(f.code, f);
      loss = false;
    } else {
      const value = props.realized[sold++]?.profit ?? 0;
      group.sell++;
      group.net += value;
      loss = value < 0;
      streak = loss ? streak + 1 : 0;
      worst = Math.max(streak, worst);
    }
    previous = f;
  }
  return {
    periods,
    buys,
    fees,
    untagged,
    worst,
    flags: [
      { name: "同股 5 分钟内重复买入", rows: repeat },
      { name: "亏损卖出后 5 分钟内下一笔买入", rows: after },
    ],
  };
});
</script>
<template>
  <details class="diagnostics" open>
    <summary>交易行为诊断 · {{ fills.length }} 笔成交</summary>
    <small
      >未标记买入 {{ report.untagged }} / {{ report.buys }} 笔 ·
      最长连续亏损卖出 {{ report.worst }} 笔 · 手续费
      {{ amount(report.fees) }} 元</small
    >
    <div class="scroll">
      <table aria-label="分时段交易诊断">
        <thead>
          <tr>
            <th>成交时段</th>
            <th>买入笔数</th>
            <th>卖出笔数</th>
            <th>卖出净盈亏（元）</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="x in report.periods" :key="x.name">
            <td>{{ x.name }}</td>
            <td>{{ x.buy }}</td>
            <td>{{ x.sell }}</td>
            <td :class="color(x.net)">{{ x.sell ? amount(x.net) : "—" }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <details v-for="f in report.flags" :key="f.name">
      <summary>{{ f.name }} · {{ f.rows.length }} 次</summary>
      <button
        v-for="(x, i) in f.rows"
        :key="i"
        @click="$emit('jump', x.day, x.at, x.code)"
      >
        {{ x.day }} {{ clock(x.at) }} {{ x.name }} × {{ x.qty }}
      </button>
    </details>
    <small
      >仅统计已回放成交，按卖出时段归属移动平均成本净盈亏。上午首段含竞价，10:00、13:30
      起计入各自后段。5
      分钟按同日交易时间计算，跳过午休。两类记录可重叠，也可能是计划内分批交易。</small
    >
  </details>
</template>
<style scoped>
.diagnostics {
  border: 1px solid var(--line);
  padding: 10px;
  margin: 8px 0;
  border-radius: 8px;
}
summary {
  cursor: pointer;
  font-weight: 600;
}
details details {
  margin-block: 6px;
}
small {
  display: block;
  margin-block: 6px;
  line-height: 1.65;
}
.scroll {
  overflow: auto;
}
td,
th {
  white-space: nowrap;
}
</style>
