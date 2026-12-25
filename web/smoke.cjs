// Run against the local FastAPI server with Playwright on NODE_PATH.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
(async () => {
  const browser = await chromium.launch({
    executablePath:
      process.env.CHROME_PATH ||
      "C:/Program Files/Google/Chrome/Application/chrome.exe",
  });
  const p = await browser.newPage({ viewport: { width: 1500, height: 960 } });
  p.setDefaultTimeout(12000);
  const errors = [];
  p.on("pageerror", (e) => errors.push(e.message));
  const click = (name) =>
    p.getByRole("button", { name, exact: true }).first().click();
  try {
    await p.goto(process.env.REPLAY_URL || "http://127.0.0.1:8511");
    await p.locator('select[aria-label="交易日期"]').selectOption("2026-12-23");
    await p.waitForSelector(".ranks tbody tr");
    console.log("loaded", await p.locator(".metrics").innerText());
    for (const mode of ["跌幅榜", "涨速榜", "涨幅榜"]) {
      await click(mode);
      await p.waitForTimeout(650);
      await p.waitForSelector(".ranks tbody tr");
      assert.equal(await p.locator(".ranks tbody tr").count(), 20);
    }
    const checkSort = async (table, column) => {
      const header = p.locator(table+" th").nth(column-1);
      for (const order of ["ascending","descending"]) {
        await header.locator("button").click();
        assert.equal(await header.getAttribute("aria-sort"),order);
        // Sorting now requires a fresh market snapshot from the server.
        await p.waitForFunction(({table,column,order})=>{
          const values=Array.from(document.querySelectorAll(table+" tbody td:nth-child("+column+")"),
            cell=>parseFloat(cell.textContent.replaceAll(",","")));
          return values.length>1 && values.every((v,i)=>!i ||
            (order==="ascending"?v>=values[i-1]:v<=values[i-1]));
        },{table,column,order});
      }
    };
    await checkSort(".ranks",4);
    await checkSort(".market",2);
    await click("涨速榜");
    const unit=p.getByLabel("5分钟涨速单位");
    await unit.selectOption({label:"百分比 %"});
    await p.waitForFunction(()=>document.querySelector(".ranks tbody td:nth-child(5)")?.textContent.includes("%"));
    await checkSort(".ranks",5);
    await unit.selectOption({label:"百分点"});
    await p.waitForFunction(()=>!document.querySelector(".ranks tbody td:nth-child(5)")?.textContent.includes("%"));
    console.log("ranking and speed units PASS");
    await p.locator(".ranks .link").first().click();
    await p.waitForSelector("canvas");
    const box = p.locator("input[type=search]");
    await box.fill("东方");
    assert.ok((await p.locator(".results button").count()) > 1);
    await box.fill("000001");
    await box.press("Enter");
    await p.getByText("平安银行", { exact: false }).first().waitFor();
    await p.getByText("秒级放大").click();
    await click("从开盘播放");
    await p.waitForTimeout(1700);
    await click("暂停");
    console.log(
      "paused",
      await p.locator(".clock").innerText(),
      await p.locator(".latest").innerText(),
    );
    await p.screenshot({ path: "../vue-review.png" });
    await click("逐笔交易");
    const downloaded = p.waitForEvent("download");
    await click("导出 CSV");
    console.log((await downloaded).suggestedFilename());
    await click("返回分时图");
    await p.locator(".market .link").first().click();
    await p.waitForSelector(".market tbody tr");
    console.log("members", await p.locator(".market tbody tr").count());
    await click("← 返回");
    for (const k of ["板块热度", "热力图", "拉升板块", "异动监控"]) {
      await click(k);
      await p.waitForTimeout(450);
    }
    await click("暂停监控");
    await click("数据下载");
    await click("日期范围");
    await p.locator("input[type=date]").first().fill("2026-12-15");
    console.log("preview", await p.locator(".summary").innerText());
    await click("历史复盘");
    await click("重置");
    await p.locator(".clock").filter({hasText:"09:30:00"}).waitFor();
    const seek = async (value) =>
      p.locator("input[type=range]").evaluate((slider, value) => {
        slider.value = String(value);
        slider.dispatchEvent(new Event("input", { bubbles: true }));
        slider.dispatchEvent(new Event("change", { bubbles: true }));
      }, value);
    await seek(41399);
    await click("播放");
    await p.locator(".clock").filter({hasText:/^13:/}).waitFor();
    await click("暂停");
    assert.match(await p.locator(".clock").innerText(), /^13:/);
    await seek(53999);
    await click("播放");
    await p.locator(".clock").filter({hasText:"15:00:00"}).waitFor();
    await seek(36000);
    await p.locator(".clock").filter({hasText:"10:00:00"}).waitFor();
    await p.getByText("查看全天").click();
    await p.getByText("查看全天").click();
    await p.waitForTimeout(400);
    assert.ok(
      (await p.locator(".latest").innerText()).slice(0, 8) <= "10:00:00",
    );
    await click("重置");
    await p.locator(".clock").filter({hasText:"09:30:00"}).waitFor();
    await p.getByLabel("倍速",{exact:true}).selectOption("600");
    await click("播放");
    await p.locator(".clock").filter({hasText:/^1[01]:/}).waitFor({timeout:25000});
    await p.locator(".clock").filter({hasText:/^13:/}).waitFor({timeout:30000});
    await p.locator(".clock").filter({hasText:"15:00:00"}).waitFor({timeout:35000});
    assert(await p.getByRole("button",{name:"播放",exact:true}).isVisible());
    const close=await p.locator(".metrics").innerText();
    assert.match(close,/5,439/);
    assert.match(close,/4,693/);
    await click("数据下载");
    await click("单日");
    await p.locator('input[type=date]').first().fill("2025-10-08");
    assert.match(await p.locator(".summary").innerText(),/已知休市日\s*1\s*天/);
    assert.deepEqual(errors, []);
    console.log("PASS");
  } catch (e) {
    console.log(
      errors.slice(0, 3),
      String(e).slice(0, 400),
      (await p.locator("body").innerText()).slice(0, 360),
    );
    process.exitCode = 1;
  } finally {
    await browser.close();
  }
})();
