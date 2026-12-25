<script setup lang="ts">
import {computed,onBeforeUnmount,reactive,ref,watch} from "vue";
import {api,clock,color,pct,useReplay,seconds,kinds} from "./replay";
import {cell,saveCsv,type Preset} from "./strategyReport";
const props=defineProps<{days:string[];active:Preset;disabled:boolean}>();
const r=useReplay();
type Result={
  curve:{day:string;equity:number;cash:number;drawdown:number;stale:number}[];
  fills:{day:string;at:number;code:string;side:string;price:number;qty:number;fee:number;profit:number|null;signal:number;reason:string}[];
  positions:{day:string;code:string;mark:number;cost:number;qty:number}[];
  blocked:number;fees:number;slippage:number;drawdown:number;ratio:number|null;
  realized:number;closed:number;wins:number;gain:number;
};
const modes={equal:"本金等分",cash:"剩余现金按空位等分",fixed:"单笔固定预算"};
const form=reactive({capital:100000,slots:5,rate:3,slip:1,allocation:"equal" as keyof typeof modes,
  fixed:10000,exitTime:"09:30",take:0,loss:0,trail:0});
const exitAt=computed(()=>seconds(form.exitTime));
const lunch=computed(()=>exitAt.value>41400 && exitAt.value<46800);
const triggers={take:"止盈",loss:"止损",trail:"移动止盈回撤"};
const busy=ref(false), result=ref<Result>(), error=ref("");
const money=(n:number)=>(n/100).toLocaleString("zh-CN",{minimumFractionDigits:2,maximumFractionDigits:2});
const points=computed(()=>{
  const values=[form.capital*100,...(result.value?.curve??[]).map(v=>v.equity)];
  const min=Math.min(...values), range=Math.max(...values)-min;
  return values.map((v,i)=>({x:12+576*i/Math.max(1,values.length-1),y:range?100-86*(v-min)/range:57,
    label:(i?result.value!.curve[i-1].day:"初始")+" · "+money(v)+" 元"}));
});
let request:AbortController|undefined;
function clear(){
  request?.abort(); request=undefined; busy.value=false;result.value=undefined;error.value="";
}
watch([form,()=>props.days,()=>props.active,()=>props.disabled,()=>r.day,()=>r.now,()=>r.playing],clear,{deep:true});
onBeforeUnmount(clear);
function download(){
  const v=result.value;
  if(!v) return;
  const lines:string[]=[];
  const row=(...values:unknown[])=>lines.push(values.map(cell).join(","));
  const p=props.active, rules=p.rules;
  row("模拟交易报告","每日截止",clock(r.now),"金额单位","元","按所选日期执行 T+1，非连续日期可能跨多个交易日");
  row("分类","来源","窗口分钟","最低涨幅%","最高涨幅%","最低涨速%","最低量（手）","关键词","排除ST");
  row(kinds[p.kind],p.source,p.window,rules.low,rules.high,rules.speed,rules.volume,rules.keyword,rules.exclude_st?"是":"否");
  row("本金","持仓上限","分配方式","固定预算","双向费率（万分之）","单边滑点（分）","定时卖出","止盈%","止损%","移动止盈回撤%");
  row(form.capital,form.slots,modes[form.allocation],form.allocation==="fixed"?form.fixed:null,
      form.rate,form.slip,form.exitTime,form.take,form.loss,form.trail);
  row("期末资产","收益%","最大回撤%","平仓笔数","胜率%","盈亏比","已实现盈亏","手续费","滑点成本","未成交笔数");
  row(v.curve.at(-1)!.equity/100,v.gain,v.drawdown,v.closed,v.closed?v.wins*100/v.closed:null,
      v.ratio,v.realized/100,v.fees/100,v.slippage/100,v.blocked);
  row("日期","现金","总资产","回撤%","沿用前价只数");
  for(const d of v.curve) row(d.day,d.cash/100,d.equity/100,d.drawdown,d.stale);
  row("成交日期","触发时间","成交时间","代码","方向","原因","成交价","股数","费用","净盈亏");
  for(const f of v.fills) row(f.day,clock(f.signal),clock(f.at),f.code+"\t",f.side,f.reason,
    f.price/100,f.qty,f.fee/100,f.profit==null?null:f.profit/100);
  row("期末持仓","买入日期","股数","含费成本","估值价","浮盈亏");
  for(const x of v.positions) row(x.code+"\t",x.day,x.qty,x.cost/100,x.mark/100,(x.mark*x.qty-x.cost)/100);
  saveCsv("模拟交易-"+v.curve[0].day+"至"+v.curve.at(-1)!.day+".csv",lines);
}
async function run(){
  clear();
  const controller=request=new AbortController();
  busy.value=true;
  try{
    const data=await api("simulation",{method:"POST",signal:controller.signal,headers:{"Content-Type":"application/json"},
      body:JSON.stringify({...form,exit_at:exitAt.value,fixed:form.allocation==="fixed"?form.fixed:10000,...props.active,days:props.days,day:r.day,second:r.now})});
    if(!controller.signal.aborted) result.value=data;
  }catch{if(!controller.signal.aborted) error.value="模拟失败，请检查参数和所选日期行情后重试";}
  finally{if(request===controller) busy.value=false;}
}
</script>
<template>
  <details class="simulation">
    <summary>T+1 模拟交易与资金曲线</summary>
    <small>仅使用当前条件和上方选中的 {{days.length}} 天，每天截止 {{clock(r.now)}}，独立计算，不写入训练账户。每股每天首次匹配后按下一笔尝试买入，按 100 股取整。下一个所选日期起才可卖出，日期可能不连续。</small>
    <form class="row wrap" @submit.prevent="run">
      <label>本金（元）<input type="number" required min="1000" max="100000000" v-model.number="form.capital"/></label>
      <label>持仓上限<input type="number" required min="1" max="20" v-model.number="form.slots"/></label>
      <label>双向费率（万分之）<input type="number" required min="0" max="100" step="0.1" v-model.number="form.rate"/></label>
      <label>单边滑点（分）<input type="number" required min="0" max="100" v-model.number="form.slip"/></label>
      <label>仓位分配<select v-model="form.allocation"><option v-for="(label,key) in modes" :key="key" :value="key">{{label}}</option></select></label>
      <label v-if="form.allocation==='fixed'">单笔预算（元）<input type="number" required min="1" max="100000000" v-model.number="form.fixed"/></label>
      <label>定时卖出<input type="time" required min="09:30" max="15:00" v-model="form.exitTime"/></label>
      <label v-for="(label,key) in triggers" :key="key">{{label}}（%）<input type="number" min="0" max="100" required step="0.01" v-model.number="form[key]"/></label>
      <small v-if="lunch">定时卖出不能设在午休期间</small>
      <small v-else-if="exitAt>r.now">尚未到定时卖出时间，仅检查价格触发。</small>
      <button v-if="!busy" :disabled="lunch||disabled||r.playing||!r.synced||!days.length||r.now<34200">运行交易模拟</button>
      <button v-else type="button" @click="clear">取消模拟</button>
    </form>
    <p><small>阈值填 0 关闭。定时卖出按到点后的首笔（含到点）尝试。此前按买入成交价计算涨跌，移动止盈从可卖日起记录高于买价的峰值，按峰值回撤触发。最先触发的规则按下一笔尝试成交。</small></p>
    <small v-if="exitAt===34200 && (form.take||form.loss||form.trail)">09:30 即尝试卖出，推迟定时卖出可启用盘中止盈止损。</small>
    <small>跳过估算涨停价买入、跌停价卖出及越界报价，卖出失败留待下一日。未模拟排队、成交量限制、分红送转及额外税费。最大回撤按每日截止时的总资产计算。</small>
    <p v-if="error">{{error}}</p>
    <template v-if="result">
      <div class="row wrap">
        <button @click="download">导出模拟报告</button>
        <b>期末资产 {{money(result.curve.at(-1)!.equity)}} 元</b>
        <b :class="color(result.gain)">收益 {{pct(result.gain)}}</b>
        <b>最大回撤 {{result.drawdown.toFixed(2)}}%</b>
        <span>已平仓 {{result.closed}} 笔</span>
        <span>胜率 {{result.closed?(100*result.wins/result.closed).toFixed(1)+"%":"—"}}</span>
        <span title="平均盈利金额除以平均亏损绝对值，缺任一项时不显示">盈亏比 {{result.ratio?.toFixed(2)??"—"}}</span>
      </div>
      <small>已实现 {{money(result.realized)}} 元 · 手续费 {{money(result.fees)}} 元 · 滑点成本 {{money(result.slippage)}} 元 · 未成交 {{result.blocked}} 笔（含仓位或资金不足）</small>
      <svg viewBox="0 0 600 116" role="img" aria-label="模拟资金曲线">
        <path :d="'M12 '+points[0].y+' H588'" stroke="currentColor" stroke-dasharray="4 4" opacity=".4"/>
        <polyline :points="points.map(p=>p.x+','+p.y).join(' ')" fill="none" stroke="currentColor" stroke-width="2"/>
        <circle v-for="p in points" :key="p.x" :cx="p.x" :cy="p.y" r="4" fill="currentColor"><title>{{p.label}}</title></circle>
      </svg>
      <div class="row wrap"><small>初始 {{money(form.capital*100)}} 元</small><small class="right">{{result.curve.at(-1)!.day}}</small></div>
      <div class="scroll"><table><thead><tr><th>日期</th><th>现金</th><th>总资产</th><th>回撤</th></tr></thead>
        <tbody><tr v-for="d in result.curve" :key="d.day"><td>{{d.day}} <small v-if="d.stale">{{d.stale}} 只沿用前价</small></td>
          <td>{{money(d.cash)}}</td><td>{{money(d.equity)}}</td><td>{{d.drawdown.toFixed(2)}}%</td></tr></tbody></table></div>
      <p>期末持仓 {{result.positions.length}} 只</p>
      <div v-for="p in result.positions" :key="p.code" class="row wrap">
        {{p.code}} {{r.names[p.code]}} · {{p.qty}} 股 · 估值价 {{money(p.mark)}} · 浮盈亏 {{money(p.mark*p.qty-p.cost)}} 元
      </div>
      <details v-if="result.fills.length"><summary>成交明细（{{result.fills.length}} 笔）</summary>
        <div class="scroll"><table><thead><tr><th>日期</th><th>信号</th><th>成交</th><th>代码</th><th>方向</th><th>原因</th><th>成交价</th><th>股数</th><th>费用</th><th>净盈亏</th></tr></thead>
          <tbody><tr v-for="(f,i) in result.fills" :key="i"><td>{{f.day}}</td><td>{{f.signal?clock(f.signal):"—"}}</td><td>{{clock(f.at)}}</td>
            <td>{{f.code}}</td><td>{{f.side}}</td><td>{{f.reason}}</td><td>{{money(f.price)}}</td><td>{{f.qty}}</td><td>{{money(f.fee)}}</td><td>{{f.profit==null?"—":money(f.profit)}}</td></tr></tbody></table></div>
      </details>
    </template>
  </details>
</template>
<style scoped>
.simulation{padding:10px 0}
summary{cursor:pointer;font-weight:600;margin-bottom:8px}
input{width:100px}
.row{margin:10px 0}
svg{display:block;width:100%;max-height:180px;margin-top:10px}
table{white-space:nowrap}
</style>
