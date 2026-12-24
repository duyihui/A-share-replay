export default function render({parentElement, data, setTriggerValue}) {
  let box = parentElement.querySelector("input");
  if (!box) {
    const container = document.createElement("div");
    container.innerHTML = `
      <style>
        input,#matches{font:15px system-ui,sans-serif;color:var(--st-text-color,#203047);background:var(--st-background-color,white);border:1px solid #cbd5e1;border-radius:8px;box-sizing:border-box}
        input{height:40px;width:100%;padding:0 12px}
        input:focus{outline:none;border-color:#4087cf}
        #matches{margin:4px 0 0;padding:4px;max-height:275px;overflow:auto;box-shadow:0 6px 20px #172a451a}
        #matches div{padding:8px;cursor:pointer;border-radius:5px}
        #matches div:hover,#matches [aria-selected=true]{background:#eaf3ff;color:#143f75}
      </style>
      <input type="search" role="combobox" aria-label="搜索股票" aria-autocomplete="list" aria-controls="matches" aria-expanded="false" placeholder="输入股票名称或代码，如 东方、600" autocomplete="off">
      <div id="matches" hidden role="listbox"></div>`;
    parentElement.appendChild(container);
    box = container.querySelector("input");
  }
  const menu = parentElement.querySelector("#matches");
  const label = ([code,name]) => name+"　"+code;
  const current = data.stocks.find(([code])=>code===data.selected);
  const saved = current ? label(current) : "";
  function hide(){
    menu.hidden = true;
    box.setAttribute("aria-expanded","false");
    box.removeAttribute("aria-activedescendant");
  }
  if(box.stock !== data.selected){
    box.stock = data.selected;
    box.value = saved;
    hide();
  }
  function choose(code){
    const item=data.stocks.find(row=>row[0]===code);
    hide();
    box.blur();
    box.value=item?label(item):"";
    setTriggerValue("pick",code);
  }
  function filter(){
    box.lastQuery=box.value;
    const q=box.value.trim().toUpperCase();
    hide();
    if(!q) return;
    const matches=data.stocks.filter(([code,name])=>code.startsWith(q)||name.toUpperCase().startsWith(q));
    menu.replaceChildren();
    box.activeIndex=-1;
    for(const item of matches){
      const option=document.createElement("div");
      option.id="stock-"+item[0];
      option.dataset.code=item[0];
      option.setAttribute("role","option");
      option.textContent=label(item);
      menu.appendChild(option);
    }
    if(!matches.length) menu.textContent="未找到匹配的股票";
    menu.hidden = false;
    menu.scrollTop=0;
    box.setAttribute("aria-expanded","true");
  }
  box.onfocus=()=>{box.lastQuery=box.value;box.select()};
  // IMEs may commit text before or after compositionend.
  box.oninput=filter;
  box.oncompositionend=()=>requestAnimationFrame(()=>{
    if(box.matches(":focus")) filter();
  });
  box.onkeyup=e=>{
    if(box.value!==box.lastQuery && box.matches(":focus")) filter();
  };
  box.onblur=()=>{hide();box.value=saved};
  box.onsearch=()=>{if(!box.value && saved) choose("")};
  menu.onmousedown=e=>e.preventDefault();
  menu.onclick=e=>{if(e.target.dataset.code) choose(e.target.dataset.code)};
  box.onkeydown=e=>{
    if(e.isComposing || e.keyCode===229) return;
    if(e.key==="Escape"){box.blur();return}
    if(e.key==="Enter" && !box.value){e.preventDefault();choose("");return}
    if(menu.hidden || !menu.children.length) return;
    if(e.key==="Enter"){
      e.preventDefault();
      choose(menu.children[Math.max(0,box.activeIndex)].dataset.code);
    } else if(["ArrowUp","ArrowDown"].includes(e.key)){
      e.preventDefault();
      menu.children[box.activeIndex]?.setAttribute("aria-selected","false");
      box.activeIndex=Math.max(0,Math.min(menu.children.length-1,box.activeIndex+(e.key==="ArrowDown"?1:-1)));
      const active=menu.children[box.activeIndex];
      active.setAttribute("aria-selected","true");
      box.setAttribute("aria-activedescendant",active.id);
      active.scrollIntoView({block:"nearest"});
    }
  };
}
