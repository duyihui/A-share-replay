<script setup lang="ts">
import { ref, watch, onMounted, onBeforeUnmount, computed } from "vue";
import { api, fmt } from "./replay";
import Daily from "./Daily.vue";
type Row = [string, string, number, string];
const list = ref<Row[]>([]),
  pick = ref<Row>(),
  search = ref(""),
  message = ref("");
const filtered = computed(() =>
  list.value
    .filter((x) => (x[0] + x[1]).includes(search.value.trim()))
    .slice(0, 100),
);
const today = new Date(),
  iso = (d: Date) =>
    new Date(d.getTime() - d.getTimezoneOffset() * 60000)
      .toISOString()
      .slice(0, 10);
const end = ref(iso(new Date(+today - (today.getHours() < 15 ? 86400000 : 0)))),
  start = ref(String(today.getFullYear() - 5) + "-01-01");
const before = ref(iso(new Date(+today + 86400000)));
const task = ref({
  busy: false,
  done: 0,
  total: 0,
  written: 0,
  failed: 0,
  errors: [] as string[],
  stats: [] as number[],
  message: "",
});
const mode = ref("increment"),
  codes = ref(""),
  all = ref(false),
  revision = ref(0);
const local = computed(
  () => mode.value === "local" || mode.value === "local_gaps",
);
const checking = ref(false),
  onlyProblems = ref(true);
