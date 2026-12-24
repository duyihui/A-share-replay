import { reactive, watch } from "vue";

interface Point { day:string; at:number; code:string; name:string }
export interface Fill extends Point { side:"买入"|"卖出"; price:number; qty:number }
interface Journal {
  enabled:boolean; blind:boolean; auto:boolean;
  fills:Fill[]; notes:(Point & {text:string})[];
  scores:Record<string,{ equity:number; profit:number; count:number; estimated:boolean }>;
}
const key = "replay.training.v1";
const empty = ():Journal => ({enabled:false,blind:false,auto:false,fills:[],notes:[],scores:{}});
export const storage = reactive({warning:""});
export const training = reactive(empty());
try {
  const data = JSON.parse(localStorage.getItem(key) || "null");
  if (data && Array.isArray(data.fills) && Array.isArray(data.notes) && data.scores)
    Object.assign(training,data);
} catch { storage.warning = "训练记录读取失败"; }
watch(training, () => {
  try { localStorage.setItem(key, JSON.stringify(training)); }
  catch { storage.warning = "训练记录未能保存，请勿刷新"; }
});
export function clearJournal() {
  if (confirm("清空所有模拟交易、成绩、笔记和书签，恢复 10 万元本金？"))
    Object.assign(training,{fills:[],notes:[],scores:{}});
}
export const visibleAt = (p:Point,day:string,at:number) =>
  p.day < day || (p.day === day && p.at <= at);
export function markers(code:string, day:string, at:number) {
  return training.enabled ? training.fills.filter(f => f.code === code && f.day === day && f.at <= at) : [];
}
export const initial = 10000000; // All monetary amounts in cents.
export function ledger(day:string,at:number) {
  const positions = new Map<string,{code:string;name:string;qty:number;available:number;cost:number;last:number;opening:number;prior:number}>();
  let cash = initial, openingCash = initial, count = 0;
  for (const f of training.fills) {
    if (!visibleAt(f,day,at)) break;
    const p = positions.get(f.code) ?? {code:f.code,name:f.name,qty:0,available:0,cost:0,last:0,opening:0,prior:0};
    const total = f.qty*f.price;
    if (f.side === "买入") {
      cash -= total;
      p.cost += total;
      p.qty += f.qty;
      if (f.day < day) p.available += f.qty;
    } else {
      cash += total;
      p.cost -= Math.round(p.cost*f.qty/p.qty);
      p.qty -= f.qty;
      p.available -= f.qty;
    }
    p.last = f.price;
    if (f.day < day) {
      openingCash = cash;
      p.opening = p.qty;
      p.prior = p.last;
    } else count++;
    positions.set(f.code,p);
  }
  return {cash,openingCash,count,positions:[...positions.values()].filter(p=>p.qty || p.opening)};
}
export function valueAccount(book:ReturnType<typeof ledger>, quotes:Record<string,[number,number]> = {}) {
  let equity = book.cash, opening = book.openingCash, estimated = false;
  const holdings = book.positions.map(p=>{
    const [price,close] = quotes[p.code] ?? [0,0];
    const mark = Math.round(price*100) || Math.round(close*100) || p.last;
    if ((p.qty && !price) || (p.opening && !close)) estimated = true;
    equity += p.qty*mark;
    opening += p.opening*(Math.round(close*100) || p.prior);
    return {...p,mark,gain:p.qty*mark-p.cost};
  }).filter(p=>p.qty);
  return {holdings,score:{equity,profit:equity-opening,count:book.count,estimated}};
}
