'use strict';
const $ = id => document.getElementById(id);
const all = (selector, root = document) => Array.from(root.querySelectorAll(selector));
const data = JSON.parse($('data').textContent);
const { study, mesh, keys, ablation } = data;
const angles = [-12, -9, -6, -3, 0, 3, 6, 9, 12];
const ranges = {
  head: [298, 202, 866, 757],
  full: [0, 0, 1727, 2428],
  glint: [424, 510, 276, 191],
  shadow: [430, 580, 330, 277],
  baked: [410, 400, 640, 515],
  blind: [240, 128, 958, 960],
};
const pressed = (button, value) => button.setAttribute('aria-pressed', String(!!value));
const group = (id, field, value) => all('button', $(id)).forEach(b => pressed(b, b.dataset[field] === value));
const sign = a => (a > 0 ? '+' : '') + a + '°';
const pct = (value, n = 2) => (value * 100).toFixed(n) + '%';
const key = (m, a) => (a ? m + '-' + (a < 0 ? 'm' : 'p') + String(Math.abs(a)).padStart(2, '0') : 'rest');
const source = (m, a, suffix = '') => 'stills/' + key(m, a) + suffix + '.png';
const metric = (label, value, color = '') =>
  '<div class="split"><span class="control-label">' +
  label +
  '</span><output class="' +
  color +
  '">' +
  value +
  '</output></div>';
const sides = (a, b, unit = '') =>
  '<span class="a">' + a + '</span> · <span class="b">' + b + '</span> ' + unit;
const film = $('film');
const lens = $('lens');
const panes = all('canvas', lens).map(c => c.getContext('2d'));
let degree = 9,
  page = '',
  crop = 'head',
  variant = 'covered',
  baked = false,
  movie = 'pair',
  closeUp = true;
