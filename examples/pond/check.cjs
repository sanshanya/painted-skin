// From the project root: node examples/pond/check.cjs work/pond-run [http://127.0.0.1:port] [--clip]
const { chromium } = require("playwright")
const assert = require("node:assert/strict")
const { pathToFileURL } = require("node:url")
const { resolve } = require("node:path")

async function check() {
  const [folder, studio, clip] = process.argv.slice(2)
  if (!folder || (studio && !/^http:\/\/127\.0\.0\.1:\d+\/?$/.test(studio))) {
    throw new Error("Expected movie folder and optional loopback studio URL")
  }
  const browser = await chromium.launch({ channel: "chromium", headless: true })
  try {
    const page = await browser.newPage({ viewport: { width: 1366, height: 830 }, reducedMotion: "reduce" })
    const errors = []
    page.on("pageerror", (e) => errors.push(e.message))
    page.on("console", (m) => {
      if (m.type() === "error") errors.push(m.text())
    })
    const by = (id) => page.locator("#" + id)
    const click = (attr, value) => page.locator("[" + attr + "='" + value + "']").click()
    const at = (i) =>
      page.waitForFunction((i) => Number(document.querySelector("#frame").textContent) === i, i)
    const readyVideo = (id) =>
      page.waitForFunction((id) => {
        const video = document.getElementById(id)
        return video.readyState >= 2 && !video.seeking
      }, id)
    const file = (name) => pathToFileURL(resolve(folder, name)).href
    await page.goto(file("index.html"))
    await readyVideo("movie")
    await by("play").click()
    await page.waitForFunction(() => document.querySelector("#movie").currentTime > 0.25)
    await by("play").click()
    await click("data-tab", "rig")
    await click("data-fish", "pearl")
    await click("data-tab", "water")
    await by("spatial").click()
    await click("data-limit", "turn")
    await click("data-id", "close")
    await at(281)
    await click("data-tab", "edit")
    await readyVideo("pair")
    await at(260)
    assert.match(await by("editCount").innerText(), /256 笔/)
    const sum = async (v) => {
      await by("split").fill(String(v))
      return page.evaluate(() => {
        const a = document.getElementById("compare").getContext("2d").getImageData(0, 0, 1280, 720).data
        let s = 0
        for (let i = 0; i < a.length; i += 4) s += a[i]
        return s
      })
    }
    const a = await sum(0),
      b = await sum(100)
    assert.ok(a !== b && Math.min(a, b) > 1e6)
    for (const [i, count] of [
      [350, 242],
      [470, 87],
      [595, 0],
    ]) {
      await click("data-jump", i)
      await readyVideo("pair")
      await at(i)
      assert.ok((await by("editCount").innerText()).includes("　" + count + " 笔变化"))
    }
    await click("data-tab", "tests")
    for (const id of ["tail", "light", "wake", "bend"]) {
      await click("data-test", id)
      await by("loading").waitFor({ state: "hidden" })
    }
    await page.setViewportSize({ width: 390, height: 812 })
    for (const tab of ["art", "rig", "water", "edit", "tests"]) {
      await click("data-tab", tab)
      assert.equal(await page.evaluate(() => document.body.scrollWidth), 390)
    }
    await page.goto(file("volume.html"))
    await click("data-limit", "turn")
    await page.waitForFunction(() => document.querySelector("output").textContent === "0281")
    console.log("Offline playback, 3D navigation, split screen and mobile layout OK")
    if (studio) {
      await page.setViewportSize({ width: 1400, height: 900 })
      await page.goto(studio)
      const painted = (i) => page.waitForFunction((i) => ready && active.frame === i, i)
      await painted(260)
      const pin = await page.evaluate(() => active.rig.gold.pin)
      const box = await by("handles").boundingBox()
      const x = (v) => box.x + (v * box.width) / 1280
      const y = (v) => box.y + (v * box.height) / 720
      await page.mouse.move(x(pin[0]), y(pin[1]))
      await page.mouse.down()
      await page.mouse.move(x(pin[0] - 32), y(pin[1] + 20), { steps: 8 })
      await page.mouse.up()
      await painted(260)
      assert.equal(await page.evaluate(() => active.delta.changed), 256)
      const pending = page.waitForEvent("download")
      await by("export").click()
      const download = await pending
      assert.equal(await download.failure(), null)
      await download.delete()
      await by("rehearse").click()
      await page.locator("#model[open]").waitFor()
      await page.locator('[data-id="time"]').fill("350")
      await page.locator('[data-id="light"]').fill("41")
      await click("data-id", "apply")
      await painted(350)
      assert.equal(await page.evaluate(() => options.light.azimuth), 41)
      await by("undo").click()
      await painted(350)
      assert.equal(await page.evaluate(() => active.delta.changed), 242)
      console.log("Brush drag, export, model-to-brush lighting and undo OK")
      if (clip === "--clip") {
        await by("next").click()
        await painted(351)
        await by("tryClip").click()
        await page.waitForFunction(() => document.getElementById("takeVideo").readyState >= 2, null, {
          timeout: 240000,
        })
        await by("takeVideo").evaluate((video) => {
          video.pause()
          video.currentTime = 1.5
        })
        await page.waitForFunction(() => document.getElementById("backToPaint").textContent.includes("351"))
        assert.equal(await by("takeVideo").evaluate((v) => v.duration), 6)
        await by("backToPaint").click()
        await painted(351)
        assert.equal(await page.evaluate(() => options.cues[0].frame), 260)
        console.log("Clip-to-source timing OK")
      }
    }
    assert.deepEqual(errors, [])
  } finally {
    await browser.close()
  }
}
check().catch((e) => {
  console.error(e)
  process.exitCode = 1
})
