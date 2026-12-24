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
    await choose("2025-12-31");
    const search = p.locator("input[type=search]");
    await search.fill("002058");
    await search.press("Enter");
    const chart = p.getByLabel("分时价格与成交量");
    await chart.waitFor();
    const marks = p.locator(".board-strip button");
    assert.equal(await marks.count(), 0);
    await p.getByLabel("查看全天").check();
    await marks.nth(5).waitFor();
    await button("回封 14:17:40").click();
    await waitAt("14:17:40");
    assert.equal(await marks.count(), 3);
    await chart.click({ position: { x: 90, y: 100 } });
    await marks.first().waitFor({ state: "hidden" });
    const { width } = await chart.boundingBox();
    await chart.click({ position: { x: width - 65, y: 100 } });
    await marks.nth(5).waitFor();
    await slider.fill("36000");
    await waitAt("10:00:00");
    await choose("2024-09-24");
    await slider.fill("37800");
    await waitAt("10:30:00");
    await choose("2025-12-31");
    await waitAt("10:00:00");
    await p.reload();
    await waitRows();
    await waitAt("10:00:00");
    assert.equal(await day.inputValue(), "2025-12-31");
    console.log("Board markers, rewind and daily resume PASS");
    await p.getByLabel("倍速", { exact: true }).selectOption("600");
    await button("播放").click();
    const ranks = p.locator(".ranks tbody");
    await ranks.locator("tr").first().hover();
    await p.locator(".ranking .held-label").waitFor();
    const held = await ranks.innerText();
    const time = await p.locator(".clock").innerText();
    await p.waitForTimeout(650);
    assert.equal(await ranks.innerText(), held);
    assert.notEqual(await p.locator(".clock").innerText(), time);
    await button("暂停").click();
    await p.locator(".ranking .held-label").waitFor({ state: "hidden" });
    await p.locator(".market tbody .link").first().click();
    await chart.waitFor();
    await p.locator(".market tbody tr.selected").first().waitFor();
    await button("同屏看板块").click();
    const grid = p.locator(".comparison canvas");
    await grid.waitFor();
    await p.waitForFunction(() => document.querySelectorAll(".comparison tbody td").length >= 12);
    await grid.hover({ position: { x: 83, y: 82 } });
    const cursor = await p.locator(".comparison strong").innerText();
    await grid.click({ modifiers: ["Shift"], position: { x: 83, y: 82 } });
    await waitAt(cursor);
    assert.deepEqual(errors, []);
    console.log("Hover hold, sector selection, grid and cursor seek PASS");
  } finally {
    await browser.close();
  }
})();
