import {clock,kinds,type Kind,type defaultRules} from "./replay";

export type Preset={name:string;rules:ReturnType<typeof defaultRules>;kind:Kind;source:string;window:number};
export type Signal={code:string;at:number;price:number;ret:number|null;status:string};
export type Report={rows:Signal[];completed:number;wins:number;pending:number;missing:number;mean:number|null};
export type Entry={day:string;preset:Preset;report:Report};

export function aggregate(entries:Entry[]){
  const groups=new Map<string,Entry[]>();
  for(const entry of entries){
    const label=entry.preset.name;
    if(!groups.has(label)) groups.set(label,[]);
    groups.get(label)!.push(entry);
  }
  return Array.from(groups.values(),group=>{
    let completed=0,wins=0,pending=0,missing=0,total=0,sum=0;
    for(const {report:r} of group){
      completed+=r.completed;wins+=r.wins;pending+=r.pending;missing+=r.missing;
      total+=r.rows.length;sum+=(r.mean??0)*r.completed;
    }
    return {preset:group[0].preset,days:group.length,total,completed,wins,pending,missing,
      mean:completed?sum/completed:null};
  });
}

export function cell(value:unknown){
  let text=String(value??"");
  if(typeof value==="string" && /^\s*[=+@-]/.test(text)) text="'"+text;
  return '"'+text.replaceAll('"','""')+'"';
}
function metrics(r:Omit<Report,"rows">){
  return [r.completed,r.wins,r.completed?Number((100*r.wins/r.completed).toFixed(4)):null,
    r.mean==null?null:Number(r.mean.toFixed(4)),r.pending,r.missing];
}
export function exportReport(entries:Entry[],excluded:string[],horizon:number,second:number){
  const lines:string[]=[];
  const add=(...values:unknown[])=>lines.push(values.map(cell).join(","));
  add("信号回测","截止时刻",clock(second),"观察分钟",horizon,"每股每日首次匹配，5分钟采样，未模拟交易成本或成交限制");
  if(excluded.length) add("失败日期（整日排除）",...excluded);
  add("策略","分类","来源","涨速窗口（分钟）","最低涨幅%","最高涨幅%","最低涨速%","最低成交量（手）","关键词","排除ST");
  const groups=aggregate(entries);
  for(const {preset:p} of groups){
    const r=p.rules;
    add(p.name,kinds[p.kind],p.source,p.window,r.low,r.high,r.speed,r.volume,r.keyword,r.exclude_st?"是":"否");
  }
  const fields=["信号数","已完成","上涨数","胜率%","平均涨跌%","待观察","跨收盘或无新成交"];
  add("汇总策略","有效天数",...fields);
  for(const g of groups) add(g.preset.name,g.days,g.total,...metrics(g));
  add("逐日策略","日期",...fields);
  for(const e of entries) add(e.preset.name,e.day,e.report.rows.length,...metrics(e.report));
  add("信号策略","日期","代码","信号时间","信号价","状态","涨跌%");
  for(const {preset,day,report} of entries) for(const x of report.rows)
    add(preset.name,day,x.code+"\t",clock(x.at),x.price,x.status,x.ret==null?null:Number(x.ret.toFixed(4)));
  saveCsv("信号回测-"+entries[0].day+"-"+horizon+"分钟.csv",lines);
}

export function saveCsv(filename:string,lines:string[]){
  const a=document.createElement("a");
  a.href=URL.createObjectURL(new Blob(["\ufeff",lines.join("\r\n")],{type:"text/csv;charset=utf-8"}));
  a.download=filename;
  a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),10000);
}
