import { reactive, watch, nextTick } from "vue";

interface Point { day:string; at:number; code:string; name:string }
export interface Fill extends Point { side:"买入"|"卖出"; price:number; qty:number; fee?:number; reference?:number; tag?:string }
interface Journal {
  enabled:boolean; blind:boolean; auto:boolean;
  fills:Fill[]; notes:(Point & {text:string})[];
  scores:Record<string,{ equity:number; profit:number; count:number; estimated:boolean }>;
}
const key = "replay.training.v1";
const empty = ():Journal => ({enabled:false,blind:false,auto:false,fills:[],notes:[],scores:{}});
export const challenge=reactive({active:false,busy:false,error:"",symbol:"",priorAuto:false});
export const storage = reactive({warning:""});
export const training = reactive(empty());
try {
  const data = JSON.parse(localStorage.getItem(key) || "null");
  if (data && Array.isArray(data.fills) && Array.isArray(data.notes) && data.scores)
    Object.assign(training,data);
} catch { storage.warning = "训练记录读取失败"; }
type Account = {id:number;name:string};
export const vault = reactive({accounts:[] as Account[], id:0, busy:false, saving:false, error:"", conflict:false});
let revision=0, saved="", switching=false;
const encode=()=>JSON.stringify({fills:training.fills,notes:training.notes,scores:training.scores});
let browser=encode();
async function request(path="",method="GET",body?:string) {
  const response=await fetch("/api/journals"+path,{method,body,headers:{"Content-Type":"application/json"}});
  if(!response.ok) {
    const detail=(await response.json()).detail;
    throw new Error(typeof detail==="string"?detail:"训练记录格式不兼容");
  }
  return response.json();
}
export async function listAccounts(){
  try { vault.accounts=await request(); }
  catch { vault.error="无法读取本地账户，请检查新版服务"; }
}
export async function flush(){
  if(!vault.id || vault.saving || vault.conflict || switching) return;
  vault.saving=true;
  try {
    while(saved!==encode()){
      const body=encode();
      const result=await request("/"+vault.id+"?revision="+revision,"PUT",body);
      revision=result.revision;
      saved=body;
    }
    vault.error="";
  } catch(e) {
    vault.error=String(e);
    vault.conflict=vault.error.includes("版本已变化");
  } finally { vault.saving=false; }
}
export async function switchAccount(id:number,name="",copy=false){
  if(vault.busy || vault.saving || (vault.id && saved!==encode() && !copy)) return;
  vault.busy=true;
  try {
    const payload=copy?encode():JSON.stringify({fills:[],notes:[],scores:{}});
    let result;
    if(name){
      const created:Account=await request("","POST",JSON.stringify({name,journal:JSON.parse(payload)}));
      vault.accounts.push(created);
      id=created.id;
      result={revision:1,journal:JSON.parse(payload)};
    } else result=id?await request("/"+id):{revision:0,journal:JSON.parse(browser)};
    switching=true;
    vault.id=id;
    revision=result.revision;
    Object.assign(training,result.journal);
    saved=encode();
    vault.error="";
    vault.conflict=false;
    await nextTick();
  } catch(e) {vault.error=String(e);}
  finally {switching=false;vault.busy=false;}
  if(vault.id && saved!==encode() && !vault.error) void flush();
}
watch(training, () => {
  if(switching) return;
  if(vault.id){
    if(saved!==encode()) void flush();
    return;
  }
  browser=encode();
  try {
    localStorage.setItem(key, JSON.stringify({...JSON.parse(browser),enabled:training.enabled,blind:training.blind,auto:training.auto}));
  } catch { storage.warning = "浏览器记录未能保存，请勿刷新"; }
});
watch(()=>[training.enabled,training.blind,training.auto],()=>{
  if(!vault.id) return;
  try {
    const previous=JSON.parse(localStorage.getItem(key) || "null") ?? JSON.parse(browser);
    localStorage.setItem(key,JSON.stringify({...previous,enabled:training.enabled,blind:training.blind,auto:training.auto}));
  } catch {storage.warning="当前浏览器训练偏好保存失败";}
});
window.addEventListener("beforeunload",e=>{
  if(vault.id && saved!==encode()){e.preventDefault();e.returnValue=true;}
});
export function clearJournal() {
  if (confirm("清空当前账户的模拟交易、成绩、笔记和书签，恢复 10 万元本金？"))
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
  const realized:{profit:number;tag:string}[]=[];
  let cash = initial, openingCash = initial, count = 0;
  for (const f of training.fills) {
    if (!visibleAt(f,day,at)) break;
    const p = positions.get(f.code) ?? {code:f.code,name:f.name,qty:0,available:0,cost:0,last:0,opening:0,prior:0};
    const total = f.qty*f.price;
    if (f.side === "买入") {
      cash -= total + (f.fee ?? 0);
      p.cost += total + (f.fee ?? 0);
      p.qty += f.qty;
      if (f.day < day) p.available += f.qty;
    } else {
      cash += total - (f.fee ?? 0);
      const basis=Math.round(p.cost*f.qty/p.qty);
      realized.push({profit:total-(f.fee??0)-basis,tag:f.tag || "未标记"});
      p.cost -= basis;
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
  return {cash,openingCash,count,realized,positions:[...positions.values()].filter(p=>p.qty || p.opening)};
}
// FIFO attribution is a separate view; the ledger continues to use average cost.
export function entryStats(fills:Fill[]){
  const lots=new Map<string,{tag:string;qty:number;cost:number}[]>();
  const groups=new Map<string,{qty:number;cost:number;profit:number}>();
  for(const f of fills){
    const queue=lots.get(f.code)??[];
    if(f.side==="买入"){
      queue.push({tag:f.tag||"未标记",qty:f.qty,cost:f.qty*f.price+(f.fee??0)});
      lots.set(f.code,queue);
      continue;
    }
    let left=f.qty,fee=f.fee??0;
    while(left && queue.length){
      const lot=queue[0],qty=Math.min(left,lot.qty);
      const cost=Math.round(lot.cost*qty/lot.qty),part=Math.round(fee*qty/left);
      const row=groups.get(lot.tag)??{qty:0,cost:0,profit:0};
      row.qty+=qty;
      row.cost+=cost;
      row.profit+=qty*f.price-part-cost;
      groups.set(lot.tag,row);
      lot.cost-=cost;
      lot.qty-=qty;
      left-=qty;
      fee-=part;
      if(!lot.qty) queue.shift();
    }
  }
  return groups;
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