const image = (element, url, rect, small = false) => {
  const [x, y, w, h] = rect;
  if (element.getAttribute('src') !== url) element.src = url;
  Object.assign(element.style, {
    top: small ? '0' : (-y / h) * 100 + '%',
    left: small ? '0' : (-x / w) * 100 + '%',
    width: small ? '100%' : (1727 / w) * 100 + '%',
  });
};
function divider(value) {
  let pos = Math.max(0, Math.min(100, value));
  $('divide').value = pos;
  $('compare').style.setProperty('--pos', pos + '%');
  $('compare').setAttribute('aria-valuenow', Math.round(pos));
  $('divider').hidden = pos === 0 || pos === 100;
}
function drag(el, fn) {
  let origin = 0,
    last = 0;
  function move(e) {
    const r = el.getBoundingClientRect();
    fn((e.clientX - r.left) / r.width, origin, e.clientX - last);
    last = e.clientX;
  }
  el.onpointerdown = e => {
    if (!e.isPrimary || e.button !== 0) return;
    el.setPointerCapture(e.pointerId);
    origin = last = e.clientX;
    move(e);
  };
  el.onpointermove = e => {
    if (el.hasPointerCapture(e.pointerId)) move(e);
  };
}
drag($('compare'), fraction => divider(fraction * 100));
$('divide').oninput = e => divider(+e.target.value);
all('[data-cut]').forEach(b => (b.onclick = () => divider(+b.dataset.cut)));
$('compare').onkeydown = e => {
  const k = { ArrowLeft: -3, ArrowRight: 3, Home: -100, End: 100 }[e.key];
  if (k) {
    e.preventDefault();
    divider(+$('divide').value + k);
  }
};
function fit() {
  const parent = $('mat'),
    rect = ranges[baked ? 'baked' : crop];
  const k = Math.min(parent.clientWidth / rect[2], parent.clientHeight / rect[3]);
  $('compare').style.width = rect[2] * k + 'px';
  $('compare').style.height = rect[3] * k + 'px';
}
new ResizeObserver(fit).observe($('mat'));
function wipe() {
  const poseA = study[key('flat', degree)],
    poseB = study[key('volume', degree)];
  const rect = ranges[baked ? 'baked' : crop];
  const heldout = keys.paintings[degree];
  const left = baked ? 'inbetween/' + key('volume', degree) + '.png' : source('flat', degree);
  const right = source('volume', degree);
  image($('leftImage').firstElementChild, left, rect, baked);
  image($('rightImage').firstElementChild, right, rect);
  $('getA').href = left;
  $('getB').href = right;
  $('leftTag').textContent = baked ? 'C　三稿插值' : 'A　纯二维';
  $('allLeft').textContent = baked ? '只看 C' : '只看 A';
  $('getA').textContent = baked ? '下载 C 局部' : '下载 A';
  $('bake').textContent = baked ? '换回纯二维' : '把左图换成三稿插值';
  pressed($('bake'), baked);
  group('crops', 'crop', baked ? '' : crop);
  if (!baked) {
    $('readout').innerHTML =
      metric('眼神光保留', sides(pct(poseA.retained, 1), pct(poseB.retained, 1))) +
      metric(
        '影子横向偏移',
        sides(poseA.geometry.shadow[0].toFixed(2), poseB.geometry.shadow[0].toFixed(2), 'px')
      ) +
      metric('左上睑跨度', sides(poseA.geometry.left_lid.toFixed(1), poseB.geometry.left_lid.toFixed(1), 'px'));
    $('bakeNote').textContent = '三稿插值不再调用曲面。选任一观察位置可回到 A / B。';
  } else {
    $('readout').innerHTML =
      metric('高光影响像素', sides(heldout.glint.over_8, poseB.glint.over_8)) +
      metric('通道平均差', heldout.mean_abs.toFixed(3) + ' / 255') +
      metric('最大通道差', heldout.peak + ' / 255');
    $('bakeNote').textContent =
      '在 640 × 515 的脸部区域里，' + pct(heldout.over_8 / heldout.n) + ' 的像素至少有一个通道差超过 8 级。';
  }
  fit();
}
all('[data-crop]').forEach(
  b =>
    (b.onclick = () => {
      baked = false;
      crop = b.dataset.crop;
      setAngle(degree);
    })
);
$('bake').onclick = () => {
  baked = !baked;
  setAngle(baked && !keys.paintings[degree] ? (degree < 0 ? -6 : 6) : degree);
};
$('marks').innerHTML = angles.map(a => '<button data-pose="' + a + '">' + sign(a) + '</button>').join('');
all('[data-pose]').forEach(b => (b.onclick = () => setAngle(+b.dataset.pose)));
function setAngle(a) {
  if (!angles.includes(a)) return;
  degree = a;
  group('marks', 'pose', String(a));
  all('[data-pose]').forEach(b => (b.disabled = page === 'wipe' && baked && !keys.paintings[+b.dataset.pose]));
  $('angleText').textContent = degree ? (a < 0 ? '向左 ' : '向右 ') + Math.abs(a) + '°' : '起始画稿';
  if (page === 'wipe') wipe();
  if (page === 'eye') eyes();
  if (page === 'model') renderModel();
}
function graph() {
  const profile = data.shadow?.profiles?.[key('volume', degree)];
  const slice = profile && ['unlit', 'fixed', 'pigment'].includes(variant);
  $('curveNote').hidden = !data.continuity || slice;
  $('stripNote').hidden = !slice;
  $('graphTitle').textContent = slice ? 'B　发梢下方的影子' : '成画里还剩多少眼神光';
  $('graph').setAttribute('aria-label', $('graphTitle').textContent);
  $('graphLegend').textContent = '与同角度拨开发束后的结果相比';
  const x = i => 50 + 80 * i,
    y = t => 179 - t * 154;
  let svg =
    '<rect x="' + (x(angles.indexOf(degree)) - 17) + '" y="8" width="34" height="178" rx="4" fill="#334257"/>';
  function label(u, v, s) {
    return (
      '<text text-anchor="middle" x="' +
      u +
      '" y="' +
      v +
      '" fill="#c6d0e0" font-family="monospace" font-size="13">' +
      s +
      '</text>'
    );
  }
  if (slice) {
    const alternate = variant === 'pigment' ? 'pigment' : 'fixed';
    const name = alternate === 'fixed' ? '固定影距' : '起始影色';
    $('graphLegend').textContent = '青色实线为成画，白色虚线为' + name;
    const dx = profile.center.covered - profile.center[alternate];
    const shift =
      Math.abs(dx) < 0.005 ? '重合' : (dx < 0 ? '向左' : '向右') + Math.abs(dx).toFixed(2) + ' 像素';
    $('stripNote').textContent =
      '取画布第 637–641 行的平均亮度。横轴为画布横坐标，纵轴为这一笔压暗的亮度级数。成画的阴影重心相对' +
      name +
      (shift === '重合' ? '保持' : '') +
      shift +
      '。';
    svg = '';
    for (let t = 0; t <= 30; t += 10)
      svg += '<path d="M47 ' + y(t / 30) + 'H705" stroke="#354356"/>' + label(21, y(t / 30) + 5, t);
    for (let i = 0; i <= 8; i++) svg += label(x(i), 205, profile.x0 + 6 * i);
    for (const kind of ['covered', alternate]) {
      const points = profile.curves[kind].map((n, i) => x(i / 6) + ',' + y(n / 30)).join(' ');
      const style =
        kind === 'covered'
          ? 'stroke="#81e2d6" stroke-width="4"'
          : 'stroke="#f0f3fc" stroke-dasharray="7 5" stroke-width="2"';
      svg += '<polyline ' + style + ' fill="none" points="' + points + '"/>';
    }
    $('graph').innerHTML = svg;
    return;
  }
  for (let t = 0; t <= 1; t += 0.25) {
    svg += '<path d="M47 ' + y(t) + 'H705" stroke="#354356"/>' + label(21, y(t) + 5, pct(t, 0));
  }
  angles.forEach((a, i) => {
    svg += label(x(i), 205, sign(a));
  });
  for (const m of ['flat', 'volume']) {
    const color = m === 'flat' ? '#ffdf63' : '#81e2d6';
    const coords = angles.map((a, i) => [x(i), y(study[key(m, a)].retained)]);
    const trace = data.continuity
      ? data.continuity[m].rows.map(r => [x((r.degrees + 12) / 3), y(r.retained)])
      : coords;
    svg +=
      '<polyline stroke="' +
      color +
      '" stroke-width="2.5" fill="none" points="' +
      trace.map(p => p.join(',')).join(' ') +
      '"/>';
    coords.forEach(([u, v], i) => {
      svg +=
        '<circle cx="' +
        u +
        '" cy="' +
        v +
        '" r="' +
        (angles[i] === degree ? 6 : 3.7) +
        '" stroke="#142132" stroke-width="1.5" fill="' +
        color +
        '"/>';
    });
  }
  $('graph').innerHTML = svg;
}
function eyes() {
  group('variants', 'pass', variant);
  $('shadowPanel').hidden = !data.shadow;
  if (data.shadow) {
    group('shadowPass', 'pass', variant);
    const pair = ['flat', 'volume'].map(m => data.shadow.poses[key(m, degree)]);
    $('shadowStats').innerHTML = [
      ['unlit', '只撤投影'],
      ['fixed', '固定影距'],
      ['pigment', '还原影色'],
    ]
      .map(([code, label]) => metric(label, sides(pair[0][code].peak, pair[1][code].peak, '级')))
      .join('');
  }
  for (const m of ['flat', 'volume']) {
    const row = study[key(m, degree)],
      side = m === 'flat' ? 'a' : 'b';
    $(m + 'Eye').src = source(m, degree, '-' + variant);
    $('v' + side).textContent = pct(row.retained);
    $('c' + side).textContent = row.glint.over_8 + ' 个像素';
  }
  $('variantNote').textContent = {
    covered: '保留所有笔画。右转时，画面左眼的反光逐步进入发束后面。',
    revealed: '这时仅撤掉八笔发束与一笔投影。睫毛、虹膜与四笔主反光都在原处。',
    omitted: '保持前景，单独撤掉眼神光。右转 12° 时留意白模版，变化已经很难察觉。',
    source: '同时撤去前景九笔和眼神光四笔。剩余的亮色来自其他眼部用笔。',
    unlit: '保留发束和眼神光，只撤掉投影。与成画来回切换，留意发梢右下方的一道软边。',
    fixed: '保持眼睛和发束原位，改为向右 12、向下 11 像素落影。A 已经这样画，所以不变。试试左转 12°。',
    pigment: '保持投影位置和压力，只把这一笔的颜色与透明度恢复到起始稿。',
  }[variant];
  graph();
}
all('[data-pass]').forEach(
  b =>
    (b.onclick = () => {
      variant = b.dataset.pass;
      eyes();
    })
);
const alternatives = data.sensitivity?.designs.filter(row => !row.nominal) || [];
let receiver = mesh;
function chooseModel() {
  const id = $('assumption').value;
  const option = id === '' ? null : alternatives[Number(id)];
  if (!option) {
    receiver = mesh;
    $('assumptionResult').textContent =
      '试试起伏 75%、深度差 45 的组合。在这组假设下，二维的固定影距更接近网格计算结果。';
  } else {
    const { relief, ray, origin, contacts, mean_by_angle: errors, mean } = option;
    const scale = ([x, y, z]) => [x, y, z * relief];
    const hits = {};
    for (const a of angles) {
      const index = data.sensitivity.angles.indexOf(a);
      hits[a] = {
        contact: contacts[a],
        flat: { mean: errors.flat[index] ?? 0 },
        volume: { mean: errors.volume[index] ?? 0 },
      };
    }
    receiver = {
      ...mesh,
      ray,
      relief,
      origin,
      hits,
      vertices: mesh.vertices.map(row => row.map(scale)),
      lines: Object.fromEntries(Object.entries(mesh.lines).map(([name, path]) => [name, path.map(scale)])),
    };
    $('assumptionResult').textContent =
      '取 24 个非零转角的平均偏差，纯二维为 ' +
      mean.flat.toFixed(3) +
      ' 像素，局部白模为 ' +
      mean.volume.toFixed(3) +
      ' 像素。';
  }
  renderModel();
}
if (alternatives.length) {
  $('assumptions').hidden = false;
  alternatives.forEach(({ relief, gap }, i) =>
    $('assumption').add(new Option('起伏 ' + relief * 100 + '% · 深度差 ' + gap, String(i)))
  );
  $('assumption').onchange = chooseModel;
  chooseModel();
}
function renderModel() {
  if (page !== 'model') return;
  const on = id => $(id).getAttribute('aria-pressed') === 'true';
  drawReceiver($('surface'), receiver, degree, +$('camera').value, on('wire'), on('rays'), closeUp);
  $('camValue').textContent = '相机 ' + $('camera').value + '°';
  $('zoom').textContent = closeUp ? '看全脸' : '看局部';
  const row = receiver.hits[degree];
  $('castStats').innerHTML =
    metric('转头角度', sign(degree)) +
    metric('二维与网格平均差', row.flat.mean.toFixed(3) + ' px', 'a') +
    metric('白模与网格平均差', row.volume.mean.toFixed(3) + ' px', 'b') +
    '<p class="note">比较七处从发束到影子的二维位移。相机侧看不改变这些读数。</p>';
}
$('camera').oninput = renderModel;
$('front').onclick = () => {
  $('camera').value = 0;
  renderModel();
};
$('side').onclick = () => {
  $('camera').value = 55;
  renderModel();
};
for (const id of ['rays', 'wire'])
  $(id).onclick = () => {
    pressed($(id), $(id).getAttribute('aria-pressed') !== 'true');
    renderModel();
  };
