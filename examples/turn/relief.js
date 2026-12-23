// Orthographic inspection of the actual contact-test triangles. No art texture.
function drawReceiver(canvas, model, degrees, camera, wire, rays, close = false) {
  const g = canvas.getContext('2d'),
    w = canvas.width,
    h = canvas.height;
  const radians = Math.PI / 180,
    az = camera * radians;
  const cs = Math.cos(az),
    sn = Math.sin(az),
    s = Math.sin(degrees * radians),
    c = Math.cos(degrees * radians);
  const [a, b] = model.down,
    [cx, cy] = model.pivot;
  const scale = close ? Math.min(w / 345, h / 347) : Math.min(w / 670, h / 700);
  function turn(X, Y, Z) {
    const d = (1 - c) * (a * X + b * Y);
    return [c * X + d * a + s * b * Z, c * Y + d * b - s * a * Z, c * Z + s * (a * Y - b * X)];
  }
  const relief = model.relief || 1;
  const [ox, oy, oz] = close ? turn(593 - cx, 576 - cy, 187 * relief) : [0, 23, 132 * relief];
  function project([x, y, z]) {
    const [X, Y, Z] = turn(x - cx, y - cy, z);
    return [
      w / 2 + (cs * (X - ox) + sn * (Z - oz)) * scale,
      h / 2 + (Y - oy) * scale,
      cs * (Z - oz) - sn * (X - ox),
    ];
  }
  const V = model.vertices,
    m = V.length,
    n = V[0].length;
  const P = V.map((row, i) =>
    row.map((v, j) => {
      const left = row[Math.max(0, j - 1)],
        right = row[Math.min(n - 1, j + 1)];
      const up = V[Math.max(0, i - 1)][j],
        down = V[Math.min(m - 1, i + 1)][j];
      const nx = (left[2] - right[2]) / (right[0] - left[0]);
      const ny = (up[2] - down[2] - nx * (down[0] - up[0])) / (down[1] - up[1]);
      const length = Math.hypot(nx, ny, 1);
      const [px, py, pz] = turn(nx / length, ny / length, 1 / length);
      const [rx, ry] = model.ray;
      const sun = (-rx * px - ry * py + pz) / Math.hypot(rx, ry, 1);
      const view = pz * cs - px * sn;
      // Studio key is shared with the experiment. Rim and fill aid inspection only.
      const tone =
        37 +
        155 * Math.max(0, sun) ** 1.5 +
        44 * Math.max(0, 0.9 * pz - 0.45 * px - 0.24 * py) +
        26 * (1 - Math.abs(view)) ** 3;
      return [...project(v), tone, view];
    })
  );
  g.clearRect(0, 0, w, h);
  const image = g.createImageData(w, h),
    depth = new Float32Array(w * h).fill(-999);
  function triangle(A, B, C) {
    const [x, y] = A,
      dx = B[0] - x,
      dy = B[1] - y,
      ex = C[0] - x,
      ey = C[1] - y;
    const det = dx * ey - ex * dy;
    if (det <= 1e-5) return;
    const x0 = Math.max(0, Math.floor(Math.min(x, B[0], C[0]))),
      x1 = Math.min(w - 1, Math.ceil(Math.max(x, B[0], C[0])));
    const y0 = Math.max(0, Math.floor(Math.min(y, B[1], C[1]))),
      y1 = Math.min(h - 1, Math.ceil(Math.max(y, B[1], C[1])));
    for (let j = y0; j <= y1; j++)
      for (let i = x0; i <= x1; i++) {
        const u = ((i + 0.5 - x) * ey - (j + 0.5 - y) * ex) / det,
          v = (dx * (j + 0.5 - y) - dy * (i + 0.5 - x)) / det,
          t = 1 - u - v;
        if (u < 0 || v < 0 || t < 0) continue;
        const k = j * w + i,
          z = A[2] * t + B[2] * u + C[2] * v;
        if (z <= depth[k]) continue;
        depth[k] = z;
        const value = A[3] * t + B[3] * u + C[3] * v;
        image.data[k * 4] = value * 0.986 - 4;
        image.data[k * 4 + 1] = value * 1.01;
        image.data[k * 4 + 2] = value * 1.025 + 7;
        image.data[k * 4 + 3] = 255;
      }
  }
  for (let i = 1; i < m; i++)
    for (let j = 1; j < n; j++) {
      const a = P[i - 1][j - 1],
        b = P[i - 1][j],
        c = P[i][j],
        d = P[i][j - 1];
      triangle(a, b, c);
      triangle(a, c, d);
    }
  g.putImageData(image, 0, 0);
  g.lineJoin = g.lineCap = 'round';
  function line(points, width, color, surface = false) {
    g.beginPath();
    let active = false;
    for (const [x, y, z] of points) {
      const z0 = depth[Math.floor(y) * w + Math.floor(x)];
      if (surface && (z0 === -999 || z + 6 < z0)) {
        active = false;
        continue;
      }
      if (active) g.lineTo(x, y);
      else g.moveTo(x, y);
      active = true;
    }
    g.lineWidth = width * scale;
    g.strokeStyle = color;
    g.stroke();
  }
  function circle([x, y], r, color) {
    g.beginPath();
    g.arc(x, y, r * scale, 0, 2 * Math.PI);
    g.fillStyle = color;
    g.fill();
  }
  if (wire) {
    for (let i = 0; i < m; i += 3) line(P[i], 0.8, '#27355250', true);
    for (let j = 0; j < n; j += 3)
      line(
        P.map(r => r[j]),
        0.8,
        '#27355250',
        true
      );
  }
  for (const [key, points] of Object.entries(model.lines)) {
    const weight = key.endsWith('core') ? 9 : key.endsWith('root') ? 4.5 : 2.5;
    line(points.map(project), weight, key === 's0105' ? '#51618058' : '#344462a8', true);
  }
  const lock = model.origin.map(project),
    contact = model.hits[degrees].contact.map(project);
  function ribbon(points, factor, color) {
    points
      .slice(1)
      .forEach((q, i) => line([points[i], q], (model.radius[i] + model.radius[i + 1]) * factor, color));
  }
  ribbon(contact, 1.1, '#2c1d5120');
  ribbon(contact, 0.73, '#46345e34');
  ribbon(lock, 1.05, '#10324a');
  ribbon(lock, 0.94, '#347284');
  ribbon(lock, 0.72, '#6dcacb');
  ribbon(lock, 0.5, '#9af3e4');
  line(lock, 1.8, '#248b8b');
  if (rays) {
    for (let i = 0; i < lock.length; i++) {
      const u = lock[i],
        v = contact[i];
      line([u, v], 3.2, '#22344bbc');
      line([u, v], 1.65, '#ffda56');
      circle(u, 4.5, '#143546');
      circle(u, 2.7, '#98fff3');
      circle(v, 5.1, '#3d3551');
      circle(v, 3.1, '#ffdf69');
    }
  }
}
