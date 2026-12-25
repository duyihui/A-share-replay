<script setup lang="ts">
import { computed, ref, watch, onMounted } from "vue";
import Diagnostics from "./Diagnostics.vue";
import TradeReview from "./TradeReview.vue";
import { useReplay, clock, seconds, tradeCount } from "./replay";
import { challenge, entryStats, training as t, initial, visibleAt, clearJournal, storage, vault, switchAccount, listAccounts, flush, type Fill } from "./training";

const r = useReplay();
const qty = ref(100), draft = ref(""), tab = ref("持仓");
const money = (cents:number) => (cents/100).toLocaleString("zh-CN",{minimumFractionDigits:2,maximumFractionDigits:2});
const sign = (n:number) => n>0 ? "up" : n<0 ? "down" : "";
const score = computed(()=>r.account.score);
const position = computed(()=>r.account.holdings.find(p=>p.code===r.code));
const price = computed(()=>{
  const tape = r.tape;
  if (!tape) return 0;
  const i = tradeCount(tape.times,r.now)-1;
  return i<0 ? 0 : Math.round(tape.prices[i]*100);
});
const strict = ref(false);
const age = computed(() => {
  const times = r.tape?.times ?? [];
  return r.now - (times[tradeCount(times,r.now)-1] ?? 0);
});
const blocked = computed(() => {
  if (!strict.value || !r.tape?.bounds) return "";
  const [upper, lower] = r.tape.bounds;
  return price.value === upper ? "买入" : price.value === lower ? "卖出" : "";
});
// Store execution prices and fees on each fill so later edits never reprice history.
const costs = ref(false), rate = ref(3), slip = ref(1);
function quote(direction:1|-1) {
  const execution = price.value + direction*(costs.value ? slip.value : 0);
  const total = execution*qty.value;
  const fee = costs.value ? Math.round(total*rate.value/10000) : 0;
  return {price:execution,fee,total};
}
const buy = computed(()=>quote(1)), sell = computed(()=>quote(-1));
const expenses = computed(()=>history.value.reduce((a,f)=>a+(f.fee??0)+Math.abs((f.reference??f.price)-f.price)*f.qty,0));
const ready = computed(()=>(!challenge.active || !!challenge.symbol) && !vault.busy && r.synced && !r.playing && !r.loading && r.preview==null && !r.full);
const reason = computed(()=>{
  if (r.full) return "请关闭查看全天";
  if (r.playing) return "暂停后可下单";
  if (!ready.value) return "等待行情同步";
  const last = t.fills.at(-1);
  if (last && !visibleAt(last,r.day,r.now)) return "历史回看中，不能插入交易";
  if (r.now<34200 || r.now>54000 || (r.now>41400 && r.now<46800)) return "非模拟交易时段";
  if (!r.code) return "请先选择个股";
  if (!(price.value>0)) return "暂无可用成交价";
  if (strict.value && !r.tape?.bounds) return "昨收不可靠，保守撮合不可用";
  if (strict.value && age.value > 60) return "最近成交超过 60 秒，暂停撮合";
  if (costs.value && (!Number.isInteger(slip.value) || slip.value<0 || slip.value>100 ||
      !Number.isFinite(rate.value) || rate.value<0 || rate.value>100)) return "费率需在 0–100 万分点，滑点为 0–100 整数分";
  if (!Number.isSafeInteger(qty.value) || qty.value<=0 || qty.value%100) return "请输入 100 的正整数倍";
  return "";
});
const canBuy = computed(()=>!reason.value && blocked.value !== "买入" && buy.value.total+buy.value.fee<=r.book.cash &&
  (!strict.value || buy.value.price <= (r.tape?.bounds?.[0] ?? 0)) &&
  (r.book.positions.length<200 || r.book.positions.some(p=>p.code===r.code)));
