<script setup lang="ts">
import { watch, ref, computed, onMounted, onUnmounted } from "vue";
import { api, useReplay } from "./replay";
const r = useReplay(),
  mode = ref("单日"),
  day = ref(r.dates.today),
  end = ref(r.dates.today),
  chosen = ref<string[]>([]),
  skip = ref(true),
  workers = ref(50);
const job = ref<{
  busy: boolean;
  current: string;
  total: number;
  progress: number;
  results: string[][];
}>({ busy: false, total: 0, current: "", progress: 0, results: [] });
const report = ref<{
  total: number;
  present: number;
  missing: string[];
  invalid: number | null;
  issues: Record<string, string[]>;
}>();
const checking = ref(false);
async function check() {
  checking.value = true;
  error.value = "";
  report.value = undefined;
  const target = day.value;
  try {
    const result = await api("quality/" + target);
    if (day.value === target) report.value = result;
  } catch (e) {
    error.value = String(e);
  } finally {
    checking.value = false;
  }
}
const error = ref("");
watch(day, () => (report.value = undefined));
function valid(s: string) {
  return s >= "2020-01-01" && s <= r.dates.today;
}
const picked = computed(() => {
  if (mode.value === "多选日期") return chosen.value;
  if (!valid(day.value)) return [];
  if (mode.value === "单日") return [day.value];
  const result = [];
  if (valid(end.value))
    for (
      let t = Date.parse(day.value);
      t <= Date.parse(end.value);
      t += 86400000
    )
      result.push(new Date(t).toISOString().slice(0, 10));
  return result;
});
const weekdays = computed(() =>
  picked.value.filter((x) => ![0, 6].includes(new Date(x).getUTCDay())),
);
const exists = (d: string) => r.dates.merged.includes(d);
const plan = computed(() =>
  weekdays.value.filter((d) => !skip.value || !exists(d)),
);
let timer: number;
async function poll() {
  try {
    const old = job.value.busy;
    job.value = await api("download");
    if (old && !job.value.busy) {
      await r.refreshDates();
      if (report.value) await check();
    }
  } catch (e) {
    error.value = String(e);
  }
}
onMounted(() => {
  poll();
  timer = window.setInterval(poll, 1500);
});
onUnmounted(() => clearInterval(timer));
async function submit(repair = false) {
  error.value = "";
  job.value.busy = true;
  try {
    job.value = await api("download", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        days: repair ? [day.value] : plan.value,
        repair,
        workers: workers.value,
        skip: skip.value,
      }),
    });
  } catch (e) {
    error.value = String(e);
    await poll();
  }
}
</script>
<template>
  <section class="panel">
    <h2>数据下载</h2>
    <fieldset :disabled="job.busy">
      <div class="row wrap">
        <button
          v-for="m in ['单日', '日期范围', '多选日期']"
          :class="{ active: mode === m }"
          @click="mode = m"
        >
          {{ m }}
        </button>
        <input
          type="date"
          min="2020-01-01"
          :max="r.dates.today"
          v-model="day"
        />
        <template v-if="mode === '日期范围'"
          >至
          <input
            type="date"
            min="2020-01-01"
            :max="r.dates.today"
            v-model="end"
        /></template>
        <button
          v-if="mode === '多选日期'"
          @click="chosen = [...new Set([...chosen, day])].sort()"
          :disabled="!valid(day)"
        >
          添加日期
        </button>
        <label class="right"
          >并发线程
          <input type="number" min="1" max="100" v-model.number="workers"
        /></label>
        <label><input type="checkbox" v-model="skip" />跳过本地已有行情</label>
      </div>
      <div class="row wrap" v-if="mode === '多选日期'">
        <button
          v-for="d in chosen"
          @click="chosen = chosen.filter((x) => x !== d)"
        >
          {{ d }} ×
        </button>
      </div>
      <div class="row wrap summary">
        已选 {{ picked.length }} 天　跳过周末
        {{ picked.length - weekdays.length }} 天　本地已有
        {{ weekdays.filter(exists).length }} 天
        <span class="up" v-if="!skip">重新合并可能覆盖已有文件</span>
        <button
          class="primary right"
          :disabled="!plan.length || workers < 1 || workers > 100"
          @click="submit()"
        >
          开始下载（{{ plan.length }} 天）
        </button>
      </div>
    </fieldset>
    <p class="up" v-if="error">{{ error }}</p>
    <p v-if="job.busy">
      已处理 {{ job.results.length }} / {{ job.total }} 天　{{ job.current }}
      <progress :value="job.progress" max="1"></progress>
    </p>
    <template v-if="job.results.length"
      ><h3>最近下载结果</h3>
      <table>
        <tbody>
          <tr v-for="row in job.results">
            <td v-for="cell in row">{{ cell }}</td>
          </tr>
        </tbody>
      </table></template
    >
    <template v-if="mode === '单日' && r.dates.days.includes(day)">
      <h3>行情完整性 · {{ day }}</h3>
      <div class="row wrap">
        <button :disabled="checking || job.busy" @click="check">
          {{ checking ? "核对中…" : "校验股票代码" }}
        </button>
        <template v-if="report">
          <b
            >覆盖 {{ report.present }} / {{ report.total }} ·
            {{ ((100 * report.present) / report.total).toFixed(2) }}%</b
          >
          <span>合并文件昨收异常 {{ report.invalid ?? "未核验" }}</span>
          <button
            v-if="report.missing.length"
            :disabled="job.busy"
            @click="submit(true)"
          >
            补下载 {{ report.missing.length }} 只
          </button>
        </template>
      </div>
      <small
        >按当前股票名单比对合并文件，无合并文件时按分股文件名比对。停牌、未上市也可能无数据。</small
      >
      <template v-if="report?.issues">
        <small>时段缺失和相邻相同成交仅供核查，未自动删改记录。</small>
        <details v-for="(codes, label) in report.issues">
          <summary>{{ label }} · {{ codes.length }} 只</summary>
          {{ codes.join(" · ") || "未发现" }}
        </details>
      </template>
      <details v-if="report?.missing.length">
        <summary>查看未覆盖代码</summary>
        {{ report.missing.join(" · ") }}
      </details>
    </template>
    <h3>任务预览</h3>
    <small
      >按日期依次下载到 data / YYYYMMDD /
      tick_data.parquet，非交易日可能没有行情。</small
    >
    <div class="scroll">
      <table>
        <thead>
          <tr>
            <th>日期</th>
            <th>星期</th>
            <th>本地行情</th>
            <th>计划</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="d in weekdays">
            <td>{{ d }}</td>
            <td>周{{ "日一二三四五六"[new Date(d).getUTCDay()] }}</td>
            <td>{{ exists(d) ? "已有文件" : "未下载" }}</td>
            <td>
              {{
                skip && exists(d) ? "跳过" : exists(d) ? "下载并合并" : "下载"
              }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>