$('zoom').onclick = () => {
  closeUp = !closeUp;
  renderModel();
};
drag($('surface'), (f, orig, dx) => {
  $('camera').value = +$('camera').value + dx / 3;
  renderModel();
});
function findings() {
  const detail = angles.map(a => {
    const u = study[key('flat', a)],
      v = study[key('volume', a)];
    return [
      sign(a),
      pct(u.retained),
      pct(v.retained),
      v.geometry.shadow[0].toFixed(2) + ' px',
      v.geometry.shadow[1].toFixed(2) + ' px',
    ];
  });
  function table(head, values) {
    return (
      '<div class="table"><table><thead><tr>' +
      head.map(t => '<th>' + t + '</th>').join('') +
      '</tr></thead><tbody>' +
      values.map(row => '<tr>' + row.map(v => '<td>' + v + '</td>').join('') + '</tr>').join('') +
      '</tbody></table></div>'
    );
  }
  function panel(title, text, cl = '') {
    return '<article class="panel ' + cl + '"><h2>' + title + '</h2>' + text + '</article>';
  }
  const swap = [3, 6, 9, 12].map(a => [
    sign(a),
    ...['flat', 'lock', 'catch', 'both'].map(k => ablation[a][k].over_8),
  ]);
  const avg = Object.values(keys.geometry),
    variation = avg.reduce((x, y) => x + y.baked.mean, 0) / avg.length;
  const peak = Math.max(...avg.map(i => i.baked.maximum));
  const light = [-12, -6, 0, 6, 12].map(a => [
    sign(a),
    ...['flat', 'volume'].flatMap(m => {
      const s = study[key(m, a)].light;
      return s.final.map(({ y_prime }, i) => (y_prime - s.fixed[i].y_prime).toFixed(1));
    }),
  ]);
  const held = [-9, -6, -3, 3, 6, 9].map(a => {
    const r = keys.paintings[a];
    return [
      sign(a),
      r.mean_abs.toFixed(3),
      pct(r.over_8 / r.n),
      r.glint.over_8,
      study[key('volume', a)].glint.over_8,
    ];
  });
  $('findings').innerHTML =
    panel(
      '让白模决定遮挡关系，让画笔决定成画',
      '<p>左右各转 12°，纯二维已经能画出可信的眼距和脸形变化。白模的收益集中在发束经过眼神光的几帧，以及发梢投影与皮肤的相对位置。两版脸颊上的明暗变化很接近。</p>' +
        '<p>两组都从同一幅画起步。A 在画面上分别安排五官、发束和高光的运动，按左右位置调色。B 给这些控制点加上局部深度，旋转后重新投影，沿固定光线求交，并按表面朝向改笔色。两版共用帽沿和颈部的约束。</p>',
      'full'
    ) +
    panel(
      '01　眼神光与投影',
      table(['转角', 'A 保留', 'B 保留', 'B 横移', 'B 纵移'], detail) +
        '<p class="note">横移和纵移均指投影相对发束的平均距离。A 的距离固定在右移 12、下移 11 像素。遮得更多只说明前后关系有差别。</p>'
    ) +
    panel(
      '02　谁在改变反光',
      '<p>让二维版的眼睛保持原位，依次换用白模的发束与投影轨迹、眼神光轨迹、两组轨迹。只改位置，不改颜色和压力。</p>' +
        table(['转角', '原二维', '换发束', '换反光', '都换'], swap) +
        '<p class="note">表中数字是撤掉四笔反光后通道差大于 8 的像素数。这组单独重放眼色、睫毛、投影和发束四层，和完整画面会有少量差异。</p>' +
        '<p>用同一张起始稿可以设定不同的眼球深度。这里给画面左眼的反光设了 44 像素的有效深度。' +
        (data.depth
          ? '将其改成 33 或 55 像素后，右转 9° 时保留量分别为 ' +
            pct(data.depth[9][33].retained) +
            ' 和 ' +
            pct(data.depth[9][55].retained) +
            '。'
          : '') +
        '</p>'
    ) +
    panel(
      '03　把调光和位移分开',
      table(['转角', 'A 左颊', 'A 右颊', 'B 左颊', 'B 右颊'], light) +
        '<p class="note">在同一姿态恢复原笔色和透明度，比较随脸颊移动的两个 17 × 17 小方块。正值变亮，负值变暗。单位为 0–255 的显示亮度级。</p>' +
        '<p>测量只覆盖两个点附近。光位、脸形和发束高度是为当前画稿设置的，不能从正面画稿验证唯一的侧面或光场。</p>'
    ) +
    panel(
      '04　三张关键稿复画',
      table(['转角', '平均差', '差值 > 8', 'C 高光', 'B 高光'], held) +
        '<p class="note">C 只读取 −12°、0° 和 +12° 三稿的二维控制点，以正弦和余弦计算权重。颜色和透明度分段线性过渡。六个中间角度都没有参与拟合。</p>' +
        '<p>在 ' +
        keys.angles +
        ' 个不同角度比较 ' +
        keys.points.toLocaleString('zh-CN') +
        ' 个控制点。C 与逐角度计算的 B 平均相差 ' +
        variation.toFixed(3) +
        ' 像素，最大 ' +
        peak.toFixed(3) +
        ' 像素。表中成画差值来自同一块 640 × 515 的面部区域。</p>'
    ) +
    (alternatives.length
      ? panel(
          '05　换一组脸形与光向，结论还成立吗？',
          '<p>把脸部起伏和发束到影子的深度差各改动 25%，重算光向，让七个落点在起始稿上保持原位。排除成画用的设定，另有 ' +
            alternatives.length +
            ' 种组合，其中 ' +
            alternatives.filter(r => r.mean.volume < r.mean.flat).length +
            ' 种更接近局部白模版。脸形更平、影子更近时，纯二维也可能更准。</p>' +
            table(
              ['起伏', '深度差', 'A 二维', 'B 白模', 'C 三稿'],
              alternatives.map(r => [
                r.relief * 100 + '%',
                r.gap,
                ...['flat', 'volume', 'three'].map(m => r.mean[m].toFixed(3)),
              ])
            ) +
            '<p class="note">每组比较 24 个非零转角、每角七个发束到投影的位移向量。表内为平均欧氏距离，单位为像素。这些都是假设的几何关系，无法验证作者想象中的真实脸形。<a href="#model">切换假设看白模</a></p>',
          'full'
        )
      : '') +
    panel(
      '查看原始材料',
      '<div class="row">' +
        Object.entries(data.files)
          .map(
            ([name, label]) =>
              '<a href="' + name + '" ' + (name.endsWith('.zip') ? 'download' : '') + '>' + label + '</a>'
          )
          .join('') +
        '<a href="turns.png">左右转头六格图</a><a href="glints.png">眼神光对照</a><a href="study.json">全幅测量</a><a href="ablation.json">分组替换</a><a href="keys.json">三稿复画</a><a href="editions/series.json">画稿索引</a><a href="cheek.obj" download>白模 OBJ</a></div>',
      'full'
    );
}
$('swing').hidden = !data.swing;
const rate = () => (movie === 'swing' ? 60 : data.fps);
const lengthInSeconds = () => (movie === 'swing' ? 4 : 8);
const loopFrames = () => rate() * lengthInSeconds();
const frameAt = () => Math.min(loopFrames() - 1, Math.floor((film.currentTime || 0) * rate() + 1e-5));
const yaw = f => 12 * Math.sin((2 * Math.PI * f) / loopFrames());
// One decoder, two crops from the exact same frame. No independent clocks.
function focusEye() {
  if (lens.hidden || page !== 'play') return;
  const [x, y, w, h] = ranges.glint;
  const pair = movie === 'pair';
  const split = pair || movie === 'blind';
  const width = split ? 1920 : movie === 'solo' ? 1728 : 1080;
  lens.classList.toggle('single', !pair);
  $('viewer').classList.toggle('pair-detail', pair);
  const [dx, dy] = split ? [240, 128 - 72] : movie === 'solo' ? [0, 0] : [178, 56];
  for (let i = 0; i < (pair ? 2 : 1); ++i) {
    const side = pair ? i : Number(movie === 'blind' && $('viewer').classList.contains('second'));
    if (film.readyState < 2 || film.videoWidth !== width) panes[i].clearRect(0, 0, w, h);
    else panes[i].drawImage(film, x - dx + side * 962, y - dy, w, h, 0, 0, w, h);
  }
}
function detail(on) {
  lens.hidden = !on;
  pressed($('scope'), on);
  $('viewer').classList.toggle('pair-detail', on && movie === 'pair');
  if (on) focusEye();
}
$('scope').onclick = () => detail(lens.hidden);
lens.onclick = () => $('pause').click();
for (const event of ['loadeddata', 'seeked', 'pause']) film.addEventListener(event, focusEye);
const seek = f => {
  if (film.readyState >= 1) film.currentTime = (f + 0.03) / rate();
};
function readTime() {
  const f = frameAt(),
    v = yaw(f);
  $('progress').value = f;
  $('elapsed').textContent = (f / rate()).toFixed(2) + ' / ' + lengthInSeconds().toFixed(2) + ' s';
  $('where').textContent =
    Math.abs(v) < 0.05 ? '起始 0°' : (v < 0 ? '左 ' : '右 ') + Math.abs(v).toFixed(1) + '°';
}
function tick() {
  readTime();
  if (!lens.hidden) focusEye();
  if (!film.paused) requestAnimationFrame(tick);
}
function playback() {
  const p = film.play();
  if (p)
    p.catch(() => {
      $('pause').textContent = '播放';
    });
}
film.onplay = () => {
  $('pause').textContent = '暂停';
  tick();
};
film.onpause = () => {
  $('pause').textContent = '播放';
  readTime();
};
film.onseeked = readTime;
film.onerror = () => {
  $('notice').hidden = false;
};
$('speed').onchange = e => (film.playbackRate = +e.target.value);
$('progress').oninput = e => {
  film.pause();
  seek(+e.target.value);
  readTime();
};
$('pause').onclick = () => (film.paused ? playback() : film.pause());
film.onclick = () => $('pause').click();
$('jump').onclick = () => {
  baked = false;
  crop = lens.hidden ? 'head' : 'glint';
  degree = Math.round(yaw(frameAt()) / 3) * 3;
  location.hash = 'wipe';
};
$('fullscreen').onclick = () => {
  if (document.fullscreenElement) document.exitFullscreen();
  else if ($('frameShell').requestFullscreen) $('frameShell').requestFullscreen();
  else if (movie !== 'blind' && film.webkitEnterFullscreen) film.webkitEnterFullscreen();
};
for (const button of all('[data-frame]')) {
  button.onclick = () => {
    film.pause();
    seek(+button.dataset.frame);
    $('frameShell').scrollIntoView({ block: 'center' });
  };
}
for (const a of angles) $('trialAngle').add(new Option('无损定格　' + sign(a), String(a)));
function trialView() {
  const angle = $('trialAngle').value;
  const still = angle !== 'live';
  $('videoBar').hidden = film.hidden = still;
  $('stillA').hidden = $('stillB').hidden = !still;
  if (still) {
    detail(false);
    film.pause();
    image($('stillA').firstElementChild, source('flat', +angle), ranges.blind);
    image($('stillB').firstElementChild, source('volume', +angle), ranges.blind);
  }
}
$('trialAngle').onchange = () => {
  trialView();
  if (!film.hidden && !matchMedia('(prefers-reduced-motion: reduce)').matches) playback();
};
let firstRight = false,
  revealed = false;