const canSell = computed(()=>!reason.value && blocked.value !== "卖出" && sell.value.price>0 && (!strict.value || sell.value.price>=(r.tape?.bounds?.[1]??Infinity)) && qty.value<=(position.value?.available ?? 0));
const point = () => ({day:r.day, at:r.now, code:r.code, name:r.names[r.code] || ""});
function order(side:Fill["side"]) {
  if (!(side==="买入" ? canBuy.value : canSell.value)) return;
  const fill = side==="买入" ? buy.value : sell.value;
  t.fills.push({...point(),tag:tag.value,side,price:fill.price,fee:fill.fee,reference:price.value,qty:qty.value});
  for (const day of Object.keys(t.scores)) if (day>=r.day) delete t.scores[day];
  tag.value="";
  tab.value="交易";
}
const visible = (p:Fill | typeof t.notes[number]) => visibleAt(p,r.day,r.now);
const history = computed(()=>t.fills.filter(visible).reverse());
const days = computed(()=>Object.keys(t.scores).filter(d=>d<r.day || (d===r.day && r.now>=54000)).sort().reverse());
onMounted(listAccounts);
const tag=ref("");
const lock=computed(()=>vault.busy || vault.saving || r.loading || r.playing || !r.synced);
async function randomRound(){
  const days=r.dates.days.slice().sort().slice(0,-1);
  if(!days.length) days.push(...r.dates.days);
  if(lock.value || !days.length || !confirm("新建独立本地账户，从随机日期 09:30 开始单股盲盘？本轮以 15:00 收盘，揭晓后保留记录。")) return;
  const old=vault.id;
  await switchAccount(0,"盲盘 "+Date.now());
  if(vault.id===old) return;
  Object.assign(challenge,{active:true,busy:true,error:"",symbol:"",priorAuto:t.auto});
  t.auto=false;
  try {
    await r.chooseDay(days[Math.floor(Math.random()*days.length)],true);
    r.seek(34200);
    const codes=r.stocks.map(x=>x[0]);
    for(let n=0;n<12 && codes.length;n++){
      const [code]=codes.splice(Math.floor(Math.random()*codes.length),1);
      await r.select(code);
      if(r.tape && tradeCount(r.tape.times,34200)){
        challenge.symbol=code;
        return;
      }
    }
    challenge.error="未抽到开盘有成交的标的，请结束后重试";
  } finally { challenge.busy=false; }
}
function create(copy:boolean){
  const name=prompt(copy?"将当前记录复制到新账户，原记录保留":"新建空白账户，初始本金 10 万元")?.trim();
  if(name) void switchAccount(0,name,copy);
}
watch(()=>vault.id,()=>{ draft.value="";tag.value="";tab.value="持仓"; });
const entries=computed(()=>entryStats(t.fills.filter(visible)));
const stats=computed(()=>{
  const groups=new Map<string,{count:number;won:number;sum:number}>();
  for(const {tag,profit} of r.book.realized){
    const row=groups.get(tag)??{count:0,won:0,sum:0};
    row.count++;
    if(profit>0) row.won++;
    row.sum+=profit;
    groups.set(tag,row);
  }
  const profits=r.book.realized.map(f=>f.profit);
  const wins=profits.filter(x=>x>0), losses=profits.filter(x=>x<0);
  const sum=(values:number[])=>values.reduce((a,b)=>a+b,0);
  const equity=[initial,...days.value.slice().reverse().map(d=>t.scores[d].equity)];
  let peak=initial, drawdown=0;
  for(const v of equity){
    peak=Math.max(peak,v);
    drawdown=Math.max(drawdown,(peak-v)/peak);
  }
  const high=Math.max(...equity),low=Math.min(...equity);
  return {groups,count:profits.length, realized:sum(profits),
    win:profits.length?(100*wins.length/profits.length).toFixed(1)+"%":"—",
    ratio:wins.length && losses.length?(-sum(wins)/wins.length/(sum(losses)/losses.length)).toFixed(2):"—",
    drawdown:(100*drawdown).toFixed(2)+"%",
    marks:equity.map((v,i)=>({x:10+580*i/Math.max(1,equity.length-1),y:high===low?55:98-86*(v-low)/(high-low),v,
      day:i?days.value[days.value.length-i]:"初始本金"}))};
});
const review=ref<Fill>();
watch(()=>vault.id,()=>review.value=undefined);
function downloadText(name:string,text:string,type:string){
  const url=URL.createObjectURL(new Blob([text],{type}));
  const link=document.createElement("a");
  link.href=url;
  link.download=name+"-"+r.day+"-"+r.now+(type==="application/json"?".json":".txt");
  link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function dailyReport(){
  const today=history.value.filter(f=>f.day===r.day).reverse();
  const notes=t.notes.filter(n=>visible(n)&&n.day===r.day).reverse();
  const cost=today.reduce((sum,f)=>sum+(f.fee??0)+Math.abs((f.reference??f.price)-f.price)*f.qty,0);
  const rows=[
    "复盘啦 · 当日训练报告   "+r.day+"  截至 "+clock(r.now),
    "账户   "+(vault.accounts.find(a=>a.id===vault.id)?.name??"浏览器账户"),
    "总资产 "+money(score.value.equity)+" 元   现金 "+money(r.book.cash)+" 元   今日盈亏 "+money(score.value.profit)+" 元"+(score.value.estimated?"（估算）":""),
    "当日成交 "+today.length+" 笔   费用及滑点 "+money(cost)+" 元",
    "", "成交明细",
    ...today.map(f=>[clock(f.at),f.name,f.code,f.side,f.qty+"股",money(f.price)+"元","费用 "+money(f.fee??0)+"元",f.tag].join("  ")),
    "", "当前持仓 "+r.account.holdings.length+" 只",
    ...r.account.holdings.map(p=>[p.code,p.name,p.qty+"股","浮盈亏 "+money(p.gain)+"元"].join("  ")),
    "", "笔记与书签 "+notes.length+" 条",
    ...notes.map(n=>[clock(n.at),n.name,n.text||"书签"].join("  "))
  ];
  downloadText("当日训练报告",rows.join("\r\n"),"text/plain");
}
function exportLog(){
  const body={through:{day:r.day,second:r.now},fills:history.value.slice().reverse(),
    notes:t.notes.filter(visible),scores:Object.fromEntries(days.value.map(d=>[d,t.scores[d]]))};
  downloadText("训练记录",JSON.stringify(body,null,2),"application/json");
}
function saveNote() {
  if (!ready.value) return;
  t.notes.unshift({...point(),text:draft.value.trim()});
  draft.value="";
}
async function jump(day:string,at:number,code="") {
  if (!r.dates.days.includes(day) || at>seconds(r.end)) {
    alert("请检查本地交易日数据和回放结束时间");
    return;
  }
  if (r.day!==day) await r.chooseDay(day,true);
  if (r.day!==day || r.loading) return;
  r.seek(at);
  if (code && r.names[code]) void r.select(code);
}
watch(()=>t.blind,blind=>{ if (blind) r.full=false; });
</script>

<template>
  <section class="panel training">
    <small v-if="!r.frame">等待回放行情…</small>
    <template v-else>
    <div v-if="!challenge.active" class="row wrap">
      <b>模拟账户</b>
      <button v-if="!challenge.active" :disabled="lock || !!vault.error" @click="randomRound">随机盲盘</button>
      <select :key="String(vault.busy)" aria-label="切换模拟账户" :value="vault.id" :disabled="lock || vault.conflict || !!(vault.id && vault.error)"
        @change="switchAccount(Number(($event.target as HTMLSelectElement).value))">
        <option :value="0">浏览器账户</option>
        <option v-for="a in vault.accounts" :key="a.id" :value="a.id">{{ a.name }}</option>
      </select>
      <button :disabled="lock || vault.conflict || !!(vault.id && vault.error)" @click="create(false)">新建账户</button>
      <button :disabled="lock" @click="create(true)">{{ vault.id ? "另存副本" : "复制到本地账户" }}</button>
      <small>{{ vault.busy ? "切换中…" : vault.saving ? "保存中…" : vault.id ? (vault.error?"请检查保存状态":"本地已保存") : "仅当前浏览器 · 刷新后默认打开" }}</small>
      <template v-if="vault.error"><small class="up">{{ vault.error }}</small><button v-if="vault.id && !vault.conflict" @click="flush">重试保存</button></template>
    </div>
    <div class="row wrap">
      <span>总资产 <b>{{ money(score.equity) }}</b>{{ score.estimated ? "（估算）" : "" }}</span>
      <span>现金 {{ money(r.book.cash) }}</span>
      <span>今日 <b :class="sign(score.profit)">{{ money(score.profit) }}</b></span>
      <span>累计 <b :class="sign(score.equity-initial)">{{ money(score.equity-initial) }}</b></span>
      <template v-if="!challenge.active">
      <label><input type="checkbox" v-model="t.blind" />盲盘训练</label>
      <label><input type="checkbox" v-model="t.auto" />收盘连续播放</label>
      <button :disabled="!r.nextDay || r.loading" @click="r.advanceDay()">下一交易日 {{ r.nextDay }}</button>
      <small v-if="r.nextDay">仅按本地日期换日，跳过缺失日期</small>
      <button class="right" :disabled="lock || vault.conflict || !!(vault.id && vault.error)" @click="clearJournal">重开训练</button>
      </template>
      <span v-else>持仓 {{ position?.qty??0 }} 股 · {{ vault.error || (vault.saving?"保存中…":"独立本地账户") }}</span>
    </div>
    <div class="row wrap">
      <b>{{ challenge.active ? "标的 A" : r.names[r.code]+" "+r.code }} {{ price ? money(price) : "—" }}</b>
      <label title="最近成交超过 60 秒不撮合，按估算涨跌停价限制单侧交易，特殊交易日可能不适用"><input type="checkbox" v-model="strict" />保守撮合</label>
      <small v-if="strict && price">距最近成交 {{ age }} 秒 {{ blocked && !reason ? "· 估算停板价，暂停"+blocked : "" }}</small>
      <label><input type="checkbox" v-model="costs" />模拟成本</label>
      <template v-if="costs">
        <label>双向费率（万分之）<input type="number" min="0" max="100" step="0.1" v-model.number="rate" /></label>
        <label>单边滑点（分）<input type="number" min="0" max="100" v-model.number="slip" /></label>
        <small v-if="!reason">买 {{ money(buy.price) }} · 费用 {{ money(buy.fee) }} 元 / 卖 {{ sell.price>0 ? money(sell.price)+" · 费用 "+money(sell.fee)+" 元" : "价格无效" }}</small>
      </template>
      <select v-model="tag" aria-label="操作标签"><option value="">操作标签</option><option v-for="v in ['打板','低吸','半路','追涨','回封','止盈','止损']">{{ v }}</option></select>
      <label>股数 <input aria-label="模拟股数" type="number" min="100" step="100" v-model.number="qty" /></label>
      <button class="up" :disabled="!canBuy" @click="order('买入')">模拟买入</button>
      <button class="down" :disabled="!canSell" @click="order('卖出')">模拟卖出</button>
      <small>可卖 {{ position?.available ?? 0 }} 股 · {{ reason || (!canBuy && !canSell ? "检查资金、可卖数量、持仓上限和滑点后价格" : "最近成交价撮合 · 次日可卖 · 不模拟排队") }}</small>
      <small class="up" v-if="storage.warning">{{ storage.warning }}</small>
    </div>
    <template v-if="!challenge.active">
    <div class="row wrap">
      <button v-for="label in ['持仓','交易','笔记与书签','每日成绩','交易分析']" :key="label" :class="{chosen:tab===label}" @click="tab=label">{{ label }}</button>
      <button :disabled="lock" @click="dailyReport">导出当日报告</button>
      <button :disabled="lock" @click="exportLog" title="仅导出截至当前回放时刻的交易、笔记和收盘成绩，金额单位为分">导出记录 JSON</button>
      <small>本金 10 万元 · 本地账户自动保存至 SQLite · 15:00 记录成绩</small>
    </div>
    <div class="records" :style="tab==='交易分析' || tab==='交易'?{maxHeight:'330px'}:{}">
      <template v-if="tab==='持仓'">
        <small v-if="!r.account.holdings.length">暂无持仓</small>
        <div v-for="p in r.account.holdings" :key="p.code" class="row wrap">
          <button class="link" @click="r.select(p.code)">{{ p.name }} {{ p.code }}</button>
          <span>{{ p.qty }} 股 · 可卖 {{ p.available }}</span>
          <span>成本 {{ money(p.cost/p.qty) }} · 估值单价 {{ money(p.mark) }}</span>
          <span :class="sign(p.gain)">浮盈亏 {{ money(p.gain) }}</span>
        </div>
      </template>
      <template v-else-if="tab==='交易'">
        <TradeReview v-if="review && visible(review)" :fill="review" @close="review=undefined" />
        <small v-if="!history.length">当前时刻前暂无交易</small>
        <div v-for="(f,i) in history" :key="i" class="row wrap">
          <button class="link" @click="jump(f.day,f.at,f.code)">{{ f.day }} {{ clock(f.at) }}</button>
          <button @click="review=f">{{ f.side==="买入"?"买点回顾":"卖点回顾" }}</button>
          {{ f.name }} {{ f.code }} {{ f.tag }} <b :class="f.side==='买入'?'up':'down'">{{ f.side }}</b>
          <small v-if="f.fee || f.reference && f.reference!==f.price">费用 {{ money(f.fee??0) }} · 参考价 {{ money(f.reference??f.price) }}</small>
          {{ f.qty }} 股 × {{ money(f.price) }} 元 · 成交额 {{ money(f.price*f.qty) }}
        </div>
      </template>
      <template v-else-if="tab==='笔记与书签'">
        <form class="row wrap" @submit.prevent="saveNote">
          <input v-model="draft" maxlength="500" placeholder="暂停后记录想法，留空添加书签" />
          <button :disabled="!ready">{{ draft.trim() ? "保存笔记" : "添加书签" }}</button>
        </form>
        <div v-for="n in t.notes.filter(visible)" class="row wrap">
          <button class="link" @click="jump(n.day,n.at,n.code)">{{ n.day }} {{ clock(n.at) }} {{ n.name }}</button>
          {{ n.text || "书签" }}
          <button :disabled="vault.busy" @click="t.notes.splice(t.notes.indexOf(n),1)">删除</button>
        </div>
      </template>
      <template v-else-if="tab==='交易分析'">
        <div class="row wrap">
          <b>已卖出 {{ stats.count }} 笔</b> 已实现盈亏 <b :class="sign(stats.realized)">{{ money(stats.realized) }} 元</b>
          胜率 {{ stats.win }} · 盈亏比 {{ stats.ratio }} · 收盘最大回撤 {{ days.length ? stats.drawdown : "—" }}
        </div>
        <small>每笔卖出按移动平均成本扣费结算。胜率含持平样本，盈亏比为平均盈利除以平均亏损绝对值。</small>
        <Diagnostics v-if="history.length" :fills="history.slice().reverse()" :realized="r.book.realized" @jump="jump"/>
        <table v-if="stats.count" aria-label="卖出标签统计">
          <thead><tr><th>卖出标签</th><th>笔数</th><th>胜率</th><th>已实现盈亏（元）</th></tr></thead>
          <tbody><tr v-for="[label,row] in stats.groups" :key="label">
            <td>{{ label }}</td><td>{{ row.count }}</td><td>{{ (100*row.won/row.count).toFixed(1) }}%</td>
            <td :class="sign(row.sum)">{{ money(row.sum) }}</td>
          </tr></tbody>
        </table>
        <template v-if="entries.size">
          <small>买入标签按先进先出匹配已卖股数，含双向费用。部分卖出时与账户移动平均成本口径有差异。</small>
          <table aria-label="买入策略统计"><thead><tr><th>买入标签</th><th>已卖股数</th><th>净盈亏（元）</th><th>成本收益率</th></tr></thead>
            <tbody><tr v-for="[label,row] in entries" :key="label"><td>{{ label }}</td><td>{{ row.qty }}</td>
              <td :class="sign(row.profit)">{{ money(row.profit) }}</td><td>{{ (100*row.profit/row.cost).toFixed(2) }}%</td></tr></tbody>
          </table>
        </template>
        <div v-if="days.length">
          <b>收盘资产（元）</b> · 初始 100,000 → {{ days[0] }}　{{ money(t.scores[days[0]].equity) }}
          <svg role="img" aria-label="收盘资产走势" viewBox="0 0 600 110" style="display:block;width:100%;max-width:760px;height:130px">
            <path :d="'M10 '+stats.marks[0].y+' H590'" stroke="currentColor" opacity=".3" stroke-dasharray="4 4"/>
            <polyline :points="stats.marks.map(m=>m.x+','+m.y).join(' ')" fill="none" stroke="#2984cc" stroke-width="2"/>
            <circle v-for="m in stats.marks" :key="m.day" :cx="m.x" :cy="m.y" r="4" fill="#2984cc">
              <title>{{ m.day }} · {{ money(m.v) }} 元</title>
            </circle>
          </svg>
          <small>按已结算日期等距绘制，含 {{ days.filter(d=>t.scores[d].estimated).length }} 个估算日。回撤从本金起算，不含盘中波动。</small>
        </div>
        <small v-else>首次收盘结算后显示资产曲线。</small>
      </template>
      <template v-else>
        <div>累计 {{ history.length }} 笔 · 费用及滑点 {{ money(expenses) }} 元 · 净收益率 {{ ((score.equity/initial-1)*100).toFixed(2) }}% {{ score.estimated ? "（估算）" : "" }}</div>
        <small>当日盈亏以昨收为基准，缺报价时用昨收或最近模拟成交价估算。手动跳过收盘不结算。</small>
        <div v-for="d in days" :key="d" class="row wrap">
          <button class="link" @click="jump(d,54000)">{{ d }}</button>
          {{ t.scores[d].count }} 笔 · 收盘资产 {{ money(t.scores[d].equity) }} {{ t.scores[d].estimated ? "（估算）" : "" }}
          <b :class="sign(t.scores[d].profit)">盈亏 {{ money(t.scores[d].profit) }}</b>
        </div>
      </template>
    </div>
    </template>
    </template>
  </section>
</template>

<style scoped>
.training {padding:10px 14px;margin:8px 0;font-variant-numeric:tabular-nums}
.training .row {gap:10px;margin:3px 0}
.records {max-height:148px;overflow:auto;overflow-wrap:anywhere}
input[type=number] {width:100px}
form input {flex:1;min-width:160px}
</style>
