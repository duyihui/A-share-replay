// Run in a fresh browser context to avoid changing the user's layout and lists.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
(async () => {
  const b = await chromium.launch({
    executablePath: process.env.CHROME_PATH || "C:/Program Files/Google/Chrome/Application/chrome.exe",
  });
  try {
    const p = await b.newPage({ viewport: {width:1560, height:980} });
    p.setDefaultTimeout(18000);
    const errors = [];
    p.on("pageerror", e => errors.push(e.message));
    const click = name => p.getByRole("button", {name, exact:true}).first().click();
    const drag = async (selector, delta) => {
      const handle = p.locator(selector).first();
      await handle.scrollIntoViewIfNeeded();
      const { x,y,width,height } = await handle.boundingBox();
      await p.mouse.move(x+width/2, y+height/2);
      await p.mouse.down();
      await p.mouse.move(x+width/2+delta, y+height/2, {steps:8});
      await p.mouse.up();
    };
    const width = async selector => (await p.locator(selector).first().boundingBox()).width;
    const day = p.getByLabel("交易日期");
    const rows = p.locator(".ranks tbody tr");
    await p.goto(process.env.REPLAY_URL || "http://127.0.0.1:8510");
    await day.selectOption("2025-12-31");
    await rows.first().waitFor();
    const height = (await rows.first().boundingBox()).height;
    await click("深色模式");
    await click("布局设置");
    await p.getByLabel("紧凑模式").check();
    assert.ok((await rows.first().boundingBox()).height < height);
    const old = await width(".ranking");
    await drag(".divider",100);
    assert.ok(await width(".ranking") > old+70);
    const col = ".ranks th:nth-child(2)";
    const initial = await width(col);
    await drag(".column-grip", 50);
    assert.ok(await width(col) > initial+20);
    await p.getByLabel("成交量(手)",{exact:true}).uncheck();
    assert.equal(await p.locator(".ranks th").count(),5);
    await click("保存布局");
    await click("默认布局");
    assert.equal(await p.locator(".ranks th").count(),6);
    await click("恢复已存布局");
    await click("完成");
    await click("★ 自选 0");
    await click("新建分组");
    await p.getByLabel("分组名称").fill("测试分组");
    await click("确定");
    await p.locator("input[type=search]").fill("000001");
    await p.locator("input[type=search]").press("Enter");
    await p.getByLabel("分时价格与成交量").waitFor();
    await click("☆ 加自选");
    await p.locator(".watch-open span").waitFor();
    await day.selectOption("2024-09-24");
    await rows.first().waitFor();
    await p.locator(".watch-open span").waitFor();
    await p.reload();
    await p.locator(".watch-open span").waitFor();
    assert.match(await p.locator(".watch-open").innerText(),/000001/);
    assert.equal(await p.getByLabel("自选分组").inputValue(), "1");
    assert.equal(await p.locator("html").getAttribute("data-theme"),"dark");
    assert.equal(await p.locator(".ranks th").count(),5);
    assert.ok(await width(".ranking")>old+70);
    await click("全屏复盘");
    await p.locator(".immersive").waitFor();
    await click("退出全屏");
    await p.locator(".app-header").waitFor();
    await p.locator(".ranks .star").first().click();
    assert.equal(await p.locator(".watch-open").count(),2);
    await p.getByLabel("自选分组").selectOption("0");
    assert.equal(await p.locator(".watch-open").count(),0);
    await p.getByLabel("自选分组").selectOption("1");
    await p.locator(".watch-open").first().click();
    await p.getByLabel("分时价格与成交量").waitFor();
    for (const width of [1280, 900, 390]) {
      await p.setViewportSize({width,height:860});
      await p.waitForTimeout(150);
      const overflow = await p.evaluate(()=>document.documentElement.scrollWidth-window.innerWidth);
      assert.ok(overflow<=1, width+" overflow "+overflow);
    }
    assert.deepEqual(errors,[]);
    console.log("Layout, theme, drag, groups, cross-day quotes, fullscreen and mobile PASS");
  } finally { await b.close(); }
})();
