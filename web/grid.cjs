const { chromium } = require("playwright"),
  assert = require("node:assert/strict");
(async () => {
  const b = await chromium.launch({
    executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe",
  });
  try {
    const p = await b.newPage({ viewport: { width: 1440, height: 960 } }),
      errors = [];
    p.setDefaultTimeout(8000);
    p.on("pageerror", (e) => errors.push(e.message));
    const click = (name) =>
      p.getByRole("button", { name, exact: true }).first().click();
    await p.goto(process.env.REPLAY_URL || "http://127.0.0.1:8510");
    await p.waitForSelector(".ranks tbody tr");
    await click("多股同屏");
    const chart = p.locator(".comparison canvas");
    for (const n of [2, 4, 6, 9]) {
      await click(n + " 股");
      await click("载入当前榜单前 " + n);
      await p.waitForFunction(
        (n) =>
          document.querySelectorAll(".comparison tbody td").length === 6 * n,
        n,
      );
      console.log(n, await chart.boundingBox());
    }
    await click("展开同屏");
    const first = p.locator(".stock [aria-label^=固定]").first();
    const name = await first.getAttribute("aria-label");
    await first.click();
    await p.getByText("跟随排名", { exact: true }).click();
    await click("显示榜单");
    await click("跌幅榜");
    await click("展开同屏");
    await p.waitForTimeout(900);
    assert.equal(await first.getAttribute("aria-label"), name);
    await p.getByText("查看全天", { exact: true }).click();
    await chart.hover({ position: { x: 632, y: 82 } });
    console.log(await p.locator(".comparison strong").innerText());
    await chart.dblclick({ position: { x: 632, y: 82 } });
    assert.equal((await chart.boundingBox()).height, 435);
    await chart.dblclick({ position: { x: 632, y: 82 } });
    await p.getByLabel("同屏坐标").selectOption("shared");
    await p.getByLabel("同屏坐标").selectOption("auto");
    if (process.env.GRID_PREVIEW) await chart.screenshot({ path: process.env.GRID_PREVIEW });
    await chart.click({ position: { x: 632, y: 82 } });
    await click("逐笔交易");
    await click("返回对比");
    await p.getByText("查看全天", { exact: true }).click();
    await p.locator('[aria-label="复盘时间轴"]').press("ArrowLeft");
    await click("返回对比布局");
    await click("退出对比");
    await p.getByLabel("分时价格与成交量").first().click({modifiers:["Shift"],position:{x:160,y:90}});
    await p.locator('[title="回到该秒分时"]').first().click();
    await p.getByLabel("分时价格与成交量").first().waitFor();
    assert.deepEqual(errors, []);
    console.log("PASS");
  } finally {
    await b.close();
  }
})();
