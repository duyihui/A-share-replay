<script setup lang="ts">
import { watch, ref, computed, onMounted, onUnmounted } from "vue";
import { api, useReplay } from "./replay";
import StorageCalendar from "./StorageCalendar.vue";
const revision = ref(0);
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
  paused?: boolean;
  cancelling?: boolean;
  phase?: string;
  done?: number;
  size?: number;
  rate?: number;
  eta?: number;
  failed?: number;
  failures?: string[][];
  servers?: {host:string; port:number; ms:number|null}[];
}>({ busy: false, total: 0, current: "", progress: 0, results: [] });
const report = ref<{
  total: number;
  present: number;
  daily_matched:number;daily_usable:number|null;
  daily_count: number | null;
  confirmed: string[];
  unverified: string[];
  outside: string[];
  missing: string[];
  abnormal: string[];
  invalid: number | null;
  issues: Record<string, string[]>;
}>();
const audit=ref<{rows:number;covered:number;missing:number;conflicts:string[][];unknown:string[][];fallback:string[][]}>();
const auditQuery=ref(""), auditError=ref("");
async function inspectIndustry(){
  try { audit.value=await api("industry-audit");auditError.value=""; }
  catch(e){auditError.value=String(e);}
}
const checking = ref(false);
async function check() {
  checking.value = true;
  error.value = "";
  report.value = undefined;
  const target = day.value;
  try {
    const result = await api("quality/" + target);
    revision.value++;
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
  picked.value.filter((x) => ![0, 6].includes(new Date(x).getUTCDay()) && !r.dates.holidays?.includes(x)),
);
const exists = (d: string) => r.dates.merged.includes(d);
const plan = computed(() =>
  weekdays.value.filter((d) => !skip.value || !exists(d)),
);
let timer: number, version = 0;
const controlling = ref(false);
async function control(action: "pause" | "resume" | "cancel") {
  if (action === "cancel" && !confirm("取消剩余下载？已提交的行情和已下载的分股文件会保留。")) return;
  controlling.value = true;
  error.value = "";
  version++;
  try {
    await api("download/" + action, {method:"POST"});
  } catch (e) { error.value = String(e); }
  finally { controlling.value = false; await poll(); }
}
function duration(sec: number) {
  return sec < 60 ? sec + " 秒" : Math.floor(sec/60) + " 分 " + sec%60 + " 秒";
}
async function poll() {
  if (controlling.value) return;
  const request = ++version;
  try {
    const old = job.value.busy;
    const state = await api("download");
    if (request !== version) return;
    job.value = state;
    if (old && !job.value.busy) {
      revision.value++;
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
async function submit(repair = false, abnormal = false, confirmed_only = false) {
  if (abnormal && !confirm("仅重抓 " + day.value + " 的 " + report.value?.abnormal.length +
    " 只异常股票。通过校验的记录会替换对应股票全天行情，失败的保留原记录。继续吗？")) return;
  version++;
  controlling.value = true;
  error.value = "";
  job.value.busy = true;
  try {
    await api("download", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        days: repair ? [day.value] : plan.value,
        repair,
        abnormal, confirmed_only,
        workers: workers.value,
        skip: skip.value,
      }),
    });
  } catch (e) {
    error.value = String(e);
  } finally {
    controlling.value = false;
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
        已选 {{ picked.length }} 天　跳过周末及已知休市日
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
    <div class="task" v-if="job.busy">
      <div class="row wrap">
        <b>{{ job.current }} {{ job.cancelling ? '正在取消' : job.paused ? '已暂停' : job.phase }}</b>
        <span>已处理 {{ job.results.length }} / {{ job.total }} 天</span>
        <button class="right" :disabled="controlling || job.cancelling" @click="control(job.paused?'resume':'pause')">
          {{ job.paused ? '继续下载' : '暂停下载' }}
        </button>
        <button :disabled="controlling || job.cancelling" @click="control('cancel')">取消任务</button>
      </div>
      <progress :value="job.progress" max="1"></progress>
      <div v-if="job.size" class="row wrap">
        <b>{{ (job.progress*100).toFixed(1) }}%</b>
        {{ job.done }} / {{ job.size }} 只 · 失败 {{ job.failed }} 只
        <span v-if="!job.paused && !job.cancelling && job.phase!=='合并行情'">
          {{ job.rate }} 只/秒 · 本轮剩余 {{ job.eta == null ? '估算中' : duration(job.eta) }}
        </span>
      </div>
      <small>暂停和取消在当前网络请求或写入结束后生效。速度按本轮处理股票数计算，含本地跳过项。</small>
    </div>
    <div class="row wrap" v-if="job.servers?.length">
      <small>最近一次测速</small>
      <span v-for="server in job.servers" :key="server.host">
        {{ server.host }} · {{ server.ms == null ? "无响应" : server.ms+" ms" }}
      </span>
    </div>
    <details v-if="job.failures?.length">
      <summary>最近一日未获取 {{ job.failed }} 只 · 查看前 50 条原因</summary>
      <p v-for="[code,reason] in job.failures" :key="code">{{ code }}　{{ reason }}</p>
    </details>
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
    <StorageCalendar :day="day" :today="r.dates.today" :busy="job.busy" :revision="revision"
      :current="job.current" @pick="mode='单日'; day=$event" />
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
          <button v-if="report.confirmed.length" :disabled="job.busy" @click="submit(true,false,true)">
            仅补日线有成交的 {{ report.confirmed.length }} 只
          </button>
          <span>合并文件昨收异常 {{ report.invalid ?? "未核验" }}</span>
          <button
            v-if="report.missing.length"
            :disabled="job.busy"
            @click="submit(true)"
          >
            尝试补齐全部差额 {{ report.missing.length }} 只
          </button>
          <button v-if="report.abnormal?.length" :disabled="job.busy" @click="submit(true,true)">
            重抓异常 {{ report.abnormal.length }} 只
          </button>
        </template>
      </div>
      <small
        >按当前股票名单比对合并文件，无合并文件时按分股文件名比对。停牌、未上市也可能无数据。</small
      >
      <template v-if="report">
        <p v-if="report.daily_count">当日有量日线中，分时覆盖 {{ report.daily_matched }}/{{ report.daily_count }}。
          <b v-if="report.daily_usable!=null">未发现价格或时间异常 {{ report.daily_usable }} 只（{{ (100*report.daily_usable/report.daily_count).toFixed(2) }}%）</b>
          <small>仅按本地有量日线计算，不能推断全部历史上市股票的覆盖率。</small>
        </p>
        <small>当日有量日线 {{ report.daily_count ?? "不可用" }} · 日线库可能不完整，未核实不代表停牌。</small>
        <details v-for="(codes,label) in {'有日线成交但缺分时':report.confirmed,'未核实差额':report.unverified,'名单外有成交但缺分时（需更新名单）':report.outside}">
          <summary>{{ label }} · {{ codes.length }} 只</summary>{{ codes.join(" · ") }}
        </details>
      </template>
      <template v-if="report?.issues">
        <small>异常重抓仅处理成交价、昨收价和时间异常。时段缺失及疑似重复仅供核查。</small>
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
    <h3>问财行业映射</h3>
    <button @click="inspectIndustry">核对行业路径</button>
    <small>在回放设置中切换核对版和原始版。核对仅适用于行业，不改写名单或历史行情。</small>
    <p v-if="auditError">{{ auditError }}</p>
    <template v-if="audit">
      <p>共 {{ audit.rows }} 条 · 缺路径 {{ audit.missing }} 条 · 核对后覆盖 {{ audit.covered }} 只</p>
      <small>同代码有唯一行业路径时可补齐空路径。仅保留路径内名称，无匹配时取末级。缺少可靠路径则不归类。不同分类体系可能造成差异。</small>
      <input type="search" aria-label="检索行业差异" placeholder="代码、股票或行业" v-model="auditQuery"/>
      <details v-for="(items,label) in {'名称与路径不符':audit.conflicts,'路径待核实':audit.unknown,'采用末级行业':audit.fallback}" :key="label">
        <summary>{{ label }} · {{ items.length }} 条</summary>
        <div class="scroll"><div v-for="row in items.filter(x=>x.join(' ').includes(auditQuery.trim()))">{{ row.join(' · ') }}</div></div>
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
<style scoped>
.task { background:#f3f7fc; border-radius:10px; padding:14px; margin-bottom:14px; }
progress { width:100%; margin:10px 0; accent-color:#245896; }
details { margin-top:10px; }
</style>
