const { chromium } = require("playwright"),
  assert = require("node:assert/strict");
(async () => {
  const b = await chromium.launch({
    executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe",
  });
  try {
    const p = await b.newPage({ viewport: { width: 1560, height: 1000 } }),
      errors = [];
    p.setDefaultTimeout(12000);
    p.on("pageerror", (e) => errors.push(e.message));
    const click = (name) =>
      p.getByRole("button", { name, exact: true }).first().click();
    await p.goto(process.env.REPLAY_URL || "http://127.0.0.1:8510");
    await click("独立日线");
    await p.locator(".daily svg").waitFor();
    await p.getByPlaceholder("查找库内股票").fill("000158");
    await p.locator(".ticker").first().click();
    await p.locator(".daily svg").waitFor();
    const candle = p.locator(".daily svg rect").last();
    await candle.hover();
    const tip = p.getByRole("tooltip");
    await tip.waitFor();
    const details = await tip.innerText();
    for (const item of [
      "时间",
      "开盘",
      "收盘",
      "最高",
      "最低",
      "涨跌额",
      "涨跌幅",
      "成交量",
      "成交额",
      "换手率",
    ])
      assert.ok(details.includes(item));
    console.log(details);
    await p.screenshot({ path: "../daily-tip.png" });
    await p.mouse.move(1, 1);
    await tip.waitFor({ state: "hidden" });
    await p.getByPlaceholder("查找库内股票").fill("600519");
    await p.locator(".ticker").first().click();
    await p.locator(".daily svg").waitFor();
    await p
      .locator(".library .panel")
      .last()
      .screenshot({ path: "../daily-preview.png" });
    await click("历史复盘");
    await p.locator("[aria-label=交易日期]").selectOption("2026-12-23");
    await p.waitForSelector(".ranks tbody tr");
    async function pick(c) {
      const input = p.locator(".stock input[type=search]");
      await input.fill(c);
      await input.press("Enter");
    }
    await pick("600519");
    await click("日K");
    const tape = await (
      await p.request.get(
        (process.env.REPLAY_URL || "http://127.0.0.1:8510") +
          "/api/day/2026-12-23/600519",
      )
    ).json();
    for (const time of [37800, 51000, 35100]) {
      await p.getByLabel("复盘时间轴").evaluate((el, t) => {
        el.value = t;
        el.dispatchEvent(new Event("input", { bubbles: true }));
        el.dispatchEvent(new Event("change", { bubbles: true }));
      }, time);
      await p.waitForFunction(
        (t) =>
          document.querySelector(".clock").innerText ===
          new Date(t * 1000).toISOString().slice(11, 19),
        time,
      );
      await p.locator(".daily svg").waitFor();
      const n = tape.times.filter((t) => t <= time).length,
        prices = tape.prices.slice(0, n);
      const line = await p.locator(".daily .tile .row").innerText();
      for (const [label, val] of [
        ["开", prices[0]],
        ["高", Math.max(...prices)],
        ["低", Math.min(...prices)],
        ["收", prices.at(-1)],
      ])
        assert.ok(line.includes(label + " " + val.toFixed(2)), line);
      assert.ok(
        line.includes(
          tape.volumes
            .slice(0, n)
            .reduce((a, b) => a + b, 0)
            .toLocaleString("zh-CN") + " 手",
        ),
        line,
      );
      console.log(line);
    }
    await click("上下联动");
    await p.waitForSelector(".intraday canvas");
    await click("左右联动");
    await p.waitForSelector(".paired .daily svg");
    await click("多股同屏");
    await pick("000001");
    await click("日K");
    await p.waitForFunction(
      () => document.querySelectorAll(".daily svg").length === 2,
    );
    await click("短线情绪");
    await p.getByText("连板天梯").waitFor();
    assert.deepEqual(errors, []);
    console.log("DAILY PASS");
  } finally {
    await b.close();
  }
})();
