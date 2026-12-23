// Typeset the review cards and film captions from the actual brush replays.

const { chromium } = require('playwright'),
  fs = require('node:fs'),
  path = require('node:path'),
  { pathToFileURL } = require('url');
const root = path.resolve(process.argv[2] || 'work/turn');
const rows = JSON.parse(fs.readFileSync(path.join(root, 'study.json')));
const mode = (m, a) => (!a ? 'rest' : m + '-' + (a < 0 ? 'm' : 'p') + String(Math.abs(a)).padStart(2, '0'));
const common =
  '<meta charset="utf-8"><style>*{box-sizing:border-box}body{margin:0;background:#10151f;color:#f7f7fa;font:500 17px "PingFang SC",sans-serif;--y:#ffe167;--v:#90e6df}span{display:block}img{display:block;width:100%}em,i{font-style:normal}i{color:#9ba9bf}em{color:var(--y)}b{font-weight:650}small{font:600 14px Menlo,monospace;letter-spacing:1px;color:#91a2bc}.m{font-family:"SF Mono",Menlo,monospace;font-variant-numeric:tabular-nums}.vol{color:var(--v)}header{padding:0 24px;display:flex;justify-content:space-between;align-items:center;height:82px}h1{font-size:28px;font-weight:620;letter-spacing:1px;margin:0}header b{font-size:25px;color:#111827;background:var(--y);padding:2px 10px;margin-right:18px}footer{padding:0 24px;height:59px;color:#c3cee0;font-size:17px;display:flex;align-items:center;justify-content:space-between}section{display:grid;gap:4px}div{overflow:hidden}section span {display:flex;align-items:center;justify-content:space-between;padding:12px 17px 13px;background:#1d2432}.thumb{position:relative}.thumb img{position:absolute;max-width:none}.label{display:flex;align-items:center;justify-content:center;background:#1a2230;flex-direction:column;gap:12px;font-size:21px;font-weight:620}.label b{font-size:34px}.label small{font-size:13px;display:block}</style>';
