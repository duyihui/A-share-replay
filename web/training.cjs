// Run with Playwright on NODE_PATH and the two sample trading days installed.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
(async () => {
  const browser = await chromium.launch({
    executablePath: process.env.CHROME_PATH || "C:/Program Files/Google/Chrome/Application/chrome.exe",
  });
  try {
    const p = await browser.newPage({ viewport: { width: 1640, height: 1000 } });
    p.setDefaultTimeout(25000);
    const errors = [];
    p.on("pageerror", e => errors.push(e.message));
    const button = name => p.getByRole("button", { name, exact: true }).first();
    const day = p.getByLabel("交易日期");
    const slider = p.getByLabel("复盘时间轴");
    const waitAt = time => p.locator(".clock").filter({ hasText: time }).waitFor();
    const waitRows = () => p.locator(".ranks tbody tr").first().waitFor();
    const choose = async d => {
      await day.selectOption(d);
      await waitRows();
    };
    await p.goto(process.env.REPLAY_URL || "http://127.0.0.1:8510");
    await choose("2024-09-24");
    const panel=p.locator(".training");
    const click=name=>button(name).click();
    const go=async(n,time)=>{ await slider.fill(String(n)); await waitAt(time); };
    await click("模拟训练");
    const search=p.locator("input[type=search]");
    await search.fill("000001");
    await search.press("Enter");
    await p.getByLabel("分时价格与成交量").waitFor();
    await p.getByLabel("盲盘训练").check();
    assert(await p.getByLabel("查看全天").isDisabled());
    await p.evaluate(()=>{
      window.marksSeen=[];
      const draw=CanvasRenderingContext2D.prototype.fillText;
      CanvasRenderingContext2D.prototype.fillText=function(label,...args){
        if(label==="B"||label==="S") window.marksSeen.push(label);
        return draw.call(this,label,...args);
      };
    });
    await go(36000,"10:00:00");
    const qty=p.getByLabel("模拟股数");
    for(const n of ["55","10000000"]){
      await qty.fill(n);
      assert(await button("模拟买入").isDisabled());
    }
    await qty.fill("100");
    await click("模拟买入");
    await p.waitForFunction(()=>window.marksSeen.includes("B"));
    assert(await button("模拟卖出").isDisabled());
    await click("笔记与书签");
    await click("添加书签");
    await panel.locator("form input").fill("观察开盘");
    await click("保存笔记");
    await go(35000,"09:43:20");
    assert(!(await panel.innerText()).includes("观察开盘"));
    assert(await button("模拟买入").isDisabled());
    await go(53999,"14:59:59");
    await p.getByLabel("收盘连续播放").check();
    await click("播放");
    await p.waitForFunction(()=>document.querySelector('[aria-label="交易日期"]').value==="2025-12-31");
    await click("暂停");
    await go(36000,"10:00:00");
    await click("模拟卖出");
    await p.waitForFunction(()=>window.marksSeen.includes("S"));
    assert(await button("模拟卖出").isDisabled());
    await go(54000,"15:00:00");
    await click("每日成绩");
    await panel.getByText("2025-12-31",{exact:true}).waitFor();
    const {fills,notes,scores}=await p.evaluate(()=>JSON.parse(localStorage.getItem("replay.training.v1")));
    assert.equal(fills.length,2);
    assert.equal(notes.length,2);
    assert.equal(scores["2024-09-24"].count,1);
    assert.equal(scores["2025-12-31"].equity,10000000+100*(fills[1].price-fills[0].price));
    await p.reload();
    await panel.waitFor();
    await click("笔记与书签");
    await panel.getByText("观察开盘",{exact:false}).first().waitFor();
    assert.deepEqual(errors,[]);
    console.log("Training OK",scores);
  } finally { await browser.close(); }
})();
