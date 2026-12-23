"use strict"
const $ = (id) => document.getElementById(id)
const data = JSON.parse($("record").textContent)
$("record").remove()
const { rig, stats, edit, frames } = data
const app = $("app"),
  movie = $("movie"),
  pair = $("pair"),
  slide = $("split")
const overlay = $("overlay").getContext("2d"),
  compare = $("compare").getContext("2d")
const fps = stats.fps,
  W = 1280,
  H = 720
const source = new Map(),
  images = new Map()
const figures = { gold: "#ffd077", pearl: "#99f8ff" }
const trials = {
  tail: ["原来的尾鳍", "限制弯曲后", "同一条路线，看银鲤尾尖收笔处的小钩。", [989, 365, 3]],
  light: ["固有色", "双光源", "鱼身姿势相同，比较鳞光、眼神光与投影。", [938, 444, 2.3]],
  wake: ["关闭游痕", "鱼与水联动", "只关掉鱼激起的波纹，保留风浪。", [464, 499, 2.6]],
  bend: ["未折射", "按水深折射", "两次落笔的颜色相同，比较光线弯折造成的位置变化。", [680, 531, 4.2]],
}
let mode = "art",
  fish = "gold",
  frame = 0,
  test = "tail",
  zoom = true,
  current = movie
let lastMovie = 0,
  lastEdit = 260,
  ticket = 0,
  wasPlaying = false,
  fullWasPlaying = false
const portrait = matchMedia("(max-aspect-ratio:3/4) and (min-height:590px)")
const inset = $("inset").getContext("2d")
const pressed = (key, value) =>
  document.querySelectorAll("[data-" + key + "]").forEach((b) => {
    b.setAttribute("aria-pressed", String(b.dataset[key] === value))
  })

