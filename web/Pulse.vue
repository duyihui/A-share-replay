<script setup lang="ts">
import { computed, ref, shallowRef, onBeforeUnmount } from "vue";
import { api, clock, color, useReplay, type Cycle } from "./replay";
import { training } from "./training";
const props = defineProps<{ data: Cycle }>();
const r = useReplay();
const at = computed(() => props.data.times.length - 1);
function features(line: number[][], i: number) {
  const row = line[i];
  if (!row || row[0] < 100) return;
  const [n, u, d, h, l] = row;
  const prev = line[Math.max(0, i - 5 - (i >= 121 && i < 126 ? 1 : 0))];
  if (!prev || prev[0] < 100) return;
  const up = (100 * u) / n,
    down = (100 * d) / n,
    strong = (100 * h) / n,
    weak = (100 * l) / n;
  const delta = up - (100 * prev[1]) / prev[0];
  const breadth = 30 + 0.3 * (up - down);
  const tails = 10 + Math.max(-10, Math.min(10, strong - weak));
  const speed = 10 + Math.max(-10, Math.min(10, delta));
  return {
    n,
    up,
    down,
    strong,
    weak,
    delta,
    breadth,
    tails,
    speed,
    score: breadth + tails + speed,
  };
}
const current = computed(() => features(props.data.lines[0], at.value));
const bank = shallowRef<{ day: string; line: number[][] }[]>([]);
const busy = ref(false),
  started = ref(false),
  failed = ref(0);
const candidates = computed(() =>
  r.dates.merged
    .filter((d) => d < r.day)
    .sort()
    .reverse()
    .slice(0, 20),
);
const controller = new AbortController();
onBeforeUnmount(() => controller.abort());
async function load() {
  if (busy.value) return;
  started.value = true;
  busy.value = true;
  failed.value = 0;
  bank.value = [];
  const before = r.day;
  try {
    for (const day of candidates.value) {
      if (controller.signal.aborted || r.day !== before) break;
      try {
        const line = await api(
          "comparison-curve/" + day + "?before=" + before,
          { signal: controller.signal },
        );
        bank.value = [...bank.value, { day, line }];
      } catch {
        if (!controller.signal.aborted) failed.value++;
      }
    }
  } finally {
    busy.value = false;
  }
}
const matches = computed(() => {
  const a = current.value;
  if (!a) return [];
  return bank.value
    .flatMap(({ day, line }) => {
      const b = features(line, at.value);
      if (!b || Math.min(b.n, a.n) < 0.8 * Math.max(b.n, a.n)) return [];
      const gap =
        0.3 * Math.abs(a.up - b.up) +
        0.2 * Math.abs(a.down - b.down) +
        0.15 * Math.abs(a.strong - b.strong) +
        0.15 * Math.abs(a.weak - b.weak) +
        0.2 * Math.abs(a.delta - b.delta);
      return [{ day, ...b, gap }];
    })
    .sort((x, y) => x.gap - y.gap);
});
async function jump(day: string) {
  const t = props.data.times[at.value];
  await r.chooseDay(day, true);
  if (r.day === day && !r.error) r.seek(t);
}
</script>
<template>
  <section class="pulse" v-if="current">
    <div class="row wrap">
      <b>情绪分 {{ current.score.toFixed(1) }} / 100</b>
      <meter min="0" max="100" :value="current.score" />
      <small>{{ clock(data.times[at]) }} · 相对昨收 · {{ current.n }} 只</small>
      <button
        class="right"
        :disabled="busy || !candidates.length"
        @click="load"
      >
        {{ busy ? "正在匹配…" : started ? "重新匹配" : "匹配历史行情" }}
      </button>
    </div>
    <div class="row wrap parts">
      <span>涨跌广度 {{ current.breadth.toFixed(1) }} / 60</span>
      <span>强弱分布 {{ current.tails.toFixed(1) }} / 20</span>
      <span>上涨率变化 {{ current.speed.toFixed(1) }} / 20</span>
    </div>
    <details>
      <summary>评分与匹配依据</summary>
      广度为 30 加涨跌家数占比之差的 0.3 倍。强弱分布为 10 加涨跌至少 5%
      两组占比之差。变化项为 10 加近 5 个交易分钟上涨率变化，开盘不足从 09:30
      算起。差值用百分点，各项限制在标示范围内。分数随回放分钟更新，不随图表基准切换。
      取此前最近 20
      个本地已合并日期的同一分钟，按上涨率、下跌率、大涨率、大跌率、上涨率变化的绝对差加权（30%、20%、15%、15%、20%），差距越小越接近。最少
      100 只且两日较小样本达到较大的 80%。未使用后续走势。
    </details>
    <small v-if="!candidates.length">没有更早的本地合并分时行情。</small>
    <template v-if="started">
      <small
        >已读取 {{ bank.length }} / {{ candidates.length }} 日 · 可比
        {{ matches.length }} 日 · 读取失败
        {{ failed }} 日。差距单位为百分点，排序不代表预测。</small
      >
      <div class="scroll" v-if="matches.length">
        <table aria-label="历史同刻对比">
          <thead>
            <tr>
              <th>历史日</th>
              <th>差距</th>
              <th>情绪分</th>
              <th>上涨率</th>
              <th>变化</th>
              <th>有效数</th>
              <th>回放</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="x in matches" :key="x.day">
              <td>{{ x.day }}</td>
              <td>{{ x.gap.toFixed(2) }}</td>
              <td>{{ x.score.toFixed(1) }}</td>
              <td>{{ x.up.toFixed(1) }}%</td>
              <td :class="color(x.delta)">{{ x.delta.toFixed(1) }}</td>
              <td>{{ x.n }}</td>
              <td>
                <button
                  :disabled="
                    r.loading ||
                    r.playing ||
                    (training.enabled && training.blind)
                  "
                  @click="jump(x.day)"
                >
                  同刻回看
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
  </section>
  <small v-else>情绪分需从 09:30 起有足够的有效昨收样本。</small>
</template>
<style scoped>
.pulse {
  padding: 10px;
  border: 1px solid var(--line);
  border-radius: 8px;
  margin: 8px 0;
}
.parts {
  font-size: 12px;
  margin: 8px 0;
  gap: 16px;
}
details {
  font-size: 12px;
  line-height: 1.7;
  margin-bottom: 6px;
}
summary {
  cursor: pointer;
}
.scroll {
  max-height: 230px;
  overflow: auto;
}
td,
th {
  white-space: nowrap;
}
</style>
