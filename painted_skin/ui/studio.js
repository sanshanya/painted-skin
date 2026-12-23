"use strict";
const $ = (id) => document.getElementById(id);
const all = (selector) => document.querySelectorAll(selector);
const pad = (n) => String(n).padStart(2, "0");
const paths = {
  nib: "M4 20 6 9 16 4l4 4-5 10z M4 20l6-6 M14 5l5 5 M12 12a1.5 1.5 0 1 0 0 .1",
  history: "M3 11a9 9 0 1 1 2 7 M3 5v6h6 M12 7v6l4 2",
  split: "M9 4H3v16h6M15 4h6v16h-6 M12 2v20",
  moon: "M21 14a9 9 0 1 1-11-11 8 8 0 0 0 11 11Z",
  sun: "M17 12a5 5 0 1 0 0 .1 M12 1v2m0 18v2M1 12h2m18 0h2M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2",
  save: "M4 3h13l4 4v14H3V3z M7 3v6h9V3M7 21v-7h10v7",
  folder: "M3 6h7l2 2h9v12H3z M3 11h18",
  down: "m5 9 7 7 7-7",
  undo: "M4 10h11a5 5 0 0 1 0 10H9M9 5l-5 5 5 5",
  redo: "M20 10H9a5 5 0 0 0 0 10h6 M15 5l5 5-5 5",
  pen: "m4 16 13-13 4 4L8 20l-5 1z M14 6l4 4",
  hand: "M6 13V6a1.7 1.7 0 0 1 3.4 0v5-7a1.7 1.7 0 0 1 3.4 0v7-6a1.7 1.7 0 0 1 3.4 0v6-3a1.7 1.7 0 0 1 3.4 0v7a7 7 0 0 1-12 5L2 13q0-3 4 0z",
  pick: "m13 8-9 9v3h3l9-9 M11 6l7 7 M14 8l5-5 2 2-5 5",
  plus: "M5 12h14 M12 5v14",
  minus: "M5 12h14",
  close: "M5 5l14 14M5 19 19 5",
  fit: "M3 9V4h5m8 0h5v5m0 6v5h-5m-8 0H3v-5 M8 9h8v6H8z",
  focus: "M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6",
  download: "M12 3v12m-5-5 5 5 5-5 M4 15v5h16v-5",
  restart: "M4 10a8 8 0 1 1 1 7 M4 4v6h6",
  play: "M6 4l13 8-13 8z",
  stop: "M6 6h12v12H6z",
  last: "M5 5l10 7-10 7z M19 5v14",
  image: "M3 4h18v16H3z M4 17l6-6 4 4 3-3 4 4 M16 8h.5",
  layers: "m2 8 10-5 10 5-10 5z M2 12l10 5 10-5M2 16l10 5 10-5",
  eye: "M2 12q10-15 20 0-10 15-20 0z M15 12a3 3 0 1 1 0-.1",
  off: "M2 12q10 14 20 0 M5 15l-2 3m9 1v3m7-7 2 3",
};
function icon(el, name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  svg.innerHTML =
    '<path fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round" d="' +
    paths[name] +
    '"/>';
  el.prepend(svg);
  if (el.title) el.setAttribute("aria-label", el.title);
}
for (const el of all("[data-icon]")) icon(el, el.dataset.icon);
function node(tag, parent, text, cls) {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (text != null) el.textContent = text;
  parent.append(el);
  return el;
}
function button(parent, cls, title, fn) {
  const el = node("button", parent, null, cls);
  el.type = "button";
  el.title = title;
  el.onclick = fn;
  return el;
}
function pressed(el, yes) {
  el.setAttribute("aria-pressed", String(yes));
}
let timer;
function message(s) {
  $("toast").textContent = s;
  $("toast").hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => ($("toast").hidden = true), 3600);
}
async function api(path, payload) {
  const r = await fetch(
    "/api/" + path,
    payload
      ? {
          method: "POST",
          headers: { "X-Studio": "1" },
          body: payload instanceof Blob ? payload : JSON.stringify(payload),
        }
      : {},
  );
  if (!r.ok) throw new Error((await r.json()).error || "请求失败");
  return path === "save" ? r.blob() : r.json();
}
let busy = false,
  pendingStage = "";
