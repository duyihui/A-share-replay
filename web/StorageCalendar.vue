<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { api } from "./replay";
const props = defineProps<{day:string; today:string; busy:boolean; current:string; revision:number}>();
defineEmits<{pick:[day:string]}>();
interface Files {
  merged:number; parts:number; cache:number; pending:boolean;
  report:null | {present:number; total:number; abnormal:number};
}
const data = ref<{free:number; days:Record<string,Files>}>();
const error = ref(""), loading = ref(false);
const month = ref("");
watch(() => props.day || props.today, d => { if (d) month.value=d.slice(0,7); }, {immediate:true});
const days = computed(() => {
  if (!month.value) return [];
  const first = new Date(month.value+"-01T00:00:00Z");
  const end = new Date(first);
  end.setUTCMonth(end.getUTCMonth()+1,0);
  return Array.from({length:end.getUTCDate()},(_,i)=>month.value+"-"+String(i+1).padStart(2,"0"));
});
const offset = computed(()=>days.value.length ? (new Date(days.value[0]).getUTCDay()+6)%7+1 : 1);
const selected = computed(()=>data.value?.days[props.day]);
const total = computed(()=>Object.values(data.value?.days ?? {}).reduce((v,d)=>v+d.merged+d.parts+d.cache,0));
const size = (n:number) => n>=1024**3 ? (n/1024**3).toFixed(2)+" GB" : (n/1024**2).toFixed(1)+" MB";
function state(day:string) {
  const f = data.value?.days[day];
  if (props.busy && props.current===day) return "处理中";
  if (!f) return "";
  if (f.pending) return f.merged ? "待更新" : "待合并";
  if (!f.merged) return f.parts ? "分股文件" : "";
  if (!f.report) return "未校验";
  return f.report.abnormal ? "有异常" : f.report.present<f.report.total ? "有缺码" : "已覆盖";
}
let request=0;
async function refresh() {
  const id=++request;
  error.value=""; loading.value=true;
  try {
    const result=await api("storage");
    if(id===request) data.value=result;
  } catch(e) { error.value=String(e); }
  finally { if(id===request) loading.value=false; }
}
watch(()=>props.revision,refresh,{immediate:true});
async function clearCache() {
  const d=props.day, bytes=selected.value?.cache;
  if (!bytes || !confirm("清理 "+d+" 的 "+size(bytes)+" 回放缓存？行情文件会保留，下次加载会重新生成缓存。")) return;
  loading.value=true;
  try { await api("storage/"+d+"/cache",{method:"DELETE"}); await refresh(); }
  catch(e) { error.value=String(e); loading.value=false; }
}
</script>
<template>
  <div class="library">
    <section>
      <div class="row wrap">
        <h2>行情日历</h2>
        <input type="month" v-model="month" aria-label="行情月份" min="2020-01" :max="today.slice(0,7)" />
        <button class="right" :disabled="loading" @click="refresh">{{ loading?'统计中…':'刷新' }}</button>
      </div>
      <div class="calendar">
        <small v-for="label in '一二三四五六日'" :key="label">{{ label }}</small>
        <button v-for="(d,i) in days" :key="d" :aria-label="d+' '+state(d)"
          :style="{gridColumn:i===0?offset:undefined}" :disabled="d>today || d<'2020-01-01'"
          :data-status="state(d)" :class="{picked:d===day}" @click="$emit('pick',d)">
          {{ +d.slice(-2) }}<span>{{ state(d) }}</span>
        </button>
      </div>
      <small>点日期选择单日。空白表示无本地分时。校验状态按最近一次检查记录，缺码可能由停牌或未上市引起。</small>
    </section>
    <section>
      <h2>本地存储</h2>
      <p class="up" v-if="error">{{ error }}</p>
      <template v-if="data">
        <p>分时与缓存共 <b>{{ size(total) }}</b> · 磁盘可用 {{ size(data.free) }}</p>
        <div class="row wrap"><b>{{ day }}</b><span>{{ state(day) || '暂无行情' }}</span></div>
        <template v-if="selected">
          <p v-if="selected.report">代码覆盖 {{ selected.report.present }} / {{ selected.report.total }} · 异常 {{ selected.report.abnormal }} 只</p>
          <dl>
            <dt>合并行情</dt><dd>{{ size(selected.merged) }}</dd>
            <dt>分股文件</dt><dd>{{ size(selected.parts) }}</dd>
            <dt>回放缓存</dt><dd>{{ size(selected.cache) }}</dd>
          </dl>
          <button v-if="selected.cache && selected.merged" :disabled="busy || loading" @click="clearCache">清理当日回放缓存</button>
          <p><small>仅清理可重建的回放缓存，保留分股、合并行情及日线。下次打开可能稍慢。</small></p>
        </template>
      </template>
    </section>
  </div>
</template>
<style scoped>
.library { display:grid; grid-template-columns:minmax(0, 3fr) minmax(290px, 2fr); gap:20px; margin-top:20px; }
section { border:1px solid var(--line); border-radius:10px; padding:16px; }
.calendar { display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:5px;margin:12px 0;text-align:center; }
.calendar button { padding:5px 0; min-height:48px; font-weight:600; }
.calendar span { display:block; font-size:11px; font-weight:400; }
[data-status]:not([data-status=""]) { background:#eaf3ff;color:#20599b; }
[data-status="已覆盖"] { background:#e1f8ef!important;color:#067851!important; }
[data-status="有异常"],[data-status="有缺码"],[data-status^="待"] { background:#fff1d8!important;color:#975100!important; }
.picked { outline:2px solid #236acf;outline-offset:-2px; }
dl { display:grid;grid-template-columns:1fr auto;gap:14px;background:#f5f8fc;padding:16px;border-radius:8px; }
dd { font-weight:600;text-align:right; }
@media(max-width:880px){.library{grid-template-columns:1fr}}
</style>