function url(name, type) {
  if (!source.has(name)) {
    const tag = $("asset-" + name),
      s = tag.textContent
    let buf
    if (Uint8Array.fromBase64) buf = Uint8Array.fromBase64(s)
    else {
      const raw = atob(s)
      buf = new Uint8Array(raw.length)
      for (let i = 0; i < raw.length; i++) buf[i] = raw.charCodeAt(i)
    }
    source.set(name, URL.createObjectURL(new Blob([buf], { type })))
    tag.remove()
  }
  return source.get(name)
}
function download(href, name) {
  const a = document.createElement("a")
  a.href = href
  a.download = name
  a.click()
}
function saveData(obj, name) {
  const u = URL.createObjectURL(new Blob([JSON.stringify(obj, null, 2)], { type: "application/json" }))
  download(u, name)
  setTimeout(() => URL.revokeObjectURL(u), 5000)
}
function path(ctx, coords) {
  ctx.beginPath()
  coords.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)))
}
function line(points, color, width = 1.6) {
  path(overlay, points)
  overlay.lineJoin = "round"
  overlay.lineCap = "round"
  overlay.lineWidth = width + 2.1
  overlay.strokeStyle = "#02111c99"
  overlay.stroke()
  overlay.lineWidth = width
  overlay.strokeStyle = color
  overlay.stroke()
}
function dot([x, y], r, color) {
  overlay.beginPath()
  overlay.arc(x, y, r, 0, Math.PI * 2)
  overlay.fillStyle = "#071821"
  overlay.fill()
  overlay.strokeStyle = color
  overlay.lineWidth = 1.6
  overlay.stroke()
}
function drawRig(r) {
  Object.entries(r).forEach(([id, b]) => {
    const color = figures[id]
    overlay.globalAlpha = id === fish ? 1 : 0.58
    b.rays.forEach((ray) => line(ray, color, 1))
    line(b.axis, "#fffde5", 1.9)
    b.axis.forEach((p, i) => {
      if (i % 3 === 0) dot(p, 2.7, color)
    })
    b.hinges.forEach((p) => dot(p, 4.7, "#fafafa"))
    dot(b.pin, 8, color)
    dot(b.pin, 2.5, "#fff")
  })
  overlay.globalAlpha = 1
  const { points, ink } = r[fish].selected
  line(points, "#ffe441", 2.8)
  points.forEach(([x, y, p]) => dot([x, y], 2 + p * 6, "#ffe441"))
  $("brush").textContent = r[fish].selected.id
  const polygon = points
    .map((p, i) => [(i * 84) / (points.length - 1) + 1, 23 - 22 * p[2]].join(","))
    .join(" ")
  $("pressure").innerHTML =
    '<polygon points="1,23 ' +
    polygon +
    ' 85,23" fill="' +
    ink +
    '" opacity=".33"/>' +
    '<polyline points="' +
    polygon +
    '" fill="none" stroke="#ffe441" stroke-width="1.5"/>'
  $("rigText").textContent = "白线是脊线。黄线连接选中一笔的控制点，圆点大小代表笔压。"
}
function drawWater(r) {
  for (const [id, b] of Object.entries(r)) {
    const color = figures[id]
    for (const [x, y, radius, height] of b.fronts) {
      overlay.setLineDash([6, 5])
      overlay.beginPath()
      overlay.arc(x, y, radius, 0, Math.PI * 2)
      overlay.globalAlpha = 0.48 + height * 0.7
      overlay.lineWidth = 1.45
      overlay.strokeStyle = color
      overlay.stroke()
      overlay.setLineDash([])
      dot([x, y], 3, color)
    }
    overlay.globalAlpha = 1
  }
  $("depth").textContent = "最大折射位移 " + frames[frame][1].toFixed(2) + " px"
}
function detail() {
  if (!portrait.matches) return
  const photo = mode === "tests",
    dual = photo || mode === "edit"
  if (photo ? !images.has(test) : current.readyState < 2) return
  const r = rig[frame][fish]
  const label = fish === "gold" ? "丹鲤" : "银鲤"
  const [cx, cy, k] = photo
    ? zoom
      ? [640, 360, 1]
      : trials[test][3]
    : mode === "rig"
      ? [...r.selected.points[Math.floor(r.selected.points.length / 2)].slice(0, 2), 2.45]
      : mode === "water"
        ? [...r.fronts[3].slice(0, 2), 2.45]
        : [...r.pin, 2.3]
  const w = W / k,
    h = H / k
  const x = Math.min(W - w, Math.max(0, cx - w / 2)),
    y = Math.min(H - h, Math.max(0, cy - h / 2))
  const cut = Number(slide.value) / 100
  inset.setTransform(0.75, 0, 0, 0.75, 0, 0)
  if (dual) {
    for (let side = 0; side < 2; side++) {
      const src = photo ? images.get(test)[side] : pair
      const start = side ? cut : 0,
        span = side ? 1 - cut : cut
      if (span > 0)
        inset.drawImage(
          src,
          (photo ? 0 : W * side) + x + w * start,
          y,
          w * span,
          h,
          start * W,
          0,
          W * span,
          H,
        )
    }
    inset.fillStyle = "#ffe441"
    inset.fillRect(cut * W - 1.5, 0, 3, H)
  } else {
    inset.drawImage(movie, x * 1.5, y * 1.5, w * 1.5, h * 1.5, 0, 0, W, H)
    if (!$("overlay").hidden) inset.drawImage($("overlay"), x * 1.5, y * 1.5, w * 1.5, h * 1.5, 0, 0, W, H)
  }
  $("insetLabel").textContent = photo
    ? zoom
      ? "全画对照"
      : "局部对照"
    : (mode === "rig" ? "尾鳍" : mode === "water" ? "波前" : "鱼头") + "追踪 · " + label
  $("insetToggle").hidden = photo
  $("insetToggle").textContent = fish === "gold" ? "换到银鲤 ⇆" : "换到丹鲤 ⇆"
}
function drawComparison() {
  const cut = Number(slide.value) / 100
  $("slider").style.setProperty("--split", cut * 100 + "%")
  $("leftTag").hidden = cut < 0.13
  $("rightTag").hidden = cut > 0.87
  const photo = mode === "tests"
  if ((photo && !images.has(test)) || (!photo && pair.readyState < 2)) return
  const [cx, cy, k] = photo && zoom ? trials[test][3] : [640, 360, 1]
  const w = W / k,
    h = H / k
  const x = Math.min(W - w, Math.max(0, cx - w / 2)),
    y = Math.min(H - h, Math.max(0, cy - h / 2))
  // Both halves were painted and captured independently. This crops the
  // paired frames for presentation, never as inputs to the brush renderer.
  for (let side = 0; side < 2; side++) {
    const src = photo ? images.get(test)[side] : pair
    const start = side ? cut : 0,
      span = side ? 1 - cut : cut
    if (span <= 0) continue
    compare.drawImage(
      src,
      (photo ? 0 : W * side) + x + w * start,
      y,
      w * span,
      h,
      W * start,
      0,
      W * span,
      H,
    )
  }
  detail()
}
function draw() {
  if (mode === "edit" || mode === "tests") {
    drawComparison()
    if (mode === "tests") return
    const change = edit.frames[frame - edit.start]
    const offset = Math.hypot(...change.gold.pull)
    $("editCount").textContent =
      "鱼头 " +
      offset.toFixed(1) +
      " px　尾鳍 " +
      change.gold.tail_px.toFixed(1) +
      " px　" +
      change.changed +
      " 笔变化　" +
      change.above_8.toLocaleString("zh-CN") +
      " px 超过 8 级"
    pressed("jump", String(frame))
    return
  }
  if (mode === "rig" || mode === "water") {
    overlay.setTransform(1.5, 0, 0, 1.5, 0, 0)
    overlay.clearRect(0, 0, W, H)
    if (mode === "rig") drawRig(rig[frame])
    else drawWater(rig[frame])
  }
  detail()
}
function limits() {
  return mode === "edit" ? [edit.start, edit.stop_exclusive - 1] : [0, stats.frames - 1]
}
function display(at) {
  const [min, max] = limits()
  frame = Math.max(min, Math.min(max, at))
  $("frame").textContent = String(frame).padStart(4, "0")
  $("time").value = frame
  $("time").style.setProperty("--played", (100 * (frame - min)) / (max - min) + "%")
  $("time").setAttribute("aria-valuetext", "第 " + frame + " 帧")
  if (mode === "edit") lastEdit = frame
  else lastMovie = frame
  draw()
}
function showError() {
  $("loading").hidden = false
  $("loading").textContent = "浏览器未能解码视频，请用支持 H.264 的浏览器打开。"
}
function showPlay() {
  $("symbol").setAttribute("d", current.paused ? "M5 3 17 10 5 17Z" : "M4 4h4v12H4zm8 0h4v12h-4z")
}
function go(to, hold = true) {
  if (mode === "tests") return
  const [min, max] = limits()
  if (hold) current.pause()
  const target = Math.max(min, Math.min(max, to))
  current.currentTime = (target - min + 0.12) / fps
  display(target)
  showPlay()
}
function play() {
  if (mode === "tests") return
  if (current.ended || (mode === "edit" && frame === edit.stop_exclusive - 1)) go(limits()[0])
  current.play().catch((e) => {
    if (e.name === "NotSupportedError") showError()
  })
}
function toggle() {
  if (current.paused) play()
  else current.pause()
}
function watch(video, lo) {
  function tick(now, meta) {
    if (current === video && !video.paused && !video.seeking && mode !== "tests" && video.readyState >= 2) {
      const t = meta ? meta.mediaTime : video.currentTime
      display(lo + Math.floor(t * fps + 0.002))
      $("loading").hidden = true
    }
    if (video.requestVideoFrameCallback) video.requestVideoFrameCallback(tick)
    else window.requestAnimationFrame(tick)
  }
  tick()
  video.addEventListener("error", showError)
  for (const action of ["loadeddata", "seeked", "pause", "play", "ended"]) {
    video.addEventListener(action, () => {
      if (current !== video || mode === "tests") return
      if (video.readyState >= 2 && !video.seeking) {
        if (action === "seeked" || action === "ended" || action === "loadeddata")
          display(lo + Math.floor(video.currentTime * fps + 0.002))
        $("loading").hidden = true
        draw()
      }
      showPlay()
    })
  }
}
function resetCut(n = 50) {
  slide.value = n
  drawComparison()
}
async function inspect(name) {
  const token = ++ticket
  test = name
  zoom = true
  const [a, b, note] = trials[test]
  const info = data.tests[test]
  pressed("test", name)
  $("leftTag").textContent = a
  $("rightTag").textContent = b
  $("testText").textContent = "第 " + info.frame + " 帧　" + note
  $("zoom").textContent = "看全图"
  if (!images.has(name)) {
    $("loading").hidden = false
    const pair = await Promise.all(
      ["a", "b"].map(async (s) => {
        const img = new Image()
        img.src = url(name + s, "image/png")
        await img.decode()
        return img
      }),
    )
    images.set(name, pair)
  }
  if (ticket === token && mode === "tests") {
    $("loading").hidden = true
    resetCut()
  }
}
function changeMode(next) {
  if (mode === next) return
  const inMovie = ["art", "rig", "water"].includes(mode),
    newMovie = ["art", "rig", "water"].includes(next)
  if (inMovie && !newMovie) fullWasPlaying = !movie.paused
  if (!(inMovie && newMovie)) current.pause()
  mode = next
  app.dataset.mode = mode
  pressed("tab", mode)
  document.querySelectorAll(".mode").forEach((node) => (node.hidden = node.id !== mode + "Note"))
  movie.hidden = !newMovie
  $("overlay").hidden = !(mode === "rig" || mode === "water")
  $("compare").hidden = $("slider").hidden = newMovie
  if (mode === "tests") {
    inspect(test)
    return
  }
  current = newMovie ? movie : pair
  current.playbackRate = Number($("speed").value)
  const [lo, hi] = limits()
  $("time").min = lo
  $("time").max = hi
  $("length").textContent = ((hi - lo + 1) / fps).toFixed(1) + " s"
  if (mode === "edit") {
    fish = "gold"
    pressed("fish", fish)
    $("leftTag").textContent = "原路线"
    $("rightTag").textContent = "移动一次鱼头"
    if (!pair.src) pair.src = url("pair", "video/mp4")
    $("loading").hidden = pair.readyState >= 2
    resetCut()
    if (pair.readyState < 1)
      pair.addEventListener(
        "loadedmetadata",
        () => {
          if (mode === "edit") go(lastEdit)
        },
        { once: true },
      )
    else go(lastEdit)
    display(lastEdit)
  } else {
    $("loading").hidden = movie.readyState >= 2
    display(lastMovie)
    if (!inMovie && fullWasPlaying) play()
  }
  showPlay()
}
function report() {
  const s = stats.summary
  const worst = data.parity?.max ?? Math.max(...stats.cpu.map((x) => x.max))
  const checked = data.parity?.frames ?? stats.cpu.length
  $("report").innerHTML = [
    "<b>一圈 " +
      stats.seconds +
      " 秒，共 " +
      stats.frames +
      " 帧。</b> 每帧保留 471 笔原稿，增加 48 笔游痕。" +
      s.unique_scores +
      " 份画稿和 " +
      s.unique_images +
      " 张编码前的画面均有不同的校验值。",
    "全片记录了 <strong>" +
      s.dabs.toLocaleString("zh-CN") +
      "</strong> 次笔尖落印。" +
      checked +
      " 帧在 1280 × 720 下由 CPU 与 GPU 分别执行，单通道最大差值为 " +
      worst +
      " 级。4K 在栅格化前将每个落印的位置与半径放大三倍。",
    data.reverse
      ? "另起进程倒序重画 " + data.reverse.frames + " 帧，画稿、落印与编码前的 4K 像素逐帧一致。"
      : "",
    "把鱼身、鳍和投影都算进去，笔迹距画边至少 " +
      Math.floor(s.ink_edge.value) +
      " px，两条鱼至少相隔 " +
      Math.floor(s.ink_separation.value) +
      " px。坐标单位均为 1280 × 720 画布像素。",
    "<b>只改一次。</b> 第 260 帧把丹鲤头部向左移 32、向下移 20 px。两版独立重画。改动画稿出现在第 " +
      edit.changed[0] +
      " 至 " +
      edit.changed[1] +
      " 帧。银鲤整段脊线保持不动。",
    "「超过 8 级」按压缩前的 720p 画面统计。任意 RGB 通道差值大于 8 的像素只计一次。滑动分界线对照前后，空格播放，方向键逐帧。",
  ]
    .filter(Boolean)
    .map((s) => "<p>" + s + "</p>")
    .join("")
}
let stageModel = null
$("spatial").onclick = () => {
  current.pause()
  const start = mode === "tests" ? data.tests[test].frame : frame
  if (!stageModel) {
    stageModel = JSON.parse($("volumeRecord").textContent)
    $("volumeRecord").remove()
  }
  const panel = $("model")
  panel.showModal()
  new Rehearsal(
    panel,
    stageModel,
    start,
    (index) => {
      panel.close()
      panel.replaceChildren()
      fullWasPlaying = false
      changeMode("art")
      go(index)
    },
    false,
  )
}
document.querySelectorAll("[data-tab]").forEach((b) => (b.onclick = () => changeMode(b.dataset.tab)))
document.querySelectorAll("[data-jump]").forEach(
  (b) =>
    (b.onclick = () => {
      go(Number(b.dataset.jump))
      resetCut()
    }),
)
document.querySelectorAll("[data-fish]").forEach(
  (b) =>
    (b.onclick = () => {
      fish = b.dataset.fish
      pressed("fish", fish)
      draw()
    }),
)
document.querySelectorAll("[data-test]").forEach((b) => (b.onclick = () => inspect(b.dataset.test)))
$("zoom").onclick = () => {
  zoom = !zoom
  $("zoom").textContent = zoom ? "看全图" : "看局部"
  draw()
}
$("insetToggle").onclick = () => {
  fish = fish === "gold" ? "pearl" : "gold"
  pressed("fish", fish)
  draw()
}
portrait.addEventListener("change", draw)
$("recipe").onclick = () => saveData(edit.options, "direction.json")
$("json").onclick = () =>
  saveData(
    { movie: stats, edits: edit, checks: data.tests, reverse: data.reverse, parity: data.parity },
    "pond-verification.json",
  )