async function task(text, fn) {
  if (busy) {
    message("正在处理画稿，请稍候再试");
    return false;
  }
  busy = true;
  document.body.setAttribute("aria-busy", "true");
  $("busy").textContent = text;
  const wait = setTimeout(() => ($("busy").hidden = false), 160);
  try {
    await fn();
    return true;
  } catch (e) {
    message(e.message);
    return false;
  } finally {
    busy = false;
    document.body.removeAttribute("aria-busy");
    clearTimeout(wait);
    $("busy").hidden = true;
  }
}
let draft,
  frame,
  end,
  thumbs = [],
  layer,
  mode = "draw",
  tool = "pen",
  brush = "taper",
  saved,
  playing = false;
const past = [],
  future = [];
const current = () => draft.events[end - 1];
const stage = (e) => e.stage || "paint";
const isPen = (e) => e.op === "stroke";
const active = () => frame.layers.find((l) => l.id === layer);
const uid = () => crypto.randomUUID();
const names = {
  pencil: "铅笔",
  taper: "压感笔",
  flat: "平头笔",
  airbrush: "喷枪",
  eraser: "橡皮擦",
  blur: "模糊",
  smudge: "涂抹",
};
const defaults = {
  pencil: [5, 90, 85],
  taper: [18, 100, 85],
  flat: [48, 100, 92],
  airbrush: [80, 36, 20],
  eraser: [32, 100, 88],
  blur: [36, 78, 6],
  smudge: [32, 86, 10],
};
const params = structuredClone(defaults);
const mix = (b) => ["blur", "smudge"].includes(b);
const palette = [
  "#182837",
  "#244762",
  "#396985",
  "#5991AB",
  "#96B8BE",
  "#D8E1D6",
  "#843E37",
  "#C8553C",
  "#ED8155",
  "#F6AD60",
  "#FFD98A",
  "#FFF2C9",
  "#191918",
  "#514E53",
  "#827A7B",
  "#B5AE9F",
  "#E7DDD1",
  "#FFFFFF",
];
function setColor(c) {
  if (/^#[0-9a-f]{6}$/i.test(c)) $("color").value = c;
  const hex = $("color").value.toUpperCase();
  $("hex").value = hex;
  for (const el of $("palette").children) el.classList.toggle("active", el.title === hex);
  status();
}
function paintPalette() {
  $("palette").replaceChildren();
  for (const c of palette) {
    const b = button($("palette"), "", c, () => setColor(c));
    b.style.backgroundColor = c;
    b.setAttribute("aria-label", c);
  }
  setColor($("color").value);
}
$("color").oninput = (e) => setColor(e.target.value);
$("hex").onchange = (e) => setColor("#" + e.target.value.replace("#", ""));
$("addcolor").onclick = () => {
  const c = $("hex").value;
  if (!palette.includes(c)) {
    palette.unshift(c);
    palette.pop();
    paintPalette();
  }
};
function field(parent, title, value, min, max, unit, change, commit) {
  const label = node("label", parent, title, "field");
  const output = node("output", label);
  const input = node("input", label);
  input.type = "range";
  input.min = min;
  input.max = max;
  input.value = value;
  input.setAttribute("aria-label", title);
  const refresh = () => {
    output.textContent = input.value + unit;
    input.style.setProperty("--v", (100 * (input.value - min)) / (max - min) + "%");
  };
  refresh();
  input.oninput = () => {
    refresh();
    change?.(+input.value);
  };
  input.onchange = () => commit?.(+input.value);
}
function status() {
  $("footBrush").replaceChildren();
  node("i", $("footBrush")).style.background = $("color").value;
  node("b", $("footBrush"), names[brush] + "  " + params[brush][0] + " px");
  if (!draft) return;
  $("footLayer").textContent = layerName(layer);
  $("footCount").textContent = draft.events.slice(0, end).filter(isPen).length + " 笔";
}
function setBrush(b) {
  brush = b;
  setTool("pen");
  for (const btn of $("brushes").children) pressed(btn, btn.dataset.brush === b);
  const p = params[b],
    box = $("params"),
    m = mix(b);
  box.replaceChildren();
  field(
    box,
    "直径",
    p[0],
    m ? 2 : 1,
    m ? 200 : 300,
    " px",
    (v) => {
      p[0] = v;
      status();
    },
    () => {
      if (m) setBrush(b);
    },
  );
  field(box, m ? "强度" : "不透明度", p[1], 0, 100, "%", (v) => (p[1] = v));
  if (m) p[2] = Math.min(p[2], Math.floor(p[0] / 2));
  field(
    box,
    m ? (b === "blur" ? "模糊半径" : "拖动距离") : "硬度",
    p[2],
    m ? 1 : 0,
    m ? Math.min(16, Math.floor(p[0] / 2)) : 100,
    m ? " px" : "%",
    (v) => (p[2] = v),
  );
  status();
}
$("reset").onclick = () => {
  params[brush] = [...defaults[brush]];
  setBrush(brush);
};
function loadBrushes(images) {
  $("nbrush").textContent = pad(Object.keys(names).length);
  Object.entries(names).forEach(([key, name], i) => {
    const b = button($("brushes"), "brush", name, () => setBrush(key));
    b.dataset.brush = key;
    const img = node("img", b);
    img.alt = "";
    img.src = images[key];
    node("b", b, name);
    node("span", b, pad(i + 1), "key");
  });
  paintPalette();
  setBrush(brush);
}

function layerName(id) {
  const e = draft.events.find((e) => e.op === "layer.create" && e.layer === id);
  return e?.name || id;
}
function showLayers() {
  const box = $("stack");
  box.replaceChildren();
  $("layerOpacity").replaceChildren();
  field(
    $("layerOpacity"),
    "不透明度",
    Math.round(active().opacity * 100),
    0,
    100,
    "%",
    null,
    async (v) => {
      if (!(await insert({ op: "layer.update", layer, opacity: v / 100 }))) showLayers();
    },
  );
  for (const l of frame.layers.slice().reverse()) {
    const name = layerName(l.id);
    const row = node(
      "div",
      box,
      null,
      "layer" + (l.id === layer ? " active" : "") + (l.visible ? "" : " hidden"),
    );
    const b = button(row, "", l.id, () => {
      layer = l.id;
      showLayers();
      status();
    });
    const img = node("img", b);
    img.alt = "";
    img.src = l.src;
    const span = node("span", b, name);
    node("small", span, Math.round(l.opacity * 100) + "%");
    icon(
      button(row, "", (l.visible ? "隐藏" : "显示") + name, () =>
        insert({ op: "layer.update", layer: l.id, visible: !l.visible }),
      ),
      l.visible ? "eye" : "off",
    );
  }
}
function timeline() {
  const box = $("stages");
  box.replaceChildren();
  thumbs.forEach(({ end: pos, src }, i) => {
    const title = stage(draft.events[pos - 1]);
    const btn = button(box, "stage", title, () => seek(pos));
    const img = node("img", btn);
    img.alt = "";
    img.src = src;
    const span = node("span", btn);
    node("b", span, pad(i + 1));
    span.append(title);
    pressed(btn, end <= pos && (!i || end > thumbs[i - 1].end));
  });
  revealStage();
  $("last").disabled = end === draft.events.length && !playing;
  $("viewlabel").textContent =
    end < draft.events.length
      ? stage(current()) + (mode === "review" ? "  /  拖动对照" : "  /  在此补笔后会重放后续笔画")
      : "";
}
function revealStage() {
  const box = $("stages"),
    button = box.querySelector("[aria-pressed=true]");
  if (!button) return;
  const left = button.getBoundingClientRect().left - box.getBoundingClientRect().left;
  if (left < 0) box.scrollLeft += left;
  else if (left + button.offsetWidth > box.clientWidth)
    box.scrollLeft += left + button.offsetWidth - box.clientWidth;
}
new ResizeObserver(revealStage).observe($("stages"));
function records() {
  const box = $("records"),
    query = $("search").value.toLowerCase().trim();
  box.replaceChildren();
  let n = 0,
    selected;
  draft.events.forEach((e, i) => {
    if (!isPen(e)) return;
    n++;
    const title = names[e.preset] + " · " + layerName(e.layer);
    if (![pad(n), title, e.id, stage(e), e.owner].join(" ").toLowerCase().includes(query)) return;
    const b = button(box, "record", e.id, () => seek(i + 1));
    node("b", b, pad(n));
    node("i", b).style.background = e.color || "var(--chip)";
    node("span", b, title);
    pressed(b, i + 1 === end);
    if (i + 1 === end) selected = b;
  });
  if (!box.children.length) node("p", box, n ? "无匹配的笔画" : "画布上还没有笔画");
  $("nHistory").textContent = n;
  const e = current();
  $("edit").hidden = !isPen(e);
  $("details").textContent = isPen(e)
    ? [stage(e), e.owner, e.id, e.diameter_px + " px", e.color, e.intent].filter(Boolean).join("  /  ")
    : "";
  selected?.scrollIntoView({ block: "nearest" });
}
$("search").oninput = records;
function invalidate() {
  $("findings").replaceChildren();
  $("mark").hidden = true;
}
async function render(data, position = data.events.length, reset = false) {
  const full = position === data.events.length;
  const result = await api("frame", { ...data, end: position, thumbs: full });
  draft = data;
  frame = result;
  end = position;
  pendingStage = "";
  if (full) thumbs = result.thumbs;
  if (reset) {
    past.length = future.length = 0;
    saved = draft;
    layer = null;
    $("name").textContent = draft.name;
    $("dimensions").textContent = draft.size.join(" × ") + " px";
    [$("cursor").width, $("cursor").height] = draft.size;
    $("reference").removeAttribute("src");
    $("analysis").hidden = true;
    $("refname").textContent = "选择和画稿尺寸一致的参考图，拖动分界线查看差异。";
    $("search").value = "";
    $("owner").value = "";
    setMode("draw");
    fit();
  }
  if (!active())
    layer =
      frame.layers
        .slice()
        .reverse()
        .find((l) => l.visible)?.id || frame.layers.at(-1).id;
  $("painting").src = frame.image;
  invalidate();
  timeline();
  showLayers();
  status();
  if (mode === "history") records();
}
function actions() {
  $("undo").disabled = !past.length;
  $("redo").disabled = !future.length;
  document.title = (draft !== saved ? "* " : "") + draft.name + " / 画皮";
}
function change(events) {
  stop();
  return task("正在重放画稿", async () => {
    const previous = draft;
    await render({ ...draft, events });
    past.push(previous);
    if (past.length > 100) past.shift();
    future.length = 0;
    actions();
  });
}
async function insert(event) {
  const events = draft.events.slice();
  events.splice(end, 0, { stage: pendingStage || stage(current()), id: uid(), ...event });
  const ok = await change(events);
  if (ok && event.op === "layer.create") {
    layer = event.layer;
    showLayers();
    status();
  }
  return ok;
}
function restore(from, to) {
  if (!from.length) return;
  stop();
  task("正在重放画稿", async () => {
    const previous = draft;
    await render(from.at(-1));
    to.push(previous);
    from.pop();
    actions();
  });
}
$("undo").onclick = () => restore(past, future);
$("redo").onclick = () => restore(future, past);
function seek(pos) {
  stop();
  if (pos !== end) task("正在重放画稿", () => render(draft, pos));
}
$("last").onclick = () => seek(draft.events.length);
function stop() {
  playing = false;
  $("play").replaceChildren();
  icon($("play"), "play");
}
$("play").onclick = async () => {
  if (playing) return stop();
  if (busy || !draft) return;
  const token = (playing = {});
  $("play").replaceChildren();
  icon($("play"), "stop");
  for (const t of thumbs) {
    if (playing !== token) return;
    if (!(await task("正在回放", () => render(draft, t.end)))) break;
    $("stages")
      .querySelector("[aria-pressed=true]")
      ?.scrollIntoView({ block: "nearest", inline: "nearest" });
    await new Promise((resolve) => setTimeout(resolve, 900));
  }
  if (playing === token) stop();
};
function dialog(tag, title, fields, ok, fn) {
  const form = $("form");
  form.replaceChildren();
  $("dialogTag").textContent = "// " + tag;
  $("dialogTitle").textContent = title;
  for (const [key, label, value, min, max] of fields) {
    const input = node("input", node("label", form, label));
    input.name = key;
    input.required = key !== "owner";
    input.value = value;
    if (min != null) {
      input.type = "number";
      input.min = min;
      input.max = max;
      input.step = "any";
    } else input.pattern = key === "color" ? "#[a-fA-F0-9]{6}" : ".*[^ ].*";
  }
  const submit = node("button", form, ok, "primary");
  submit.type = "submit";
  form.onsubmit = (e) => {
    e.preventDefault();
    const data = Object.fromEntries([...new FormData(form)].map(([k, v]) => [k, v.trim()]));
    $("dialog").close();
    fn(data);
  };
  $("dialog").showModal();
}
$("close").onclick = () => $("dialog").close();
$("newStage").onclick = () => {
  stop();
  dialog(
    "STAGES",
    "从下一笔开始新阶段",
    [["stage", "阶段名称", pendingStage || "阶段 " + (thumbs.length + 1)]],
    "确定",
    (d) => {
      if (d.stage === stage(current())) return message("请使用与当前阶段不同的名称");
      pendingStage = d.stage;
      $("viewlabel").textContent = "下一笔进入「" + pendingStage + "」 · Esc 取消";
      setMode("draw");
      setTool("pen");
      panel("");
    },
  );
};
$("addlayer").onclick = () => {
  const title = "图层 " + (frame.layers.length + 1);
  dialog(
    "LAYERS",
    "新建图层",
    [
      ["layer", "图层名称", title],
      ["stage", "绘画阶段", pendingStage || stage(current())],
    ],
    "创建",
    (d) => insert({ op: "layer.create", ...d }),
  );
};
$("editPen").onclick = () => {
  const e = current(),
    m = mix(e.preset);
  const fields = [["width", "直径 (px)", e.diameter_px, m ? 2 : 1, m ? 200 : 800]];
  if (!m && e.preset !== "eraser") fields.push(["color", "颜色 (#RRGGBB)", e.color]);
  fields.push([
    "amount",
    m ? "强度 (%)" : "不透明度 (%)",
    (m ? e.strength : (e.opacity ?? 1)) * 100,
    0,
    100,
  ]);
  fields.push(["owner", "物件归属（留空取消）", e.owner || ""]);
  dialog("STROKES", "修改这笔", fields, "应用并重放", (d) => {
    const revised = { ...e, diameter_px: +d.width, [m ? "strength" : "opacity"]: d.amount / 100 };
    if (d.color) revised.color = d.color;
    if (d.owner) revised.owner = d.owner;
    else delete revised.owner;
    if (m) {
      const key = e.preset === "blur" ? "blur_radius_px" : "drag_px";
      revised[key] = Math.min(e[key], d.width / 2);
    }
    change(draft.events.map((item) => (item === e ? revised : item)));
  });
};
$("remove").onclick = () => {
  const e = current();
  dialog("STROKES", "删除这笔并重放后续笔画？", [], "确认删除", () =>
    change(draft.events.filter((item) => item !== e)),
  );
};
function load(data) {
  stop();
  return task("正在打开画稿", async () => {
    await render(data, data.events.length, true);
    actions();
  });
}
function replaceDraft() {
  return draft === saved || confirm("未保存的修改将丢失。继续打开画稿？");
}
$("file").onclick = () => {
  dialog(
    "CANVAS",
    "新建画稿",
    [
      ["name", "画稿名称", "未命名"],
      ["width", "宽度 (px)", 1200, 1, 16384],
      ["height", "高度 (px)", 800, 1, 16384],
    ],
    "新建空白画布",
    (d) => {
      if (replaceDraft())
        load({
          name: d.name,
          size: [+d.width, +d.height],
          events: [{ op: "layer.create", id: uid(), layer: "图层 1", stage: "起稿" }],
        });
    },
  );
  button($("form"), "", "打开 ZIP", () => $("openFile").click()).textContent = "打开已有画稿 (.zip)";
};
$("openFile").onchange = async (e) => {
  const file = e.target.files[0];
  e.target.value = "";
  if (!file || !replaceDraft()) return;
  try {
    const data = await api("open", file);
    $("dialog").close();
    await load({ ...data, name: file.name.replace(/\.zip$/i, "") });
  } catch (err) {
    $("dialog").close();
    message(err.message);
  }
};
function download(url, ext) {
  const a = document.createElement("a");
  a.download = draft.name + ext;
  a.href = url;
  a.click();
}
$("save").onclick = () =>
  task("正在打包", async () => {
    const url = URL.createObjectURL(await api("save", draft));
    download(url, ".zip");
    setTimeout(() => URL.revokeObjectURL(url), 60000);
    saved = draft;
    actions();
  });
$("png").onclick = () => download(frame.image, ".png");
window.onbeforeunload = (e) => {
  if (draft !== saved) {
    e.preventDefault();
    e.returnValue = "";
  }
};

const view = $("view"),
  paper = $("paper"),
  cursor = $("cursor"),
  ctx = cursor.getContext("2d");
let zoom = 1,
  dx = 0,
  dy = 0,
  gesture,
  space = false;
function position() {
  if (!draft) return;
  const w = draft.size[0] * zoom,
    h = draft.size[1] * zoom;
  dx = Math.max(-(view.clientWidth + w) / 2 + 25, Math.min((view.clientWidth + w) / 2 - 25, dx));
  dy = Math.max(-(view.clientHeight + h) / 2 + 25, Math.min((view.clientHeight + h) / 2 - 25, dy));
  Object.assign(paper.style, {
    width: w + "px",
    height: h + "px",
    left: (view.clientWidth - w) / 2 + dx + "px",
    top: (view.clientHeight - h) / 2 + dy + "px",
  });
  $("scale").textContent = $("footZoom").textContent = Math.round(zoom * 100) + "%";
}
function fit() {
  if (!draft) return;
  const gap = view.clientWidth < 540 ? 24 : Math.min(90, view.clientWidth * 0.1);
  zoom = Math.max(
    0.001,
    Math.min((view.clientWidth - gap) / draft.size[0], (view.clientHeight - gap) / draft.size[1]),
  );
  dx = dy = 0;
  position();
}
new ResizeObserver(fit).observe(view);
function magnify(z, x = 0, y = 0) {
  const next = Math.max(0.01, Math.min(z, 24));
  dx = x + ((dx - x) * next) / zoom;
  dy = y + ((dy - y) * next) / zoom;
  zoom = next;
  position();
}
$("fit").onclick = fit;
$("scale").onclick = () => (zoom === 1 ? fit() : magnify(1));
$("more").onclick = () => magnify(zoom * 1.25);
$("less").onclick = () => magnify(zoom * 0.8);
view.onwheel = (e) => {
  e.preventDefault();
  if (gesture) return;
  const r = view.getBoundingClientRect();
  magnify(
    zoom * Math.exp(-e.deltaY * 0.002),
    e.clientX - r.left - r.width / 2,
    e.clientY - r.top - r.height / 2,
  );
};
function setTool(t) {
  tool = t;
  for (const b of all("[data-tool]")) pressed(b, b.dataset.tool === tool);
  cursor.style.cursor = space || t === "hand" ? "grab" : mode === "review" ? "ew-resize" : "crosshair";
}
for (const b of all("[data-tool]")) b.onclick = () => setTool(b.dataset.tool);
$("picker").onclick = () => setTool("pick");
function panel(side) {
  const d = document.body.dataset;
  d.panel = d.panel === side ? "" : side;
  pressed($("mobileLeft"), d.panel === "left");
  pressed($("mobileRight"), d.panel === "right");
}
function setMode(m) {
  mode = m;
  for (const b of all("[data-mode]")) {
    const id = b.dataset.mode;
    pressed(b, m === id);
    $(id).hidden = id !== m;
  }
  const compare = mode === "review" && $("reference").hasAttribute("src");
  for (const id of ["reference", "badges", "divider"]) $(id).hidden = !compare;
  $("mark").hidden = true;
  $("mobileRight").lastChild.textContent = { draw: "图层", review: "对照", history: "笔序" }[m];
  if (m === "history" && draft) records();
  if (draft && !pendingStage) timeline();
  setTool(tool);
}
for (const b of all("[data-mode]"))
  b.onclick = () => {
    document.body.classList.remove("focus");
    pressed($("focus"), false);
    setMode(b.dataset.mode);
    if (innerWidth <= 920 && mode !== "draw") {
      panel("");
      panel("right");
    } else panel("");
  };
$("mobileLeft").onclick = () => panel("left");
$("mobileRight").onclick = () => panel("right");
$("focus").onclick = () => {
  panel("");
  pressed($("focus"), document.body.classList.toggle("focus"));
};
$("theme").onclick = () => {
  const dark = document.documentElement.classList.toggle("dark");
  $("theme").replaceChildren();
  icon($("theme"), dark ? "sun" : "moon");
};
function point(e) {
  const r = cursor.getBoundingClientRect();
  return [
    Math.round(((e.clientX - r.left) / zoom) * 10) / 10,
    Math.round(((e.clientY - r.top) / zoom) * 10) / 10,
    e.pointerType === "pen" ? Math.max(0.01, Math.round(e.pressure * 100) / 100) : 0.85,
  ];
}
function split(x) {
  paper.style.setProperty("--split", Math.min(100, Math.max(0, (x / cursor.width) * 100)) + "%");
}
function pick([x, y]) {
  ctx.drawImage($("painting"), 0, 0);
  const [r, g, b, a] = ctx.getImageData(x, y, 1, 1).data;
  ctx.clearRect(0, 0, cursor.width, cursor.height);
  if (!a) return message("此处透明");
  setColor("#" + [r, g, b].map((v) => v.toString(16).padStart(2, "0")).join(""));
  setTool("pen");
}
// Keep curvature and pressure peaks within the sparse control budget.
function controls(points) {
  const selected = [0, points.length - 1];
  while (selected.length < 24) {
    let best = 1,
      index,
      at;
    for (let k = 1; k < selected.length; k++) {
      const a = selected[k - 1],
        b = selected[k],
        p = points[a],
        q = points[b];
      const x = q[0] - p[0],
        y = q[1] - p[1];
      for (let i = a + 1; i < b; i++) {
        const u = points[i][0] - p[0],
          v = points[i][1] - p[1];
        const t = Math.max(0, Math.min(1, (x * u + y * v) / (x * x + y * y || 1)));
        const err = Math.hypot(u - t * x, v - t * y, 12 * (points[i][2] - p[2] - t * (q[2] - p[2])));
        if (err > best) {
          best = err;
          index = i;
          at = k;
        }
      }
    }
    if (!at) break;
    selected.splice(at, 0, index);
  }
  return selected.map((i) => points[i]);
}
view.onpointerdown = (e) => {
  if (document.body.dataset.panel) {
    panel("");
    return;
  }
  if (busy) return message("正在重放，请稍候再落笔");
  if (gesture || !draft || e.button > 1) return;
  stop();
  const pt = point(e);
  if (document.activeElement.matches("button,input")) document.activeElement.blur();
  const type = space || tool === "hand" || e.button === 1 ? "pan" : mode === "review" ? "split" : tool;
  if (type !== "pan" && e.target !== cursor) return;
  if (type === "pick") return pick(pt);
  if (type === "split") {
    if ($("reference").hidden) return message("请先选择参考图");
    split(pt[0]);
  }
  if (type === "pen" && !active().visible) return message("请先显示当前图层");
  view.setPointerCapture(e.pointerId);
  gesture = { id: e.pointerId, type, x: e.clientX - dx, y: e.clientY - dy, pts: [pt] };
};
view.onpointermove = (e) => {
  if (!draft) return;
  const p = point(e),
    g = gesture;
  $("point").textContent =
    p[0] >= 0 && p[0] < cursor.width && p[1] >= 0 && p[1] < cursor.height
      ? "X " + Math.round(p[0]) + "   Y " + Math.round(p[1])
      : "";
  if (!g || g.id !== e.pointerId) return;
  if (g.type === "pan") {
    dx = e.clientX - g.x;
    dy = e.clientY - g.y;
    position();
    return;
  }
  if (g.type === "split") return split(p[0]);
  const prev = g.pts.at(-1);
  if (Math.hypot(prev[0] - p[0], prev[1] - p[1]) < 0.5) return;
  g.pts.push(p);
  ctx.beginPath();
  ctx.moveTo(...prev.slice(0, 2));
  ctx.lineTo(...p.slice(0, 2));
  ctx.lineWidth = params[brush][0] * p[2];
  ctx.lineCap = "round";
  ctx.strokeStyle = mix(brush) || brush === "eraser" ? "#ffffff77" : $("color").value;
  ctx.stroke();
};
function cancel() {
  gesture = null;
  ctx.clearRect(0, 0, cursor.width, cursor.height);
}
view.onpointercancel = cancel;
view.onpointerleave = () => ($("point").textContent = "");
view.onpointerup = async (e) => {
  const g = gesture;
  if (!g || e.pointerId !== g.id) return;
  gesture = null;
  if (g.type !== "pen") return;
  if (g.pts.length < 2) {
    cancel();
    return message("拖动画笔以留下笔迹");
  }
  const [diameter_px, amount, edge] = params[brush];
  const stroke = { op: "stroke", layer, preset: brush, diameter_px, control_points: controls(g.pts) };
  const owner = $("owner").value.trim();
  if (owner) stroke.owner = owner;
  if (mix(brush)) {
    stroke.strength = amount / 100;
    stroke[brush === "blur" ? "blur_radius_px" : "drag_px"] = edge;
  } else {
    Object.assign(stroke, { opacity: amount / 100, color: $("color").value, hardness: edge / 100 });
    if (brush === "airbrush") stroke.dabs_per_actual_radius = 7;
  }
  await insert(stroke);
  cancel();
};
$("choose").onclick = () => $("refFile").click();
$("refFile").onchange = (e) => {
  const file = e.target.files[0];
  e.target.value = "";
  if (!file) return;
  task("读取参考图", async () => {
    const img = new Image();
    img.src = URL.createObjectURL(file);
    try {
      await img.decode();
      if (img.width !== cursor.width || img.height !== cursor.height)
        throw new Error("参考图需要 " + draft.size.join(" × ") + " px");
      const c = document.createElement("canvas");
      c.width = img.width;
      c.height = img.height;
      c.getContext("2d").drawImage(img, 0, 0);
      $("reference").src = c.toDataURL();
      $("analysis").hidden = false;
      $("refname").textContent = file.name;
      invalidate();
      split(c.width / 2);
      setMode("review");
      setTool("pen");
      panel("");
    } finally {
      URL.revokeObjectURL(img.src);
    }
  });
};
$("level").onchange = invalidate;
$("analyze").onclick = () =>
  task("扫描局部明暗", async () => {
    const { mae, sites } = await api("review", {
      ref: $("reference").src,
      image: frame.image,
      stage: $("level").value,
    });
    const box = $("findings");
    invalidate();
    node("p", box, "平均绝对误差 " + mae + " / 255 · " + sites.length + " 处待检查");
    sites.forEach(({ point: [x, y], kind, polarity, label, radius }, i) => {
      const b = button(box, "record", kind, () => {
        zoom = Math.max(zoom, 3);
        dx = (cursor.width / 2 - x) * zoom;
        dy = (cursor.height / 2 - y) * zoom;
        position();
        const mark = $("mark");
        mark.hidden = false;
        mark.style.left = (x / cursor.width) * 100 + "%";
        mark.style.top = (y / cursor.height) * 100 + "%";
        split(x);
        panel("");
        setTool("pen");
        for (const btn of box.querySelectorAll("button")) pressed(btn, b === btn);
      });
      node("b", b, pad(i + 1));
      const text = node("span", b, (polarity === "light" ? "亮部" : "暗部") + " · " + label);
      node("small", text, "X " + x + "   Y " + y + "   /   R " + radius);
    });
  });
window.onkeydown = (e) => {
  if ($("dialog").open || !draft || gesture || e.target.matches("input,select,textarea")) return;
  const key = e.key.toLowerCase();
  if (e.metaKey || e.ctrlKey) {
    if (key === "z") {
      e.preventDefault();
      $(e.shiftKey ? "redo" : "undo").click();
    }
    if (key === "s") {
      e.preventDefault();
      $("save").click();
    }
    return;
  }
  if (key === "escape") {
    if (pendingStage) {
      pendingStage = "";
      timeline();
    }
    panel("");
    if (document.body.classList.contains("focus")) $("focus").click();
  }
  if (key === "f") $("focus").click();
  if (key === "0") fit();
  if (["b", "h", "i"].includes(key)) setTool({ b: "pen", h: "hand", i: "pick" }[key]);
  if (key === " " && (!e.target.matches("button:focus-visible") || space)) {
    e.preventDefault();
    space = true;
    setTool(tool);
  }
};
window.onkeyup = (e) => {
  if (e.key === " ") {
    space = false;
    setTool(tool);
  }
};
window.onblur = () => {
  space = false;
  setTool(tool);
};
async function start() {
  try {
    const [data, images] = await Promise.all([api("start"), api("tools")]);
    loadBrushes(images);
    await load(data);
  } catch (err) {
    message(err.message);
  }
}
start();
