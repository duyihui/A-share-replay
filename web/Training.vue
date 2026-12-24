<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useReplay, clock, seconds, tradeCount } from "./replay";
import { training as t, initial, visibleAt, clearJournal, storage, type Fill } from "./training";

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
const ready = computed(()=>r.synced && !r.playing && !r.loading && r.preview==null && !r.full);
const reason = computed(()=>{
  if (r.full) return "请关闭查看全天";
  if (r.playing) return "暂停后可下单";
  if (!ready.value) return "等待行情同步";
  const last = t.fills.at(-1);
  if (last && !visibleAt(last,r.day,r.now)) return "历史回看中，不能插入交易";
  if (r.now<34200 || r.now>54000 || (r.now>41400 && r.now<46800)) return "非模拟交易时段";
  if (!r.code) return "请先选择个股";
  if (!(price.value>0)) return "暂无可用成交价";
  if (!Number.isSafeInteger(qty.value) || qty.value<=0 || qty.value%100) return "请输入 100 的正整数倍";
  return "";
});
const canBuy = computed(()=>!reason.value && qty.value*price.value<=r.book.cash &&
  (r.book.positions.length<200 || r.book.positions.some(p=>p.code===r.code)));
const canSell = computed(()=>!reason.value && qty.value<=(position.value?.available ?? 0));
const point = () => ({day:r.day, at:r.now, code:r.code, name:r.names[r.code] || ""});
function order(side:Fill["side"]) {
  if (!(side==="买入" ? canBuy.value : canSell.value)) return;
  t.fills.push({...point(),side,price:price.value,qty:qty.value});
  for (const day of Object.keys(t.scores)) if (day>=r.day) delete t.scores[day];
  tab.value="交易";
}
const visible = (p:Fill | typeof t.notes[number]) => visibleAt(p,r.day,r.now);
const history = computed(()=>t.fills.filter(visible).reverse());
const days = computed(()=>Object.keys(t.scores).filter(d=>d<r.day || (d===r.day && r.now>=54000)).sort().reverse());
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
    <div class="row wrap">
      <b>模拟账户</b>
      <span>总资产 <b>{{ money(score.equity) }}</b>{{ score.estimated ? "（估算）" : "" }}</span>
      <span>现金 {{ money(r.book.cash) }}</span>
      <span>今日 <b :class="sign(score.profit)">{{ money(score.profit) }}</b></span>
      <span>累计 <b :class="sign(score.equity-initial)">{{ money(score.equity-initial) }}</b></span>
      <label><input type="checkbox" v-model="t.blind" />盲盘训练</label>
      <label><input type="checkbox" v-model="t.auto" />收盘连续播放</label>
      <button :disabled="!r.nextDay || r.loading" @click="r.advanceDay()">下一交易日 {{ r.nextDay }}</button>
      <small v-if="r.nextDay">仅按本地日期换日，跳过缺失日期</small>
      <button class="right" @click="clearJournal">重开训练</button>
    </div>
    <div class="row wrap">
      <b>{{ r.names[r.code] }} {{ r.code }} {{ price ? money(price) : "—" }}</b>
      <label>股数 <input aria-label="模拟股数" type="number" min="100" step="100" v-model.number="qty" /></label>
      <button class="up" :disabled="!canBuy" @click="order('买入')">模拟买入</button>
      <button class="down" :disabled="!canSell" @click="order('卖出')">模拟卖出</button>
      <small>可卖 {{ position?.available ?? 0 }} 股 · {{ reason || (!canBuy && !canSell ? "资金或可卖数量不足，或持仓已满" : "最近成交价撮合 · 次日可卖 · 不计费用、排队及滑点") }}</small>
      <small class="up" v-if="storage.warning">{{ storage.warning }}</small>
    </div>
    <div class="row wrap">
      <button v-for="label in ['持仓','交易','笔记与书签','每日成绩']" :key="label" :class="{chosen:tab===label}" @click="tab=label">{{ label }}</button>
      <small>本金 10 万元 · 仅保存在当前浏览器和端口 · 15:00 记录成绩</small>
    </div>
    <div class="records">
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
        <small v-if="!history.length">当前时刻前暂无交易</small>
        <div v-for="(f,i) in history" :key="i" class="row wrap">
          <button class="link" @click="jump(f.day,f.at,f.code)">{{ f.day }} {{ clock(f.at) }}</button>
          {{ f.name }} {{ f.code }} <b :class="f.side==='买入'?'up':'down'">{{ f.side }}</b>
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
          <button @click="t.notes.splice(t.notes.indexOf(n),1)">删除</button>
        </div>
      </template>
      <template v-else>
        <small>当日盈亏以昨收为基准，缺报价时用昨收或最近模拟成交价估算。手动跳过收盘不结算。</small>
        <div v-for="d in days" :key="d" class="row wrap">
          <button class="link" @click="jump(d,54000)">{{ d }}</button>
          {{ t.scores[d].count }} 笔 · 收盘资产 {{ money(t.scores[d].equity) }} {{ t.scores[d].estimated ? "（估算）" : "" }}
          <b :class="sign(t.scores[d].profit)">盈亏 {{ money(t.scores[d].profit) }}</b>
        </div>
      </template>
    </div>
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