function frame(key, w, h, x, y, s) {
  return (
    '<div class="thumb" style="width:' +
    w +
    'px;height:' +
    h +
    'px"><img src="stills/' +
    key +
    '.png" style="width:' +
    1727 * s +
    'px;top:-' +
    y * s +
    'px;left:-' +
    x * s +
    'px"></div>'
  );
}
function title(t, g) {
  return '<header><h1><b>画 皮</b>' + t + '</h1><small>' + g + '</small></header>';
}
function header(m) {
  return m === 'flat'
    ? '<div class="label"><b class="m"><em>A</em></b>纯二维<small>2D</small></div>'
    : '<div class="label"><b class="vol m">B</b>局部白模<small>3D → 2D</small></div>';
}
function eye() {
  let html = title('守岸人  ·  发束怎样遮住眼神光', '01   /   OCCLUSION');
  html += '<section style="grid-template-columns:152px repeat(4,1fr)"><div></div>';
  for (const a of [-12, 0, 6, 12])
    html +=
      '<span style="font-size:21px;justify-content:center">' +
      (a > 0 ? '向画面右侧 ' + a + '°' : a < 0 ? '向画面左侧 ' + -a + '°' : '起始角度') +
      '</span>';
  for (const m of ['flat', 'volume']) {
    html += header(m);
    for (const a of [-12, 0, 6, 12]) {
      const k = mode(m, a),
        w = rows[k].retained * 100;
      html +=
        '<div><img style="width:374px" src="stills/' +
        k +
        '-covered.png"><span><i>保留</i><b style="font-size:23px;color:var(--' +
        (m === 'flat' ? 'y' : 'v') +
        ')" class="m">' +
        w.toFixed(2) +
        '%</b></span></div>';
    }
  }
  return (
    html +
    '</section><footer>保留比例按撤掉四笔眼神光后的像素差总量计算。每格都用同一姿态、拨开发束后的结果作基准。<small>1,727 × 2,428 &nbsp; / &nbsp; 3,696 笔</small></footer>'
  );
}
function face() {
  let s =
    title('守岸人  ·  向左与向右', '02   /   HEAD TURN') +
    '<section style="grid-template-columns:144px repeat(3,1fr)"><div></div>';
  for (const a of [-12, 0, 12])
    s +=
      '<span style="font-size:21px;justify-content:center">' +
      (a < 0 ? '向画面左侧 12°' : a > 0 ? '向画面右侧 12°' : '起始角度') +
      '</span>';
  for (const m of ['flat', 'volume']) {
    s += header(m);
    for (const a of [-12, 0, 12]) s += frame(mode(m, a), 516, 469, 307, 176, 0.62);
  }
  return (
    s +
    '</section><footer>同一套笔画、相同笔序与压感。观察画面左眼的反光、发梢在面颊上的投影和下巴相对颈饰的位置。<small>YAW &nbsp; −12° / +12°</small></footer>'
  );
}
function emphasis() {
  const a = 9;
  let s = title('守岸人  ·  当发梢掠过眼睛', '+09°   /   HAIR × LIGHT');
  s += '<section style="grid-template-columns:repeat(2,1fr);gap:6px">';
  for (const m of ['flat', 'volume']) {
    const k = mode(m, a);
    s +=
      '<div><span style="height:58px;font-size:23px">' +
      (m === 'flat' ? '<em>A　纯二维</em>' : '<b class="vol">B　局部白模</b>') +
      '<i style="font-size:19px">向画面右侧 9°</i></span>' +
      frame(k, 824, 644, 338, 271, 1) +
      '</div>';
  }
  for (const m of ['flat', 'volume']) {
    const k = mode(m, a),
      r = rows[k].retained;
    s +=
      '<div style="display:flex;background:#1a2230;gap:5px"><img style="width:315px" src="stills/' +
      k +
      '-covered.png"><img style="width:315px" src="stills/' +
      k +
      '-revealed.png"><div class="label" style="font-size:16px;width:184px"><i>眼神光保留</i><b class="m" style="font-size:29px;color:var(--' +
      (m === 'flat' ? 'y' : 'v') +
      ')">' +
      (100 * r).toFixed(2) +
      '%</b></div></div>';
  }
  return (
    s +
    '</section><footer>每组下方左图为成画，右图只撤下发束和投影。眼神光保留比例按四笔反光对最终像素的影响计算。<small>4 笔反光 &nbsp; / &nbsp; 3,696 笔</small></footer>'
  );
}
function crossings() {
  const { poses } = JSON.parse(fs.readFileSync(path.join(root, 'crossings.json')));
  const distance = Math.abs(poses[0].tip[0] - poses[120].tip[0]);
  const views = [
    ['向右经过 0°', '0.00 s', 'swing-0.png', poses[0].retained],
    ['发束静止', '起始稿', 'stills/rest-covered.png', rows.rest.retained],
    ['向左经过 0°', '2.00 s', 'swing-120.png', poses[120].retained],
  ];
  return (
    title('守岸人  ·  同一个角度，发梢还在动', '03   /   FOLLOW THROUGH') +
    '<section style="grid-template-columns:repeat(3,1fr)">' +
    views
      .map(
        ([name, when, source, value]) =>
          '<div><span><b style="font-size:22px">' +
          name +
          '</b><small>' +
          when +
          '</small></span>' +
          '<img src="' +
          source +
          '"><span><i>眼神光保留</i><b class="vol m" style="font-size:26px">' +
          (value * 100).toFixed(2) +
          '%</b></span></div>'
      )
      .join('') +
    '</section><footer>两次经过 0°，发梢的横向位置相差约 ' +
    distance.toFixed(1) +
    ' 像素。撤掉发束和投影，两侧的底画完全一致。<small>9 笔变化  /  3,696 笔</small></footer>'
  );
}
async function shoot() {
  const browser = await chromium.launch({ channel: 'chromium', headless: true });
  try {
    const title = await browser.newPage({ viewport: { width: 1920, height: 120 } });
    await title.goto(pathToFileURL(path.join(__dirname, 'titles.html')).href);
    await title.evaluate(() => document.fonts.ready);
    await title.screenshot({ path: path.join(root, 'titles.png') });
    await title.close();
    for (const [file, w, content] of [
      ['glints', 1664, eye()],
      ['turns', 1708, face()],
      ['preview', 1654, emphasis()],
      ...(fs.existsSync(path.join(root, 'crossings.json')) ? [['crossings', 1664, crossings()]] : []),
    ]) {
      const page = await browser.newPage({ viewport: { width: w, height: 600 } });
      const dir = fs.mkdtempSync(path.join(root, '.proof-'));
      const html = path.join(dir, file + '.html');
      fs.writeFileSync(
        html,
        '<!doctype html><base href="' + pathToFileURL(root).href + '/">' + common + content
      );
      await page.goto(pathToFileURL(html).href);
      const dims = await page.evaluate(async () => {
        await document.fonts.ready;
        await Promise.all([...document.images].map(im => im.decode()));
        return [document.body.scrollWidth, document.body.scrollHeight];
      });
      console.log(file, dims);
      await page.screenshot({ path: path.join(root, file + '.png'), fullPage: true });
      await page.close();
      fs.unlinkSync(html);
      fs.rmdirSync(dir);
    }
  } finally {
    await browser.close();
  }
}
shoot();
