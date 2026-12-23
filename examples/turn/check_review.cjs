// Test the published files over file://. No HTTP server or remote fonts.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { fileURLToPath, pathToFileURL } = require('node:url');
const { chromium } = require('playwright');
const root = path.resolve(process.argv[2] || 'work/turn');
const link = s => pathToFileURL(path.join(root, s)).href;

async function dimensions(page, css, expected) {
  const sizes = await page.locator(css).evaluateAll(async images => {
    await Promise.all(images.map(im => im.decode()));
    return images.map(im => [im.naturalWidth, im.naturalHeight]);
  });
  assert.deepEqual(sizes, expected);
}
async function selectTab(page, name) {
  await page.click('[data-page="' + name + '"]');
  await page.locator('#' + name).waitFor({ state: 'visible' });
  const delta = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  assert.ok(delta <= 1, name + ' horizontal overflow ' + delta);
}
async function seek(page, f) {
  await page.locator('#progress').evaluate(
    (e, f) =>
      new Promise(resolve => {
        const film = document.getElementById('film');
        film.addEventListener('seeked', () => resolve(true), { once: true });
        e.value = f;
        e.dispatchEvent(new Event('input'));
      }),
    f
  );
  assert.equal(+(await page.inputValue('#progress')), f);
}
async function movies(page) {
  const eyeCrops = () =>
    page.locator('#lens canvas:visible').evaluateAll(canvases => canvases.map(c => c.lastDraw?.slice(0, 4)));
  const rate = await page.evaluate(() => JSON.parse(document.getElementById('data').textContent).fps);
  const test = async (mode, width, height, seconds, t) => {
    await page.click('[data-movie="' + mode + '"]');
    await page.waitForFunction(
      ([w, h, d, t]) => {
        const film = document.querySelector('video');
        return (
          !film.seeking &&
          film.readyState >= 2 &&
          film.videoWidth === w &&
          film.videoHeight === h &&
          Math.abs(film.duration - d) < 0.02 &&
          Math.abs(film.currentTime - t) < 0.015
        );
      },
      [width, height, seconds, t]
    );
    assert.equal(await page.locator('video').evaluate(v => v.error?.message || ''), '');
  };
  await test('pair', 1920, 1080, 8, 0);
  await page.click('#scope');
  assert.deepEqual(await eyeCrops(), [
    [184, 454, 276, 191],
    [1146, 454, 276, 191],
  ]);
  await page.selectOption('#speed', '.5');
  await page.click('#pause');
  await page.waitForFunction(() => document.querySelector('video').currentTime > 0.12);
  await page.click('#pause');
  await seek(page, 2 * rate);
  const sampled = await page.locator('#lens canvas').evaluateAll(cs => cs.map(c => c.sampleTime));
  assert.equal(sampled[0], sampled[1]);
  assert.ok(Math.abs(sampled[0] - 2) < 0.016);
  assert.equal(await page.textContent('#where'), '右 12.0°');
  await page.click('[data-movie="blind"]');
  await page.locator('#viewer.mask:not(.waiting)').waitFor();
  const checkCrop = () =>
    page.evaluate(() => {
      const frame = document.querySelector('#viewer').getBoundingClientRect();
      const movie = document.querySelector('#film').getBoundingClientRect();
      const scale = 1920 / movie.width;
      return [frame.width, frame.height, frame.left - movie.left, frame.top - movie.top].map(v =>
        Math.round(v * scale)
      );
    });
  const left = await checkCrop();
  assert.deepEqual(await eyeCrops(), [[184 + left[2], 454, 276, 191]]);
  await page.keyboard.press('2');
  const right = await checkCrop();
  assert.deepEqual(await eyeCrops(), [[184 + right[2], 454, 276, 191]]);
  assert.ok(await page.isHidden('#lens figcaption.a'));
  assert.deepEqual(
    [left, right].sort((a, b) => a[2] - b[2]),
    [
      [958, 960, 0, 72],
      [958, 960, 962, 72],
    ]
  );
  await page.click('#reveal');
  assert.equal(await page.textContent('[data-choice="1"]'), right[2] === 0 ? '纯二维' : '局部白模');
  assert.deepEqual(await checkCrop(), right);
  assert.equal(+(await page.inputValue('#progress')), 2 * rate);
  await page.click('#reveal');
  assert.equal(await page.textContent('[data-choice="0"]'), '第一版');
  for (let a = -12; a <= 12; a += 3) {
    await page.selectOption('#trialAngle', String(a));
    assert.ok(await page.isHidden('#lens'));
    await dimensions(page, '#viewer img', [
      [1727, 2428],
      [1727, 2428],
    ]);
    assert.ok(await page.isHidden('#film'));
    const first = await page.isVisible('#stillA');
    await page.click('[data-choice="1"]');
    assert.equal(await page.isVisible('#stillB'), first);
    if (!a)
      assert.equal(
        await page.getAttribute('#stillA img', 'src'),
        await page.getAttribute('#stillB img', 'src')
      );
    await page.click('[data-choice="0"]');
  }
  await page.selectOption('#trialAngle', 'live');
  assert.ok(await page.isVisible('#film'));
  await page.click('[data-movie="pair"]');
  console.log('Blind view switches exactly 958 × 960 regions without seeking');
  await page.locator('#pause').focus();
  await page.keyboard.press('ArrowLeft');
  await page.waitForFunction(f => +document.querySelector('#progress').value === f, 2 * rate - 1);
  await seek(page, 6 * rate);
  assert.equal(await page.textContent('#where'), '左 12.0°');
  await test('solo', 1728, 2428, 8, 6);
  await page.click('#scope');
  assert.deepEqual(await eyeCrops(), [[424, 510, 276, 191]]);
  if (await page.isVisible('#swing')) {
    await test('swing', 1080, 1080, 4, 3);
    assert.deepEqual(await eyeCrops(), [[246, 454, 276, 191]]);
    await dimensions(page, '#crossings img', Array(3).fill([276, 191]));
    await page.click('[data-frame="120"]');
    await page.waitForFunction(() => document.querySelector('#progress').value === '120');
    await seek(page, 180);
  }
  await test('pair', 1920, 1080, 8, 6);
  await page.click('#jump');
  await page.locator('#wipe').waitFor({ state: 'visible' });
  assert.equal(await page.getAttribute('[data-crop="glint"]', 'aria-pressed'), 'true');
  console.log('Same-frame eye detail in pair, blind, full and swing with matching lossless jump');
  assert.equal(await page.getAttribute('[data-pose="-12"]', 'aria-pressed'), 'true');
  console.log('Movies, seeking, phase and left turn linked to the matching painting', rate);
}
async function mat(page) {
  const full = [1727, 2428];
  for (let a = -12; a <= 12; a += 3) {
    await page.click('[data-pose="' + a + '"]');
    await dimensions(page, '#compare img', [full, full]);
  }
  for (const id of ['full', 'shadow', 'head', 'glint']) {
    await page.click('[data-crop="' + id + '"]');
    assert.equal(await page.getAttribute('[data-crop="' + id + '"]', 'aria-pressed'), 'true');
  }
  const area = await page.locator('#compare').boundingBox();
  const point = f => page.mouse.move(area.x + area.width * f, area.y + area.height / 2);
  await point(0.4);
  await page.mouse.down();
  await point(0.75);
  await page.mouse.up();
  assert.ok(Math.abs(+(await page.inputValue('#divide')) - 75) < 1.5);
  await page.locator('#compare').press('Home');
  assert.equal(await page.inputValue('#divide'), '0');
  await page.click('[data-cut="50"]');
  await page.click('[data-pose="9"]');
  await page.click('#bake');
  for (const a of [-12, 0, 12]) assert.ok(await page.isDisabled('[data-pose="' + a + '"]'));
  for (const a of [9, 6, 3, -3, -6, -9]) {
    await page.click('[data-pose="' + a + '"]');
    await dimensions(page, '#compare img', [[640, 515], full]);
  }
  await page.click('[data-crop="glint"]');
  assert.equal(await page.getAttribute('#bake', 'aria-pressed'), 'false');
  assert.ok(await page.isEnabled('[data-pose="0"]'));
  console.log('Lossless A/B, draggable divider, all six held-out 2D inbetweens');
}
async function eye(page) {
  await selectTab(page, 'eye');
  const available = await page
    .locator('[data-pass]:visible')
    .evaluateAll(buttons => buttons.map(b => b.dataset.pass));
  assert.ok(available.length >= 4);
  for (let a = -12; a <= 12; a += 3) {
    await page.click('[data-pose="' + a + '"]');
    for (const kind of available) {
      await page.click('[data-pass="' + kind + '"]');
      await dimensions(page, '#eyes img', [
        [276, 191],
        [276, 191],
      ]);
      assert.ok((await page.getAttribute('#volumeEye', 'src')).endsWith('-' + kind + '.png'));
      assert.equal(await page.locator('[data-pass][aria-pressed="true"]').count(), 1);
    }
  }
  assert.equal(await page.textContent('#vb'), '0.65%');
  if (available.includes('fixed')) {
    await page.click('[data-pass="fixed"]');
    assert.ok(await page.isVisible('#stripNote'));
    assert.equal(await page.locator('#graph polyline').count(), 2);
    await page.click('[data-pass="covered"]');
    assert.ok(!(await page.isVisible('#stripNote')));
  }
  assert.equal(await page.locator('#graph circle').count(), 18);
  console.log('Foreground, glint and shadow variants', available);
}
async function model(page) {
  await selectTab(page, 'model');
  const bounds = await page.locator('#scene').evaluate(s => {
    const c = s.querySelector('canvas');
    return [s.clientWidth - c.clientWidth, s.clientHeight - c.clientHeight];
  });
  assert.ok(
    bounds.every(x => x >= 0),
    'all seven rays should fit inside the inspection window'
  );
  const probe = () =>
    page.locator('#surface').evaluate(el => {
      const pixels = el.getContext('2d').getImageData(0, 0, el.width, el.height).data;
      let total = 0;
      for (let i = 0; i < pixels.length; i += 4) total += pixels[i];
      return total;
    });
  const snapshots = new Set([await probe()]);
  const initial = await page.textContent('#castStats');
  for (const id of ['front', 'wire', 'rays', 'zoom']) {
    await page.click('#' + id);
    snapshots.add(await probe());
    assert.equal(await page.textContent('#castStats'), initial);
  }
  assert.equal(snapshots.size, 5);
  if (await page.isVisible('#assumptions')) {
    assert.equal(await page.locator('#assumption option').count(), 9);
    const base = await probe();
    for (let i = 0; i < 8; i++) {
      await page.selectOption('#assumption', String(i));
      assert.notEqual(await probe(), base);
      assert.notEqual(await page.textContent('#castStats'), initial);
    }
    await page.selectOption('#assumption', '0');
    assert.match(await page.textContent('#assumptionResult'), /0\.359.+0\.393/);
    await page.click('[data-pose="0"]');
    assert.equal((await page.textContent('#castStats')).match(/0\.000 px/g).length, 2);
    await page.selectOption('#assumption', '');
    console.log('Eight alternative surfaces, fixed rest contacts and the flatter counterexample');
  }
  await page.click('[data-pose="0"]');
  assert.notEqual(await page.textContent('#castStats'), initial);
  await selectTab(page, 'findings');
  for (const url of await page.locator('a[href]').evaluateAll(nodes => nodes.map(n => n.href))) {
    assert.ok(fs.existsSync(fileURLToPath(url)), 'missing ' + url);
  }
  console.log('Surface camera, contacts, wireframe, rays and document links');
}
async function portable(page) {
  await page.goto(link('slider.html'), { timeout: 60000 });
  assert.equal(await page.locator('#compare option').count(), 11);
  for (let i = 0; i < 11; i++) {
    await page.selectOption('#compare', String(i));
    await dimensions(page, '#art,#ref', [
      [1727, 2428],
      [1727, 2428],
    ]);
  }
  for (const area of ['all', 'eye', 'cheek', 'head', 'rim', 'chin']) {
    await page.selectOption('#jump', area);
    assert.equal(await page.inputValue('#jump'), area);
  }
  await page.click('[data-r="0"]');
  assert.equal(await page.getAttribute('#bar', 'aria-valuenow'), '0');
  console.log('Single-file slider, 11 pairs, full view and five regions');
}
async function run() {
  const browser = await chromium.launch({ channel: 'chromium', headless: true });
  const errors = [];
  try {
    const page = await browser.newPage({ viewport: { width: 1320, height: 880 }, reducedMotion: 'reduce' });
    page.setDefaultTimeout(15000);
    page.on('pageerror', e => errors.push(e.message));
    page.on('request', r => {
      if (/^https?:/.test(r.url())) errors.push('external request ' + r.url().slice(0, 120));
    });
    if (process.argv[3] === 'slider') await portable(page);
    else {
      await page.addInitScript(() => {
        const draw = CanvasRenderingContext2D.prototype.drawImage;
        CanvasRenderingContext2D.prototype.drawImage = function (source, ...args) {
          const result = draw.call(this, source, ...args);
          if (source.id === 'film') {
            this.canvas.lastDraw = args;
            this.canvas.sampleTime = source.currentTime;
          }
          return result;
        };
      });
      await page.goto(link('index.html') + '#play');
      await movies(page);
      await mat(page);
      await eye(page);
      await model(page);
      for (const width of [390, 360]) {
        await page.setViewportSize({ width, height: 844 });
        await page.goto(link('index.html') + '#detail');
        await page.locator('#lensB').waitFor({ state: 'visible' });
        const [a, b] = await page
          .locator('#lens canvas')
          .evaluateAll(cs => cs.map(c => c.getBoundingClientRect()));
        assert.ok(a.bottom <= b.top && b.width > 300 && a.height > 150);
        assert.ok(await page.locator('#videoBar').evaluate(n => n.scrollWidth <= n.clientWidth));
        for (const tab of ['play', 'wipe', 'eye', 'model', 'findings']) await selectTab(page, tab);
        await selectTab(page, 'model');
        assert.ok(
          await page
            .locator('#scene')
            .evaluate(n => n.scrollHeight <= n.clientHeight && n.scrollWidth <= n.clientWidth)
        );
        await page.goto(link('index.html') + '#blind');
        await page.locator('#viewer.mask:not(.waiting)').waitFor();
        assert.ok(await page.isVisible('#trial'));
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
        assert.ok(await page.locator('nav').evaluate(n => n.scrollWidth <= n.clientWidth));
        assert.ok(await page.locator('#trial').evaluate(n => n.scrollWidth <= n.clientWidth));
        assert.ok(await page.locator('#movieMode').evaluate(n => n.scrollWidth <= n.clientWidth));
      }
      console.log('No horizontal overflow at 390px or 360px');
    }
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
}
run().catch(e => {
  console.error(e);
  process.exitCode = 1;
});
