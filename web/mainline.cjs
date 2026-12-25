const { chromium } = require("playwright");
const assert = require("node:assert/strict");
(async () => {
  const browser = await chromium.launch({
    executablePath:
      process.env.CHROME_PATH ||
      "C:/Program Files/Google/Chrome/Application/chrome.exe",
  });
  const p = await browser.newPage({ viewport: { width: 1500, height: 960 } });
  const errors = [];
  p.on("pageerror", (err) => errors.push(err.message));
  p.setDefaultTimeout(20000);
  const market = p.locator(".market");
  try {
    await p.goto(process.env.REPLAY_URL || "http://127.0.0.1:8511");
    await p.getByLabel("交易日期", { exact: true }).selectOption("2026-12-23");
    await p.waitForSelector(".ranks tbody tr");
    await market.getByText("情绪周期",{exact:true}).click();
    await p.getByLabel("复盘时间轴").press("End");
    await market.getByText("匹配历史行情",{exact:true}).click();
    await market.getByText("重新匹配",{exact:true}).waitFor();
    const comparison=market.getByLabel("历史同刻对比");
    await comparison.waitFor();
    console.log("comparison",await comparison.innerText());
    assert.ok(await comparison.locator("tbody tr").count()>0);
    await p.getByLabel("复盘时间轴").fill("36000");
    await market.locator(".pulse").getByText(/10:00:00/).waitFor();
    const selected=await comparison.locator("tbody tr td").first().innerText();
    assert.ok(selected<"2026-12-23");
    await comparison.getByText("同刻回看").first().click();
    await comparison.waitFor({state:"hidden"});
    await market.locator(".pulse").getByText(/10:00:00/).waitFor();
    assert.equal(await p.getByLabel("交易日期",{exact:true}).inputValue(),selected);
    await p.getByLabel("交易日期",{exact:true}).selectOption("2026-12-23");
    await p.waitForSelector(".ranks tbody tr");
    await market.getByText("主线追踪", { exact: true }).click();
    await p.getByLabel("复盘时间轴").press("End");
    await market.getByText(/15:00:00 · 市场上涨/).waitFor();
    await market.locator("tbody button[aria-expanded]").first().click();
    await market.locator(".windows").waitFor();
    console.log(await market.locator(".windows").innerText());
    assert.equal(await market.locator("article").count(), 3);
    await market.getByText(/个股角色/).waitFor();
    const linked = market.locator(".linked");
    await linked.locator(".event").first().waitFor();
    await linked.getByRole("button", { name: /^情绪 / }).click();
    await linked.locator(".event").first().waitFor();
    console.log("mood", await linked.locator(".event").first().innerText());
    await linked.getByRole("button", { name: /^领封 / }).click();
    await linked.locator(".event .link").last().click();
    await market
      .getByText(/观察中/)
      .first()
      .waitFor();
    await linked.getByText("取消跟踪").click();
    await linked.waitFor({ state: "hidden" });
    await market.getByText("赚钱效应", { exact: true }).click();
    await market
      .getByRole("button", { name: /昨日涨停/ })
      .first()
      .click();
    await market.locator("td[colspan='6'] button").first().waitFor();
    console.log((await market.locator("table").innerText()).slice(0, 90));
    await market.getByText("20日", { exact: true }).click();
    assert.equal(await market.locator(".plot").count(), 20);
    await market.getByLabel("历史分组").selectOption("首板");
    await market.getByText("跨日主线", { exact: true }).click();
    await market.locator("tbody .link").first().waitFor();
    await market.getByText("10日", { exact: true }).click();
    assert.equal(await market.locator("thead th").count(), 14);
    await market.getByLabel("跨日排序").selectOption("今日封板");
    const first = market.locator("tbody .link").first();
    const title = (await first.innerText()).trim();
    await market.getByLabel("查找跨日板块").fill(title);
    await first.click();
    await market.getByText("← 返回", { exact: true }).click();
    await market.getByLabel("跨日阶段").waitFor();
    console.log("cross-day controls OK", title);
    await p.getByRole("button", { name: "独立日线", exact: true }).click();
    await p.getByRole("button", { name: "检查日线覆盖" }).click();
    await p.getByText(/覆盖检查 ·/).waitFor();
    await p.getByLabel("日线来源").selectOption("local_gaps");
    await p.getByRole("button", { name: "本地补缺", exact: true }).waitFor();
    await p.getByLabel("日线来源").selectOption("gaps");
    console.log(await p.getByText(/覆盖检查 ·/).innerText());
    assert.deepEqual(errors, []);
  } catch (err) {
    console.error((await market.innerText()).slice(0, 400), errors);
    throw err;
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