const audit = ref<{
  size: number;
  estimated: boolean;
  rows: {
    day: string;
    total: number;
    usable: number;
    local: boolean;
    status: string;
  }[];
}>();
const issues = computed(
  () =>
    audit.value?.rows.filter(
      (x) => x.status !== "达标" || x.total !== x.usable,
    ) ?? [],
);
const visible = computed(() =>
  onlyProblems.value ? issues.value : (audit.value?.rows ?? []),
);
watch([start, end], () => (audit.value = undefined));
async function check() {
  if (checking.value) return;
  checking.value = true;
  message.value = "";
  const range = "start=" + start.value + "&end=" + end.value;
  try {
    const result = await api("daily/coverage?" + range);
    if (range === "start=" + start.value + "&end=" + end.value)
      audit.value = result;
  } catch (e) {
    message.value = String(e);
  } finally {
    checking.value = false;
  }
}
let timer: number;
async function refresh(reset = false) {
  try {
    const old = task.value.busy;
    task.value = await api("daily/status");
    if (reset || (old && !task.value.busy)) {
      list.value = await api("daily/catalog");
      pick.value =
        list.value.find((x) => x[0] === pick.value?.[0]) ?? list.value[0];
      revision.value++;
      if (audit.value) await check();
    }
  } catch (e) {
    message.value = String(e);
  }
}
onMounted(() => {
  refresh(true);
  timer = window.setInterval(() => {
    if (task.value.busy) refresh();
  }, 1800);
});
onBeforeUnmount(() => clearInterval(timer));
async function submit() {
  message.value = "";
  try {
    task.value = await api("daily/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        start: start.value,
        end: end.value,
        mode: mode.value,
        all_market: all.value,
        codes:
          all.value || local.value
            ? []
            : codes.value
                .trim()
                .split(/[,，\s]+/)
                .filter(Boolean),
      }),
    });
    await refresh(true);
  } catch (e) {
    message.value = String(e);
  }
}
</script>
<template>
  <section class="panel">
    <div class="row wrap">
      <h2>独立日线库</h2>
      <small v-if="task.stats"
        >{{ fmt(task.stats[3]) }} 只 · {{ fmt(task.stats[0]) }} 条　{{
          task.stats[1]
        }}
        至 {{ task.stats[2] }}</small
      >
      <button class="right" @click="refresh(true)">刷新</button>
    </div>
    <fieldset :disabled="task.busy" class="row wrap">
      <select v-model="mode" aria-label="日线来源">
        <option value="increment">多源 · 增量更新</option>
        <option value="gaps">多源 · 只补缺口</option>
        <option value="local_gaps">本地分时 · 只补缺口</option>
        <option value="range">多源 · 按区间补齐</option>
        <option value="local">本地分时合成</option>
      </select>
      <input type="date" v-model="start" />至<input
        type="date"
        v-model="end"
        :max="iso(today)"
      />
      <template v-if="!local"
        ><label><input type="checkbox" v-model="all" />全市场</label>
        <input
          v-if="!all"
          v-model="codes"
          placeholder="股票代码，多个用逗号隔开"
          style="width: 210px"
      /></template>
      <button
        class="primary"
        :disabled="!local && !all && !codes.trim()"
        @click="submit"
      >
        {{
          mode === "local_gaps"
            ? "本地补缺"
            : mode === "local"
              ? "合成本地日线"
              : all
                ? "开始全市场下载"
                : "下载日线"
        }}
      </button>
      <button @click="check" :disabled="checking">
        {{ checking ? "检查中…" : "检查日线覆盖" }}
      </button>
    </fieldset>
    <small
      >增量只更新末尾。只补缺口会保留已有价格，收盘价相符时补空缺昨收。本地合成要求早盘及尾盘有成交。在线补缺按股票请求，停牌或未上市可能无记录。</small
    >
    <div v-if="audit">
      <div class="row wrap">
        <b
          >覆盖检查 · {{ audit.rows.length }} 个交易日，{{
            issues.length
          }}
          日需核对</b
        >
        <label><input type="checkbox" v-model="onlyProblems" />仅看异常</label>
        <button
          :disabled="task.busy || !issues.some((x) => x.local)"
          @click="
            mode = 'local_gaps';
            submit();
          "
        >
          用本地区间分时补缺
        </button>
      </div>
      <small
        >有效日线须有正成交量、收盘价和昨收。按当前名单 {{ audit.size }} 只的
        80% 估算覆盖门槛，历史上市数量可能不同。{{
          audit.estimated
            ? "2024–2026 年以外仅排除周末。"
            : "已排除周末和已公布休市日。"
        }}</small
      >
      <div
        class="scroll"
        style="max-height: 245px; overflow: auto"
        v-if="visible.length"
      >
        <table>
          <thead>
            <tr>
              <th>交易日</th>
              <th>有效 / 记录数</th>
              <th>覆盖率</th>
              <th>情况</th>
              <th>本地分时</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="x in visible" :key="x.day">
              <td>{{ x.day }}</td>
              <td>{{ x.usable }} / {{ x.total }}</td>
              <td>
                {{ ((100 * x.usable) / Math.max(1, audit.size)).toFixed(1) }}%
              </td>
              <td>
                {{ x.status }}{{ x.total !== x.usable ? " · 有无效记录" : "" }}
              </td>
              <td>{{ x.local ? "可合成" : "无" }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
    <p v-if="message" class="up">{{ message }}</p>
    <div v-if="task.message" class="row wrap">
      <b>{{ task.message }}</b>{{ task.done }} / {{ task.total }}　写入
      {{ fmt(task.written) }} 条　未获取 {{ task.failed }} 项
      <button v-if="task.busy" @click="api('daily/stop', { method: 'POST' })">
        停止任务
      </button>
    </div>
    <small v-for="e in task.errors" class="up">{{ e }}　</small>
  </section>
  <div class="library">
    <section class="panel">
      <input type="search" placeholder="查找库内股票" v-model="search" />
      <p><small>匹配结果前 100 只 · 按记录数排序</small></p>
      <div class="scroll">
        <button
          class="ticker"
          v-for="x in filtered"
          :class="{ active: x[0] === pick?.[0] }"
          @click="
            pick = x;
            if (!all) codes = x[0];
          "
        >
          {{ x[1] }} {{ x[0] }} <small>{{ x[2] }} 日</small>
        </button>
      </div>
    </section>
    <section class="panel" v-if="pick">
      <Daily :key="revision" :code="pick[0]" :name="pick[1]" :before="before" />
    </section>
    <section v-else class="panel">尚无日线，请先下载或从分时合成。</section>
  </div>
</template>
<style scoped>
.library {
  display: grid;
  grid-template-columns: 255px minmax(0, 1fr);
  gap: 14px;
}
.scroll {
  max-height: 570px;
}
.ticker {
  width: 100%;
  display: flex;
  justify-content: space-between;
  margin-bottom: 3px;
}
fieldset {
  border: 0;
  padding: 0;
  margin: 15px 0;
}
@media (max-width: 820px) {
  .library {
    grid-template-columns: 1fr;
  }
  .scroll {
    max-height: 150px;
  }
}
</style>
