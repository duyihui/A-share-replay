const { chromium } = require("playwright");
const assert = require("node:assert/strict");
(async () => {
  const b = await chromium.launch({
    executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe",
  });
  try {
    const p = await b.newPage({ viewport: { width: 1440, height: 940 } });
    const errors = [];
    p.on("pageerror", (e) => errors.push(e.message));
    const click = (name) =>
      p.getByRole("button", { name, exact: true }).first().click();
    await p.goto(process.env.REPLAY_URL || "http://127.0.0.1:8510");
    await p.locator('[aria-label="交易日期"]').selectOption("2026-12-23");
    await p.waitForSelector(".ranks tbody tr");
    await click("短线情绪");
    await p.getByText("连板天梯").waitFor();
    await click("板块涨速");
    await p.waitForSelector(".market tbody tr");
    await p
      .locator("select")
      .filter({ has: p.locator('option[value=""]', { hasText: "不自动暂停" }) })
      .selectOption({ label: "封涨停" });
    await p.locator('[aria-label="倍速"]').selectOption("600");
    await click("播放");
    await p.getByText(/已暂停 ·/).waitFor();
    console.log(await p.getByText(/已暂停 ·/).innerText());
    await click("异动监控");
    await p.locator(".market tbody button").first().click();
    const seek = async (t) => {
      await p.getByLabel("复盘时间轴").evaluate((el, sec) => {
        el.value = String(sec);
        el.dispatchEvent(new Event("input", { bubbles: true }));
      }, t);
      await p.waitForFunction(
        (sec) =>
          document.querySelector(".clock").textContent ===
          new Date(sec * 1000).toISOString().slice(11, 19),
        t,
      );
    };
    await seek(36600);
    await seek(35100);
    const log = await p
      .locator(".market tbody tr td:first-child")
      .allTextContents();
    assert.ok(log.length && log.every((t) => t.trim() <= "09:45:00"));
    await p.reload();
    await p.getByRole("button", { name: /恢复 2026-12-23 09:45:00/ }).click();
    await p.getByText("09:45:00", { exact: true }).first().waitFor();
    console.log("Rewind & resume PASS");
    await click("数据下载");
    await p.locator("input[type=date]").first().fill("2026-12-23");
    await click("校验股票代码");
    await p.getByText(/覆盖 \d+ \/ \d+/).waitFor();
    console.log(await p.getByText(/覆盖 \d+ \/ \d+/).innerText());
    assert.deepEqual(errors, []);
  } finally {
    await b.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
