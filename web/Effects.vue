<script setup lang="ts">
import Trends from "./Trends.vue";
import { computed, ref } from "vue";
import { useReplay, clock, pct, color } from "./replay";
const r = useReplay(),
  data = computed(() => r.frame?.effects),
  opened = ref("");
</script>
<template>
  <Trends />
  <section v-if="data">
    <h3>昨日涨停股 · 今日表现</h3>
    <p>
      {{ data.day }} 收盘覆盖 {{ data.coverage }} 只 · 今日截至
      {{ clock(data.at) }}
    </p>
    <small
      >按今日最新成交相对昨收计算，排除未成交和昨收不可靠的股票。连板至少两天，前序记录不足时单列。回封组与首板、连板可重叠。少于
      5 只标为小样本。点击组名查看个股。</small
    >
    <div class="scroll">
      <table>
        <thead>
          <tr>
            <th>分组</th>
            <th>有效 / 昨日</th>
            <th>上涨占比</th>
            <th>平均涨幅</th>
            <th>中位数</th>
            <th>最低涨幅</th>
          </tr>
        </thead>
        <tbody>
          <template v-for="g in data.rows" :key="g.name">
            <tr>
              <td>
                <button
                  :disabled="!g.samples.length"
                  :aria-expanded="opened === g.name"
                  @click="opened = opened === g.name ? '' : g.name"
                >
                  {{ g.name }} {{ opened === g.name ? "−" : "+" }}
                </button>
              </td>
              <td>
                {{ g.samples.length }} / {{ g.total }}
                <small v-if="g.samples.length > 0 && g.samples.length < 5"
                  >小样本</small
                >
              </td>
              <td>{{ g.win == null ? "—" : g.win + "%" }}</td>
              <td
                v-for="(v, i) in [
                  g.mean,
                  g.median,
                  g.samples[g.samples.length - 1]?.pct,
                ]"
                :key="i"
                :class="v == null ? '' : color(v)"
              >
                {{ v == null ? "—" : pct(v) }}
              </td>
            </tr>
            <tr v-if="opened === g.name">
              <td colspan="6">
                <div class="row wrap">
                  <button
                    v-for="x in g.samples"
                    :key="x.code"
                    @click="r.select(x.code)"
                  >
                    {{ r.names[x.code] || x.code }}
                    <span :class="color(x.pct)">{{ pct(x.pct) }}</span>
                  </button>
                </div>
              </td>
            </tr>
          </template>
        </tbody>
      </table>
    </div>
    <p v-if="!data.rows.some((g) => g.name === '炸板回封')">
      无可核对的昨日回封逐笔数据。
    </p>
  </section>
  <p v-else>
    {{
      r.synced
        ? "相邻交易日收盘数据缺失或覆盖不足 80%。"
        : "正在核对昨日涨停记录…"
    }}
  </p>
</template>
<style scoped>
td,
th {
  white-space: nowrap;
}
p {
  margin: 10px 0;
}
.scroll {
  margin-top: 14px;
}
small {
  line-height: 1.8;
}
</style>
