"use strict"
const $ = (id) => document.getElementById(id)
const canvas = $("handles"),
  ctx = canvas.getContext("2d")
const names = { gold: "丹鲤", pearl: "银鲤" }
const colors = { gold: "#ffbd6a", pearl: "#acfdff" }
const historyStack = [],
  fields = []
let meta,
  options = {},
  frame = 260,
  timer,
  sequence = 0,
  drag,
  ready = false,
  active = null,
  original = false
let beforeCache = null,
  settingPrior = null,
  queued = null,
  working = false
const copy = (x) => JSON.parse(JSON.stringify(x))
const clamp = (v, min, max) => Math.max(min, Math.min(max, v))
function message(text, error = false) {
  $("state").textContent = text
  $("state").classList.toggle("error", error)
}
async function send(which, body) {
  const response = await fetch("/api/" + which, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Studio": "1" },
    body: JSON.stringify(body),
  })
  if (!response.ok) {
    const info = await response.json().catch(() => ({ error: "请重新打开本地画室" }))
    throw new Error(info.error)
  }
  return which === "archive" ? response.blob() : response.json()
}
function download(blob, name) {
  const link = document.createElement("a")
  link.href = URL.createObjectURL(blob)
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 5000)
}
function state() {
  $("undo").disabled = !historyStack.length
  $("export").disabled = !ready || original
  $("before").disabled = !ready
  $("rehearse").disabled = !ready || original
  $("tryClip").disabled = !ready || original || !meta.engine
  $("tryClip").title = meta.engine ? "按当前指令重画一小段" : "请先安装 FFmpeg 和 ffprobe"
  $("before").textContent = original ? "看改动" : "看原稿"
  $("before").classList.toggle("active", original)
  $("frame").textContent = String(frame).padStart(4, "0")
  $("sec").textContent = (frame / meta.fps).toFixed(2) + " s"
  $("time").value = frame
  $("time").style.setProperty("--played", (100 * frame) / (meta.count - 1) + "%")
}
function showPending() {
  ready = false
  original = false
  drag = null
  $("picture").className = "busy"
  $("stats").textContent = ""
  message("正在重画第 " + frame + " 帧…")
  state()
}
function guide() {
  ctx.setTransform(1.5, 0, 0, 1.5, 0, 0)
  ctx.clearRect(0, 0, 1280, 720)
  if (!active || original || !$("bones").checked) return
  for (const [id, b] of Object.entries(active.rig)) {
    const [x, y] = b.pin
    ctx.beginPath()
    b.axis.forEach(([u, v], i) => (i ? ctx.lineTo(u, v) : ctx.moveTo(u, v)))
    ctx.lineWidth = 4
    ctx.strokeStyle = "#0d192bbf"
    ctx.stroke()
    ctx.lineWidth = 1.5
    ctx.strokeStyle = colors[id]
    ctx.stroke()
    ctx.beginPath()
    ctx.arc(x, y, 14, 0, 2 * Math.PI)
    ctx.fillStyle = "#0f1b27"
    ctx.fill()
    ctx.lineWidth = 2.5
    ctx.stroke()
    ctx.beginPath()
    ctx.moveTo(x - 6, y)
    ctx.lineTo(x + 6, y)
    ctx.moveTo(x, y - 6)
    ctx.lineTo(x, y + 6)
    ctx.stroke()
  }
  if (drag) {
    const [x, y] = drag.start,
      [u, v] = drag.end
    ctx.beginPath()
    ctx.moveTo(x, y)
    ctx.lineTo(u, v)
    ctx.strokeStyle = "#ffe441"
    ctx.lineWidth = 3
    ctx.stroke()
    ctx.beginPath()
    ctx.arc(u, v, 12, 0, Math.PI * 2)
    ctx.fillStyle = "#ffe441"
    ctx.fill()
  }
}
function display(result) {
  active = result
  guide()
  if (!result.image) {
    message("骨架预览 · 松开滑块后重新落笔")
    return
  }
  $("paint").src = result.image
  $("picture").className = ""
  ready = true
  state()
  const g = Object.values(result.geometry)
  const edge = Math.min(...g.map((r) => r.edge))
  const turn = Math.max(...g.map((r) => r.turn))
  let warning = ""
  if (edge < 20) warning = "留意画边"
  if (turn > 65) warning = "留意尾鳍转折"
  if (g.some((r) => r.inner_factor <= 0)) warning = "鳍面可能折叠"
  message(warning || "本帧已重画 · " + result.strokes + " 笔", !!warning)
  $("stats").textContent =
    "改动 " +
    result.delta.changed +
    " 笔　控制点距边 " +
    edge.toFixed(1) +
    " px　尾鳍转折 " +
    turn.toFixed(1) +
    "°"
}
async function drain() {
  if (working) return
  working = true
  try {
    while (queued) {
      const task = queued
      queued = null
      try {
        const result = await send(task.which, task.body)
        if (task.id === sequence) display(result)
      } catch (e) {
        if (task.id !== sequence) continue
        $("picture").className = "invalid"
        message("无法重画 · " + e.message, true)
        $("stats").textContent = "请撤销或减小改动"
      }
    }
  } finally {
    working = false
  }
}
function request(which = "paint", ms = 0) {
  const id = ++sequence
  clearTimeout(timer)
  queued = null
  showPending()
  timer = setTimeout(() => {
    queued = { id, which, body: { frame, options: copy(options) } }
    drain()
  }, ms)
}
function seek(index, preview = false) {
  frame = clamp(index, 0, meta.count - 1)
  request(preview ? "rig" : "paint", preview ? 45 : 0)
}
function remember(previous = options) {
  historyStack.push(copy(previous))
  if (historyStack.length > 32) historyStack.shift()
  state()
}
function setChanges(changes, index = frame) {
  remember()
  options = copy(changes)
  updateInputs()
  seek(index)
}
function updateInputs() {
  for (const { input, out, key, group, format } of fields) {
    const v = options[group]?.[key] ?? meta.values[group][key]
    input.value = v
    input.classList.toggle("changed", v !== meta.values[group][key])
    out.textContent = format(v)
  }
  $("cues").replaceChildren()
  $("marks").replaceChildren()
  ;(options.cues || []).forEach((c, index) => {
    const row = document.createElement("div")
    const tag = document.createElement("button")
    tag.className = c.fish
    tag.textContent = names[c.fish] + "　" + c.frame + " 帧　(" + c.dx + ", " + c.dy + ")"
    tag.onclick = () => seek(c.frame)
    const drop = document.createElement("button")
    drop.textContent = "×"
    drop.title = "删除该转向"
    drop.onclick = () => {
      const changes = copy(options)
      changes.cues.splice(index, 1)
      setChanges(changes)
    }
    row.append(tag, drop)
    $("cues").append(row)
    const tick = document.createElement("span")
    tick.className = c.fish
    tick.style.left = (100 * c.frame) / (meta.count - 1) + "%"
    $("marks").append(tick)
  })
}
function controls() {
  const titles = { motion: "游动", light: "光照", water: "水面" }
  for (const [group, settings] of Object.entries(meta.controls)) {
    const block = document.createElement("section")
    const title = document.createElement("h2")
    title.textContent = titles[group]
    block.append(title)
    for (const [key, [lo, hi, label, step]] of Object.entries(settings)) {
      const row = document.createElement("label"),
        input = document.createElement("input"),
        out = document.createElement("output")
      input.id = key
      input.type = "range"
      input.min = lo
      input.max = hi
      input.step = step
      input.setAttribute("aria-label", label)
      const format = (n) => (step === 1 ? n + "°" : n.toFixed(2))
      fields.push({ input, out, key, group, format })
      input.oninput = () => {
        if (settingPrior === null) settingPrior = copy(options)
        const value = Number(input.value)
        options[group] ??= {}
        options[group][key] = value
        out.textContent = format(value)
        input.classList.toggle("changed", value !== meta.values[group][key])
        request("rig", 55)
      }
      input.onchange = () => {
        if (settingPrior) remember(settingPrior)
        settingPrior = null
        request()
      }
      row.append(label, input, out)
      block.append(row)
    }
    $("fields").append(block)
  }
}
function point(e) {
  const rect = canvas.getBoundingClientRect()
  return [((e.clientX - rect.left) * 1280) / rect.width, ((e.clientY - rect.top) * 720) / rect.height]
}
function hit(p) {
  if (!ready || !active || original || !$("bones").checked) return null
  return Object.keys(active.rig).find((id) => {
    const [x, y] = active.rig[id].pin
    return Math.hypot(p[0] - x, p[1] - y) <= Math.max(28, (22 * 1280) / canvas.clientWidth)
  })
}
canvas.onpointerdown = (e) => {
  const p = point(e),
    fish = hit(p)
  if (!fish || drag) return
  canvas.setPointerCapture(e.pointerId)
  const start = active.rig[fish].pin
  drag = { fish, pointer: e.pointerId, from: p, start, end: start }
  $("picture").classList.add("grab")
}
canvas.onpointermove = (e) => {
  const p = point(e)
  if (!drag) {
    canvas.style.cursor = hit(p) ? "grab" : "default"
    return
  }
  if (e.pointerId !== drag.pointer) return
  drag.end = drag.start.map((s, i) => s + clamp(p[i] - drag.from[i], -90, 90))
  guide()
}
canvas.onpointercancel = () => {
  drag = null
  $("picture").classList.remove("grab")
  guide()
}
canvas.onpointerup = (e) => {
  if (!drag || e.pointerId !== drag.pointer) return
  const { fish, start, end } = drag
  canvas.onpointercancel()
  const move = end.map((v, i) => Math.round(v - start[i]))
  if (!move[0] && !move[1]) return
  const changes = copy(options)
  changes.cues ??= []
  const idx = changes.cues.findIndex((c) => c.fish === fish && c.frame === frame)
  if (changes.cues.length >= 12 && idx < 0) {
    message("已设 12 次转向，请先移除一个。", true)
    return
  }
  const cue = idx >= 0 ? changes.cues[idx] : { frame, fish, dx: 0, dy: 0, width: 1.5 }
  cue.dx = clamp(cue.dx + move[0], -90, 90)
  cue.dy = clamp(cue.dy + move[1], -90, 90)
  if (idx < 0) changes.cues.push(cue)
  setChanges(changes)
}
$("bones").onchange = guide
$("time").oninput = (e) => seek(Number(e.target.value), true)
$("time").onchange = (e) => seek(Number(e.target.value))
$("next").onclick = () => seek(frame + 1)
$("prev").onclick = () => seek(frame - 1)
$("reset").onclick = () => setChanges({})
$("example").onclick = () => setChanges(meta.example, meta.example.cues[0].frame)
$("undo").onclick = () => {
  if (!historyStack.length) return
  options = historyStack.pop()
  updateInputs()
  request()
}
$("before").onclick = async () => {
  if (!active || !ready) return
  const id = sequence
  if (original) {
    original = false
    display(active)
    return
  }
  try {
    if (!beforeCache || beforeCache.frame !== frame) {
      message("正在重画原稿…")
      const info = await send("before", { frame, options: {} })
      if (id !== sequence) return
      beforeCache = { frame, image: info.image }
    }
    original = true
    $("paint").src = beforeCache.image
    message("同一帧的原稿")
    $("stats").textContent = ""
    guide()
    state()
  } catch (e) {
    if (id === sequence) message(e.message, true)
  }
}
$("saveChanges").onclick = () =>
  download(new Blob([JSON.stringify(options, null, 2)], { type: "application/json" }), "changes.json")