$("save").onclick = () => download(movie.src, "洄-月下双游-1080p.mp4")
$("audit").onclick = () => {
  wasPlaying = !current.paused
  current.pause()
  report()
  $("recordPanel").showModal()
}
$("close").onclick = () => $("recordPanel").close()
$("recordPanel").onclose = () => {
  if (wasPlaying) play()
}
$("play").onclick = movie.onclick = toggle
$("prev").onclick = () => go(frame - 1)
$("next").onclick = () => go(frame + 1)
$("time").oninput = (e) => go(Number(e.target.value))
$("speed").onchange = (e) => (current.playbackRate = Number(e.target.value))
slide.oninput = drawComparison
$("expand").onclick = async () => {
  if (document.fullscreenElement) await document.exitFullscreen()
  else if (app.requestFullscreen) await app.requestFullscreen()
  else if (movie.webkitEnterFullscreen && !movie.hidden) movie.webkitEnterFullscreen()
}
window.addEventListener("keydown", (e) => {
  if (
    $("recordPanel").open ||
    $("model").open ||
    e.target.tagName === "SELECT" ||
    e.metaKey ||
    e.ctrlKey ||
    e.altKey
  )
    return
  if (e.key === " " && mode !== "tests") {
    e.preventDefault()
    toggle()
  }
  if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
    e.preventDefault()
    const d = e.key === "ArrowLeft" ? -1 : 1
    if (e.target === slide || mode === "tests") {
      slide.value = Number(slide.value) + d * 2
      drawComparison()
    } else go(frame + d * (e.shiftKey ? 10 : 1))
  }
})
movie.muted = pair.muted = true
watch(movie, 0)
watch(pair, edit.start)
movie.src = url("full", "video/mp4")
display(0)
if (!matchMedia("(prefers-reduced-motion: reduce)").matches) play()
