export default function render({parentElement, data}) {
  let root = parentElement.querySelector(".intraday");
  if (!root) {
    root = document.createElement("div");
    root.className = "intraday";
    root.innerHTML = `
      <style>
        .intraday{display:flex;height:438px;gap:14px;font:13px system-ui,sans-serif;font-variant-numeric:tabular-nums}
        .graph{flex:1;min-width:0;position:relative}
        canvas{display:block;width:100%;height:100%;cursor:crosshair}
        .list{width:34%;min-width:330px;overflow:auto;scrollbar-gutter:stable;border:1px solid #e0e6ed;border-radius:8px}
        table{border-collapse:collapse;width:100%;table-layout:fixed;white-space:nowrap;font-size:12px}
        th,td{text-align:right;padding:6px 4px;border-bottom:1px solid #edf0f4}
        th{background:#f3f6fa;color:#53647a;position:sticky;top:0}
        td{height:29px;box-sizing:border-box;padding:0 6px}
        th{z-index:1}
        tbody tr:hover,.latest{background:#edf5ff;color:#203857}
        .spacer td{padding:0;border:0}
        .compact{flex-direction:column;gap:6px}.compact .list{width:100%;min-width:0;height:142px}
        .dark .list,.dark td,.dark th{border-color:#304259}
        .dark th{background:#1b2b42;color:#afc0d7}
        .dark tbody tr:hover,.dark .latest{background:#223e5e;color:#e8f2ff}
        .dense td{height:23px;font-size:11px}
      </style>
      <div class="graph"><canvas role="img" aria-label="分时价格与成交量"></canvas></div>
      <div class="list"><table style="min-width:314px"><thead><tr><th>回放时间</th><th>成交价</th><th>成交量(手)</th><th>买卖</th></tr></thead><tbody></tbody></table></div>`;
    parentElement.appendChild(root);
  }
  const canvas = root.querySelector("canvas"), body = root.querySelector("tbody");
  root.classList.toggle("dark",!!data.dark);
  root.classList.toggle("dense",!!data.compact);
  const rowHeight=data.compact?23:29;
  const {times, prices, volumes, sides, close, limit, title, detail} = data;
  const fmt = n => n.toLocaleString("zh-CN");
  const stamp = m => [Math.floor(m/60), Math.floor(m)%60].map(n=>String(n).padStart(2,"0")).join(":");
  const clock = t => stamp(t/60)+":"+String(t%60).padStart(2,"0");
  const list=root.querySelector(".list");
  if(root.code!==data.code || times.length<root.count) list.scrollTop=0;
  root.code=data.code;
  root.count=times.length;
  // A small window of rows keeps long trading days responsive.
  function showTrades(){
    const first=Math.max(0,Math.floor(list.scrollTop/rowHeight)-5);
    const last=Math.min(first+28,times.length);
    const rows=[];
    const spacer=n=>'<tr class="spacer"><td colspan="4" style="height:'+n*rowHeight+'px"></td></tr>';
    if(first)rows.push(spacer(first));
    for(let i=first;i<last;i++){
      const j=times.length-1-i, price=prices[j], side=sides[j];
      const color=side===0?red:side===1?green:gray;
      const priceColor=price>close?red:price<close?green:"inherit";
      rows.push(`<tr class="${i===0?"latest":""}"><td>${clock(times[j])}</td>
        <td style="color:${priceColor}">${price.toFixed(2)}</td>
        <td style="color:${color}">${fmt(volumes[j])}</td>
        <td style="color:${color}">${side===0?"B 买":side===1?"S 卖":"未分类"}</td></tr>`);
    }
    if(last<times.length)rows.push(spacer(times.length-last));
    body.innerHTML=rows.join("");
  }
  const lastTime=times[times.length-1];
  const step=detail?1:60;
  const start=detail?lastTime-59:Math.min(570,Math.floor(times[0]/60));
  const trading = m => detail || m < 691 ? m : Math.max(691,m-89);
  const end=detail?lastTime:Math.max(811,trading(lastTime/60));
  const bars=[];
  let firstTick=0;
  while(times[firstTick]/step<start) firstTick++;
  for(let i=firstTick;i<times.length;i++){
    const t=Math.floor(times[i]/step);
    if(!bars.length || bars[bars.length-1][0]!==t)bars.push([t,0,0,0,0,i]);
    const bar=bars[bars.length-1];
    bar[1]+=volumes[i];
    bar[sides[i]===0?2:sides[i]===1?3:4]+=volumes[i];
    bar[5]=i;
  }
  const maxVol=Math.max(1,...bars.map(r=>r[1]));
  const red=data.dark?"#ff7783":"#d72c38", green=data.dark?"#46d5a3":"#00835b";
  const gray=data.dark?"#a5b6cc":"#8898ac", blue=data.dark?"#88baff":"#1971c2";
  list.onscroll=showTrades;
  showTrades();
  function draw(){
    root.classList.toggle("compact",root.clientWidth<790);
    const w=canvas.clientWidth,h=canvas.clientHeight,dpr=window.devicePixelRatio||1;
    if(w<120 || h<100) return;
    if(canvas.width!==Math.round(w*dpr)||canvas.height!==Math.round(h*dpr)){
      canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);
    }
    const c=canvas.getContext("2d");
    c.setTransform(dpr,0,0,dpr,0,0); c.clearRect(0,0,w,h);
    const left=52,right=w-56,top=48,bottom=h-25,mid=Math.round(h*.66);
    const unit=(right-left)/(end-start+1);
    const x=m=>left+(trading(m)-start+.5)*unit;
    const y=p=>top+(1-(p/close-1)/limit)*(mid-top)/2;
    function text(s,a,b,color=data.dark?gray:"#64748b",align="left",font="12px system-ui"){
      c.font=font;c.fillStyle=color;c.textAlign=align;c.fillText(s,a,b);
    }
    function line(a,b,d,e,color=data.dark?"#304259":"#e3e9f0"){
      c.beginPath();c.moveTo(a,b);c.lineTo(d,e);c.strokeStyle=color;c.stroke();
    }
    const last=prices[prices.length-1],pct=(last/close-1)*100;
    text(title+" ¥"+last.toFixed(2)+"  "+(pct>=0?"+":"")+pct.toFixed(2)+"%",3,17,pct>=0?red:green,"left","bold 14px system-ui");
    for(let i=-2;i<=2;i++){
      const p=close*(1+i*limit/2),py=y(p),color=i>0?red:i<0?green:gray;
      line(left,py,right,py,i===0?gray:undefined);
      text(p.toFixed(2),left-5,py+4,color,"right");
      text((i*limit*50).toFixed(1)+"%",right+5,py+4,color);
    }
    const marks=detail?(w<470?[start,end]:[start,start+20,start+40,end]):
        (w<470?[570,690,900]:[570,630,690,840,900]);
    for(const m of marks){
      line(x(m),top,x(m),bottom);
      text(detail?clock(m):m===690?"11:30/13:00":stamp(m),x(m),h-6,undefined,"center");
    }
    line(left,bottom,right,bottom);
    c.beginPath();
    for(let i=firstTick;i<times.length;i++) c.lineTo(x(times[i]/step),y(prices[i]));
    c.strokeStyle=blue;c.lineWidth=1.5;c.stroke();c.lineWidth=1;
    c.fillStyle=blue;c.beginPath();c.arc(x(lastTime/step),y(last),3,0,Math.PI*2);c.fill();
    let lastLabel = -Infinity;
    for (const [i,label] of data.boards || []) {
      if (i < firstTick || i >= times.length) continue;
      const sx=x(times[i]/step), sy=y(prices[i]);
      const ink=label==="炸板"?(data.dark?"#ffbd67":"#b56309"):label==="回封"?(data.dark?"#c8a7ff":"#7651bb"):red;
      c.fillStyle=ink;c.beginPath();c.arc(sx,sy,3.5,0,Math.PI*2);c.fill();
      if (sx-lastLabel>31) {
        text(label,sx,sy<top+18?sy+18:sy-8,ink,"center","bold 12px system-ui");
        lastLabel=sx;
      }
    }
    for (const f of data.fills || []) {
      if (detail && f.at < start) continue;
      const buy=f.side==="买入", px=x(f.at/step), py=y(f.price/100);
      c.fillStyle=buy?red:green;
      c.beginPath(); c.arc(px,py,8,0,Math.PI*2); c.fill();
      text(buy?"B":"S",px,py+4,"white","center","bold 11px system-ui");
    }
    const timeAt = px => {
      const t=start+(px-left)/unit-.5;
      const seconds=detail?Math.round(t):Math.round(t*60);
      return Math.max(times[0], Math.min(detail?lastTime:54000,
        !detail && seconds>=41460 ? seconds+5340 : seconds));
    };
    canvas.onclick=data.seek ? e=>{
      if(e.offsetX>=left && e.offsetX<=right && e.offsetY>=top && e.offsetY<=bottom)
        data.seek(timeAt(e.offsetX), e.shiftKey);
    } : null;
    const barWidth=Math.max(1,unit*.82);
    for(const [m,total,b,s,u] of bars){
      let base=bottom;
      for(const [v,color] of [[b,red],[s,green],[u,gray]]){
        const size=v/maxVol*(bottom-mid-27);
        c.fillStyle=color;c.fillRect(x(m)-barWidth/2,base-size,barWidth,size);base-=size;
      }
    }
    text(detail?"每秒成交量 · 手":"分钟成交量 · 手",left,mid+18);
    const selected=bars[bars.length-1];
    if(root.cursor!=null){
      const t=timeAt(root.cursor), sx=x(t/step);
      line(sx,top,sx,bottom,gray);
      if(t>lastTime && data.seek) {
        text("点击跳转至 "+clock(t),3,36,blue);
        return;
      }
      let lo=0,hi=times.length;
      while(lo<hi){
        const mid=(lo+hi)>>1;
        if(times[mid]<=t)lo=mid+1;else hi=mid;
      }
      const i=lo-1, from=Math.floor(t/step)*step;
      let lots=0,buy=0,sell=0;
      for(let j=i;j>=0 && times[j]>=from;j--){
        lots+=volumes[j];
        if(sides[j]===0)buy+=volumes[j];
        if(sides[j]===1)sell+=volumes[j];
      }
      const sy=y(prices[i]);
      c.setLineDash([4,3]);line(left,sy,right,sy,gray);c.setLineDash([]);
      text(clock(t)+"  ¥"+prices[i].toFixed(2)+"   "+fmt(lots)+" 手   B "+fmt(buy)+"   S "+fmt(sell),3,36,blue);
      return;
    }
    const [m,v,b,s,u,idx]=selected;
    text((detail?clock(m):stamp(m))+"  末价 ¥"+prices[idx].toFixed(2)+"  "+fmt(v)+" 手   B "+fmt(b)+"   S "+fmt(s)+(u?"   未分类 "+fmt(u):""),3,36);
  }
  canvas.onpointermove=e=>{root.cursor=e.offsetX;draw()};
  canvas.onpointerleave=()=>{root.cursor=null;draw()};
  const observer=new ResizeObserver(draw);
  observer.observe(root); draw();
  return ()=>{observer.disconnect();list.onscroll=null};
}