$("load").onclick = () => $("choose").click()
$("choose").onchange = async () => {
  const file = $("choose").files[0]
  if (!file) return
  try {
    if (file.size > 16000) throw new Error("指令文件过大")
    const changes = JSON.parse(await file.text())
    await send("rig", { frame, options: changes })
    setChanges(changes, changes.cues?.[0]?.frame ?? frame)
  } catch (e) {
    message("无法载入 · " + e.message, true)
  } finally {
    $("choose").value = ""
  }
}
$("export").onclick = async () => {
  const index = frame
  $("export").disabled = true
  try {
    const result = await send("archive", { frame, options })
    download(result, "洄-" + String(index).padStart(4, "0") + ".zip")
  } catch (e) {
    message(e.message, true)
  } finally {
    state()
  }
}
window.addEventListener("keydown", (e) => {
  if (!meta || $("model").open || $("clip").open || e.target.tagName === "INPUT") return
  if ((e.ctrlKey || e.metaKey) && e.key === "z") {
    e.preventDefault()
    $("undo").click()
    return
  }
  if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
    e.preventDefault()
    seek(frame + (e.key === "ArrowRight" ? 1 : -1) * (e.shiftKey ? 10 : 1))
  }
})
$("rehearse").onclick = async () => {
  const ticket = sequence
  const panel = $("model")
  $("rehearse").disabled = true
  message("正在求解整圈骨架…")
  try {
    const model = await send("model", { frame, options })
    if (ticket !== sequence) return
    panel.showModal()
    new Rehearsal(panel, model, frame, (i, light) => {
      panel.close()
      panel.replaceChildren()
      if (light === null) seek(i)
      else {
        const changes = copy(options)
        changes.light ??= {}
        changes.light.azimuth = light
        setChanges(changes, i)
      }
    })
  } catch (e) {
    if (panel.open) panel.close()
    message("预演失败 · " + e.message, true)
  } finally {
    state()
  }
}
async function streamClip(signal, receive) {
  const response = await fetch("/api/take", {
    method: "POST",
    signal,
    headers: { "Content-Type": "application/json", "X-Studio": "1" },
    body: JSON.stringify({ frame, options }),
  })
  if (!response.ok) throw new Error((await response.json()).error)
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let text = "",
    complete = false
  for (;;) {
    const packet = await reader.read()
    if (packet.done) break
    const lines = (text + decoder.decode(packet.value, { stream: true })).split("\n")
    text = lines.pop()
    for (const line of lines) {
      if (signal.aborted) return
      const data = JSON.parse(line)
      if (data.error) throw new Error(data.error)
      if (data.video) complete = true
      receive(data)
    }
  }
  if (!complete || text) throw new Error("试播文件传输中断")
}
const clip = $("clip"),
  video = $("takeVideo")
