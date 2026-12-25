const { chromium } = require("playwright");
const assert = require("node:assert/strict");
(async () => {
  const browser = await chromium.launch({
    executablePath:
      process.env.CHROME_PATH ||
      "C:/Program Files/Google/Chrome/Application/chrome.exe",
  });
  const p = await browser.newPage({ viewport: { width: 1500, height: 960 } });
  p.setDefaultTimeout(8000);
  const errors = [];
  p.on("pageerror", (e) => errors.push(e.message));
  const click = (name) =>
    p.getByRole("button", { name, exact: true }).first().click();
  const seek = async (value) =>
    p.locator("input[type=range]").evaluate((el, v) => {
      el.value = v;
      el.dispatchEvent(new Event("input", { bubbles: true }));
      el.dispatchEvent(new Event("change", { bubbles: true }));
    }, value);
  const choose = async (code) => {
    const input = p.locator("input[type=search]");
    await input.fill(code);
    await input.press("Enter");
  };
  const chips = p.locator(".chip");
  const rows = p.locator(".comparison tbody tr");
  const chart = p.locator(".comparison canvas");
  const comparisonTime = () => p.locator(".comparison strong").innerText();
  const data = {};
  async function verify(detail = false) {
    const ref = (await comparisonTime())
      .split(":")
      .reduce((v, n) => 60 * v + Number(n), 0);
    for (const row of await rows.all()) {
      const code = await row.getAttribute("data-code");
      if (!data[code])
        data[code] = await (
          await p.request.get(
            (process.env.REPLAY_URL || "http://127.0.0.1:8511")+"/api/day/2026-12-23/" + code,
          )
        ).json();
      const t = data[code];
      let last = t.times.findLastIndex((x) => x <= ref);
      const cells = await row.locator("td").allTextContents();
      assert.equal(cells[1], t.prices[last].toFixed(2));
      const volumes = [0, 0, 0];
      for (
        let i = last;
        i >= 0 && t.times[i] >= (detail ? ref : Math.floor(ref / 60) * 60);
        i--
      ) {
        volumes[0] += t.volumes[i];
        if (t.sides[i] >= 0) volumes[t.sides[i] + 1] += t.volumes[i];
      }
      assert.deepEqual(
        cells.slice(3).map((v) => Number(v.replaceAll(",", ""))),
        volumes,
      );
    }
    console.log("matched", ref, await rows.count());
  }
  try {
    await p.goto(process.env.REPLAY_URL || "http://127.0.0.1:8511");
    await p.locator('select[aria-label="交易日期"]').selectOption("2026-12-23");
    await p.waitForSelector(".ranks tbody tr");
    await seek(37800);
    await choose("000001");
    await p.waitForSelector("canvas");
    await click("＋ 添加对比");
    await choose("600519");
    const layout=p.getByLabel("对比布局");
    const height=()=>chart.evaluate(el=>el.clientHeight);
    const overlayHeight=await height();
    await choose("300750");
    await choose("600519");
    await p.waitForFunction(
      () => document.querySelectorAll(".comparison tbody td").length === 18,
    );
    assert.equal(await chips.count(), 3);
    const splitHeight=await height();
    assert.ok(splitHeight>overlayHeight);
    // Locate each curve's color in the plot, excluding the colored headings.
    const spans=await chart.evaluate(el=>{
      const ctx=el.getContext("2d"),w=el.width,h=el.height;
      const pixels=ctx.getImageData(0,0,w,h).data;
      return [[35,106,207],[214,106,8],[0,133,120]].map(([r,g,b])=>{
        let first=h,last=-1;
        for(let i=0;i<pixels.length;i+=4){
          if(pixels[i+3]<200||pixels[i]!==r||pixels[i+1]!==g||pixels[i+2]!==b)continue;
          const y=Math.floor(i/4/w);
          if(y%144<28)continue;
          first=Math.min(first,y);last=Math.max(last,y);
        }
        return [first,last]
      })
    });
    console.log("Curve bounds",spans);
    spans.forEach(([first,last],i)=>assert.ok(first<=last && first>=i*144 && last<(i+1)*144));
    await layout.selectOption("overlay");
    assert.equal(await height(),overlayHeight);
    await layout.selectOption("auto");
    assert.equal(await height(),splitHeight);
    await verify();
    await click("播放");
    await p.waitForTimeout(900);
    await click("暂停");
    assert.ok((await comparisonTime()) > "10:30:00");
    await verify();
    await chart.hover({ position: { x: 170, y: 100 } });
    await verify();
    await p.locator(".comparison").screenshot({ path: "../comparison-split.png" });
    await p.mouse.move(1, 1);
    await seek(35200);
    await verify();
    await p.getByText("秒级放大").click();
    await verify(true);
    await chart.hover({ position: { x: 300, y: 100 } });
    await verify(true);
    await click("逐笔交易");
    await click("返回对比");
    await click("移除贵州茅台");
    assert.equal(await chips.count(), 2);
    assert.equal(await height(),overlayHeight);
    await layout.selectOption("split");
    assert.equal(await height(),splitHeight-144);
    await layout.selectOption("auto");
    await p.locator(".ranks .link").first().click();
    await p.waitForFunction(
      () => document.querySelectorAll(".comparison tbody td").length === 18,
    );
    await click("退出对比");
    await p.waitForSelector(".intraday canvas");
    assert.equal(await chips.count(), 0);
    assert.deepEqual(errors, []);
    console.log("PASS");
  } catch (e) {
    console.log(errors.slice(0, 3), String(e).slice(0, 600));
    process.exitCode = 1;
  } finally {
    await browser.close();
  }
})();