function trialChoice(which) {
  $('viewer').classList.toggle('second', firstRight !== Boolean(which));
  focusEye();
  group('trial', 'choice', String(which));
  const names = firstRight ? ['局部白模', '纯二维'] : ['纯二维', '局部白模'];
  all('[data-choice]').forEach((b, i) => (b.textContent = revealed ? names[i] : ['第一版', '第二版'][i]));
  $('reveal').textContent = revealed ? '再盲看' : '揭晓';
}
function trialStart() {
  firstRight = Math.random() < 0.5;
  revealed = false;
  trialChoice(0);
}
all('[data-choice]').forEach(b => (b.onclick = () => trialChoice(+b.dataset.choice)));
$('reveal').onclick = () => {
  if (revealed) return trialStart();
  revealed = true;
  trialChoice(+document.querySelector('[data-choice][aria-pressed="true"]').dataset.choice);
};
film.onloadeddata = film.oncanplay = () => $('viewer').classList.remove('waiting');
function switchMovie(id) {
  const phase = frameAt() / loopFrames(),
    play = !film.paused;
  const blind = id === 'blind';
  $('fullscreen').hidden = blind && !$('frameShell').requestFullscreen;
  $('trialAngle').value = 'live';
  trialView();
  $('trial').hidden = !blind;
  $('viewer').classList.toggle('mask', blind);
  $('jump').hidden = $('getMovie').hidden = blind;
  movie = id;
  focusEye();
  const url = { pair: 'turn.mp4', blind: 'turn.mp4', solo: 'portrait.mp4', swing: 'swing.mp4' }[id];
  $('viewer').classList.toggle('waiting', blind && (film.readyState < 2 || film.getAttribute('src') !== url));
  film.setAttribute(
    'aria-label',
    { pair: '纯二维与局部白模同步转头', blind: '转头盲看', solo: '局部白模全幅', swing: '发梢回摆' }[id]
  );
  const current = Math.min(loopFrames() - 1, Math.round(phase * loopFrames()));
  $('progress').max = loopFrames() - 1;
  if (film.getAttribute('src') !== url) {
    film.pause();
    $('notice').hidden = true;
    film.onloadedmetadata = () => {
      film.playbackRate = +$('speed').value;
      seek(current);
      readTime();
      if (play && page === 'play') playback();
    };
    film.src = url;
  }
  $('getMovie').href = url;
  group('movieMode', 'movie', id);
  $('jump').textContent = id === 'swing' ? '看最近的静态发束' : '看最近的无损姿态';
  $('returnPass').hidden = id !== 'swing';
  if (blind) {
    trialStart();
    $('screenNotes').textContent =
      '每次盲看随机排次序。按 1、2 或点按钮切换，再点揭晓。连续转头用同一条视频。看细影时，在下拉框选无损定格，直接对比两张画稿。';
    return;
  }
  if (id === 'swing') {
    const images = ['swing-0.png', source('volume', 0, '-covered'), 'swing-120.png'];
    all('img', $('crossings')).forEach((im, i) => {
      im.src = images[i];
    });
    const crest = data.crossings?.poses;
    const spacing = crest
      ? Math.abs(crest[0].tip[0] - crest[120].tip[0])
      : Math.abs(data.swing[0] - data.swing[120]);
    $('lagNote').textContent =
      '两次经过起始角度，眼睛和脸颊位置完全相同。发梢的横向偏移相差约 ' +
      spacing.toFixed(1) +
      ' 像素。' +
      (crest
        ? '向右经过时眼神光保留 ' +
          pct(crest[0].retained, 1) +
          '，向左经过时保留 ' +
          pct(crest[120].retained, 1) +
          '。'
        : '') +
      '点左右两张图，可以直接跳到对应帧。';
    $('screenNotes').textContent =
      '额外的 4 秒动作试验。加快转头，只让眼前一束头发随转向轻轻摆动。发梢和投影九笔联动，未计入 A / B。';
    return;
  }
  $('screenNotes').textContent =
    id === 'pair'
      ? '留意画面左眼。转向右侧时，发束先越过睫毛，再挡住反光。两版共用转角、光向和原笔序。空格暂停，方向键逐帧查看。'
      : '全幅保留头部与衣领、手和蝴蝶的位置关系。两端往复使用同一组姿态，便于核对回到原位时的变化。';
}
all('[data-movie]').forEach(b => (b.onclick = () => switchMovie(b.dataset.movie)));
function show() {
  const wanted = location.hash.slice(1);
  if (wanted === 'detail') movie = 'pair';
  if (wanted === 'blind') movie = 'blind';
  if (wanted === 'swing' && data.swing) movie = 'swing';
  page = all('[data-page]').some(b => b.dataset.page === wanted) ? wanted : 'play';
  for (const b of all('[data-page]')) {
    const current = b.dataset.page === page;
    pressed(b, current);
    $(b.dataset.page).hidden = !current;
  }
  $('angles').hidden = page === 'play' || page === 'findings';
  if (page !== 'play') film.pause();
  if (page === 'play') {
    switchMovie(movie);
    if (wanted === 'detail') detail(true);
    if (!matchMedia('(prefers-reduced-motion: reduce)').matches) playback();
  }
  if (page === 'findings') findings();
  if (page === 'wipe' && baked && !keys.paintings[degree]) degree = degree < 0 ? -6 : 6;
  setAngle(degree);
}
all('[data-page]').forEach(
  b =>
    (b.onclick = () => {
      location.hash = b.dataset.page;
    })
);
window.onhashchange = show;
window.onkeydown = e => {
  if (
    e.altKey ||
    e.ctrlKey ||
    e.metaKey ||
    /INPUT|SELECT|TEXTAREA/.test(e.target.tagName) ||
    e.target === $('compare')
  )
    return;
  if (page === 'play' && movie === 'blind' && ['1', '2'].includes(e.key)) {
    trialChoice(+e.key - 1);
    return;
  }
  if (page === 'play' && film.hidden) return;
  if (page === 'play' && e.code === 'Space' && e.target.tagName !== 'BUTTON') {
    e.preventDefault();
    $('pause').click();
  }
  if (!['ArrowRight', 'ArrowLeft'].includes(e.key)) return;
  const delta = e.key === 'ArrowRight' ? 1 : -1;
  if (page === 'play') {
    e.preventDefault();
    film.pause();
    seek((frameAt() + delta + loopFrames()) % loopFrames());
  } else if (!$('angles').hidden) {
    e.preventDefault();
    const options = angles.filter(a => page !== 'wipe' || !baked || keys.paintings[a]);
    setAngle(options[Math.max(0, Math.min(options.length - 1, options.indexOf(degree) + delta))]);
  }
};
divider(50);
show();