$("endClip").onclick = () => clip.close()
$("tryClip").onclick = async () => {
  const cancel = new AbortController()
  const anchor = frame
  let fps, url
  $("endClip").textContent = "取消"
  $("clipLabel").textContent = "源帧 " + anchor
  $("takeProgress").value = 0
  $("takeNote").textContent = "正在准备画笔…"
  $("preparing").hidden = false
  video.hidden = $("takeControls").hidden = true
  clip.onclose = () => {
    cancel.abort()
    video.pause()
    video.onerror = null
    video.removeAttribute("src")
    video.load()
    if (url) URL.revokeObjectURL(url)
    $("getClip").onclick = null
    video.ontimeupdate = null
  }
  clip.showModal()
  const jump = (i) => {
    clip.close()
    seek(i)
  }
  try {
    await streamClip(cancel.signal, (data) => {
      if (data.count) {
        fps = data.fps
        $("takeProgress").max = data.count
        $("clipLabel").textContent = data.engine + "　/　720p　" + fps + " FPS"
      }
      if (data.done !== undefined) {
        $("takeProgress").value = data.done
        $("takeNote").textContent = "按当前指令逐帧重画　" + data.done + " / " + $("takeProgress").max
      }
      if (!data.video) return
      const { indices, edge, turn } = data
      const bytes = Uint8Array.from(atob(data.video), (c) => c.charCodeAt(0))
      const blob = new Blob([bytes], { type: "video/mp4" })
      url = URL.createObjectURL(blob)
      $("preparing").hidden = true
      $("endClip").textContent = "关闭"
      video.hidden = $("takeControls").hidden = false
      $("backToPaint").disabled = false
      video.onerror = () => {
        video.hidden = true
        $("preparing").hidden = false
        $("backToPaint").disabled = true
        $("takeNote").textContent = "浏览器无法播放，可点「保存 MP4」在本机查看。"
      }
      video.src = url
      $("atEdge").textContent = "距边最近 " + edge[0].toFixed(1) + " px"
      $("atTurn").textContent = "最大转折 " + turn[0].toFixed(1) + "°"
      $("atEdge").onclick = () => jump(edge[1])
      $("atTurn").onclick = () => jump(turn[1])
      $("getClip").onclick = () => download(blob, "洄-试播-" + anchor + ".mp4")
      const position = () =>
        indices[clamp(Math.floor(video.currentTime * fps + 0.00001), 0, indices.length - 1)]
      $("backToPaint").onclick = () => jump(position())
      video.ontimeupdate = () => {
        $("backToPaint").textContent = "回到第 " + position() + " 帧"
      }
      video.ontimeupdate()
      video.play().catch(() => {})
    })
  } catch (e) {
    if (cancel.signal.aborted) return
    $("takeNote").textContent = "试播失败 · " + e.message
    $("endClip").textContent = "关闭"
  }
}
async function init() {
  meta = await (await fetch("/api/start")).json()
  $("time").max = meta.count - 1
  controls()
  updateInputs()
  request()
}
init().catch((e) => message("启动失败 · " + e.message, true))
