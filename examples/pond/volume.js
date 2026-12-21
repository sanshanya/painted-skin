"use strict"
// The geometry view is drawn from rest profiles and poses. No frame texture.
const Rehearsal = (() => {
  const tau = 2 * Math.PI
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v))
  const vertexShader = `#version 300 es
precision highp float;
precision highp int;
layout(location=0) in vec3 p;
layout(location=1) in vec3 n;
layout(location=2) in vec4 uv;
out vec3 wp; out vec3 nn; out vec4 code; out vec2 slope;
uniform vec4 rotation; uniform vec2 scale; uniform int pass; uniform vec3 lamp; uniform vec3 rings[24]; uniform vec4 waves[3];
void main(){
  vec3 point=p; slope=vec2(0.);
  if(pass==1){ point.xy-=(p.z+130.)*lamp.xy/max(.45,lamp.z);point.z=-129.9; }
  if(pass==3){
    float height=0.;
    for(int k=0;k<3;k++){vec4 w=waves[k];float a=dot(w.xy,p.xy)+w.w;height+=w.z*sin(a);slope+=w.xy*w.z*cos(a);}
    for(int j=0;j<12;j++){
      vec3 r=rings[2*j];vec3 a=rings[2*j+1];vec2 delta=p.xy-r.xy;float d=sqrt(dot(delta,delta)+9.);
      float t=(d-r.z)/a.x;float env=a.y*exp(-.5*t*t);float u=t*a.z;
      height+=env*cos(u); slope-=(env*(t*cos(u)+a.z*sin(u))/(a.x*d))*delta;
    }point.z=height;
  }
  code=uv;wp=point;nn=n;
  vec3 rel=point-vec3(640.,360.,-47.);
  vec2 v=vec2(dot(rel.xy,vec2(rotation.x,-rotation.y)),dot(rel.xy,rotation.yx));
  gl_Position=vec4(v.x*scale.x,(rel.z*rotation.w-v.y*rotation.z)*scale.y,-(v.y*rotation.w+rel.z*rotation.z)/1600.,1.);
}`
  const fragmentShader = `#version 300 es
precision highp float;
precision highp int;
in vec3 wp;in vec3 nn;in vec4 code;in vec2 slope;
uniform vec4 rotation;uniform int pass;uniform vec3 lamp;uniform float power;uniform float grid;
out vec4 color;
float stripes(vec2 xy){vec2 p=xy/40.;vec2 b=abs(fract(p-.5)-.5)/max(fwidth(p),vec2(.0001));return 1.-min(1.,min(b.x,b.y));}
void main(){
  vec2 c=wp.xy-vec2(640.,360.);float r=length(c);float light=exp(-r*r/350000.);
  vec3 eye=vec3(rotation.y*rotation.w,rotation.x*rotation.w,rotation.z);
  if(pass==0 || pass==1){
    vec3 col=mix(vec3(.021,.043,.068),vec3(.074,.16,.223),light);
    col+=stripes(c)*grid*vec3(.042,.071,.09);float w=max(fwidth(r),.8);
    col+=.25*(1.-smoothstep(.1,w*1.25,abs(r-63.)))*vec3(.9,.8,.48);
    color=vec4(col*(pass==1?.48:1.),1.);return;
  }
  if(pass==3){
    float shimmer=pow(min(1.,length(slope)*9.),3.);
    float crest=smoothstep(.016,.115,abs(slope.x*.57-slope.y*.82));
    vec3 col=mix(vec3(.04,.34,.51),vec3(.61,.92,.98),crest);
    float alpha=.028+.10*shimmer+.20*crest+.025*stripes(c);
    color=vec4(col,alpha);return;
  }
  vec3 normal=normalize(nn);float f=abs(dot(eye,normal));float wrap=clamp((dot(lamp,normal)+.35)/1.35,0.,1.);
  vec3 halfV=normalize(eye+lamp);float spec=pow(max(dot(normal,halfV),0.),40.);
  vec3 pigment=mix(vec3(1.,.91,.728),vec3(.755,.897,1.),code.w);
  float fin=step(.5,code.z)*(1.-step(1.5,code.z));
  if(fin>.5){pigment*=.89+.095*cos(27.*code.y+2.*code.x);}
  vec3 lit=pigment*(vec3(.145,.205,.286)+vec3(.77,.704,.62)*power*wrap);
  lit+=pow(1.-f,2.6)*vec3(.13,.26,.35)+.34*spec*power;
  if(code.z>1.5){lit=vec3(.018,.04,.062)+.06*wrap+.82*spec;}
  color=vec4(lit,1.);
}`

  function smoothStrip(ray, n = 28) {
    const result = []
    for (let i = 0; i <= n; i++) {
      const t = (i / n) * (ray.length - 1),
        k = Math.min(ray.length - 2, Math.floor(t)),
        s = t - k
      const a = ray[Math.max(0, k - 1)],
        b = ray[k],
        c = ray[k + 1],
        d = ray[Math.min(k + 2, ray.length - 1)]
      result.push(
        b.map(
          (z, j) =>
            z +
            0.5 *
              s *
              (c[j] -
                a[j] +
                s * (2 * a[j] - 5 * z + 4 * c[j] - d[j] + s * (3 * z - 3 * c[j] + d[j] - a[j]))),
        ),
      )
    }
    return result
  }
  function sections(shape, packed) {
    let j = 0
    const body = shape.section.map(([w, h]) => {
      const x = packed[j++],
        y = packed[j++],
        z = packed[j++],
        a = packed[j++]
      return [x, y, z, w, h, a]
    })
    let index = 0
    const fins = shape.counts.map((count, n) => {
      const points = []
      for (let k = 0; k < count; k++) {
        const r = shape.width[index++]
        const h = n < 6 ? Math.min(2.9, r * 0.42) : n === 8 ? 1.24 * r : 1.12 * r
        points.push([packed[j++], packed[j++], packed[j++], n === 8 ? 0.48 * r : r, h])
      }
      return smoothStrip(points, n < 6 ? 30 : 12)
    })
    const eyes = [packed.slice(j, j + 3), packed.slice(j + 3, j + 6)]
    return { body, fins, eyes }
  }
  function emit(shape, record, which, out) {
    const { body, fins, eyes } = sections(shape, record)
    function pipe(parts, sides, kind) {
      let start = out.length / 10
      const ring = sides + 1
      for (let i = 0; i < parts.length; i++) {
        const [x, y, z, radius, height, angle] = parts[i]
        const l = parts[Math.max(0, i - 1)],
          r = parts[Math.min(i + 1, parts.length - 1)]
        const a = angle ?? Math.atan2(r[1] - l[1], r[0] - l[0])
        const tx = Math.cos(a),
          ty = Math.sin(a)
        const d = Math.hypot(r[0] - l[0], r[1] - l[1]) || 1
        const dr = (r[3] - l[3]) / d,
          dh = (r[4] - l[4]) / d,
          dz = (r[2] - l[2]) / d
        const w = Math.max(0.08, radius),
          crown = Math.max(0.08, height)
        for (let k = 0; k <= sides; k++) {
          const th = (tau * k) / sides,
            n = Math.cos(th),
            up = Math.sin(th)
          const belly = kind === 0 && up < 0 ? 0.62 : 0
          const h = crown + w * belly
          const q = n / w,
            v = up / h
          const axial = -(dr * n * q + (dz + (dh + belly * dr) * up) * v)
          out.vertex(
            x - ty * n * w,
            y + tx * n * w,
            z + h * up,
            tx * axial - ty * q,
            ty * axial + tx * q,
            v,
            i / (parts.length - 1),
            n,
            kind,
            which,
          )
          if (k && i) {
            const e = start + i * ring + k
            out.quad(e - ring - 1, e - ring, e, e - 1)
          }
        }
      }
    }
    pipe(body, 36, 0)
    fins.forEach((p, i) => pipe(p, i < 6 ? 24 : 10, 1))
    for (const [cx, cy, cz] of eyes) {
      const rows = []
      for (let i = 0; i <= 14; i++) {
        const a = (Math.PI * i) / 14,
          r = 4.7 * Math.sin(a)
        rows.push([cx - 4.7 * Math.cos(a), cy, cz, r, r, 0])
      }
      pipe(rows, 16, 2)
    }
  }
  class Mesh {
    constructor(gl, max) {
      this.gl = gl
      this.v = new Float32Array(10 * max)
      this.f = new Uint32Array(6 * max)
      this.vao = gl.createVertexArray()
      gl.bindVertexArray(this.vao)
      this.points = gl.createBuffer()
      this.ind = gl.createBuffer()
      gl.bindBuffer(gl.ARRAY_BUFFER, this.points)
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, this.ind)
      ;[3, 3, 4].forEach((n, i) => {
        gl.enableVertexAttribArray(i)
        gl.vertexAttribPointer(i, n, gl.FLOAT, false, 40, i * 12)
      })
      this.reset()
    }
    reset() {
      this.length = 0
      this.indices = 0
    }
    vertex(x, y, z, nx, ny, nz, u, v, k, h) {
      const a = this.v,
        l = this.length
      a[l] = x
      a[l + 1] = y
      a[l + 2] = z
      a[l + 3] = nx
      a[l + 4] = ny
      a[l + 5] = nz
      a[l + 6] = u
      a[l + 7] = v
      a[l + 8] = k
      a[l + 9] = h
      this.length += 10
    }
    quad(a, b, c, d) {
      const k = this.indices
      this.f[k] = a
      this.f[k + 1] = b
      this.f[k + 2] = c
      this.f[k + 3] = a
      this.f[k + 4] = c
      this.f[k + 5] = d
      this.indices += 6
    }
    upload() {
      const gl = this.gl
      gl.bindVertexArray(this.vao)
      if (this.length > this.v.length || this.indices > this.f.length) throw Error("预演几何超出容量")
      gl.bindBuffer(gl.ARRAY_BUFFER, this.points)
      gl.bufferData(gl.ARRAY_BUFFER, this.v.subarray(0, this.length), gl.DYNAMIC_DRAW)
      gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, this.f.subarray(0, this.indices), gl.DYNAMIC_DRAW)
    }
    draw() {
      const gl = this.gl
      gl.bindVertexArray(this.vao)
      gl.drawElements(gl.TRIANGLES, this.indices, gl.UNSIGNED_INT, 0)
    }
    destroy() {
      this.gl.deleteVertexArray(this.vao)
      this.gl.deleteBuffer(this.points)
      this.gl.deleteBuffer(this.ind)
    }
  }
  function sheet(gl, nx, ny, step, z) {
    const mesh = new Mesh(gl, (nx + 1) * (ny + 1))
    for (let y = 0; y <= ny; y++)
      for (let x = 0; x <= nx; x++) {
        mesh.vertex(640 + (x - nx / 2) * step, 360 + (y - ny / 2) * step, z, 0, 0, 1, 0, 0, 0, 0)
        const i = y * (nx + 1) + x
        if (x && y) mesh.quad(i - nx - 2, i - nx - 1, i, i - 1)
      }
    mesh.upload()
    return mesh
  }
  function renderer(canvas, scene) {
    const gl = canvas.getContext("webgl2", { antialias: true, alpha: false })
    if (!gl) return null
    const program = gl.createProgram()
    for (const [type, source] of [
      [gl.VERTEX_SHADER, vertexShader],
      [gl.FRAGMENT_SHADER, fragmentShader],
    ]) {
      const shader = gl.createShader(type)
      gl.shaderSource(shader, source)
      gl.compileShader(shader)
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(shader))
      gl.attachShader(program, shader)
      gl.deleteShader(shader)
    }
    gl.linkProgram(program)
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(program))
    gl.useProgram(program)
    const u = {}
    for (const key of ["scale", "rotation", "pass", "lamp", "power", "grid", "rings", "waves"])
      u[key] = gl.getUniformLocation(program, key)
    const ground = sheet(gl, 2, 2, 5200, -130),
      water = sheet(gl, 224, 160, 8, 0),
      fish = new Mesh(gl, 24000)
    gl.enable(gl.DEPTH_TEST)
    gl.depthFunc(gl.LEQUAL)
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA)
    let previous = -1
    return {
      draw(index, state) {
        const [one, two, ring] = scene.frames[index]
        if (previous !== index) {
          fish.reset()
          emit(scene.shape[0], one, 0, fish)
          emit(scene.shape[1], two, 1, fish)
          fish.upload()
          previous = index
        }
        gl.viewport(0, 0, canvas.width, canvas.height)
        gl.clearColor(0.016, 0.033, 0.056, 1)
        gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT)
        const lamp = (state.light * Math.PI) / 180,
          elev = (scene.light.elevation * Math.PI) / 180
        gl.uniform3f(
          u.lamp,
          Math.cos(elev) * Math.cos(lamp),
          Math.cos(elev) * Math.sin(lamp),
          Math.sin(elev),
        )
        gl.uniform1f(u.power, scene.light.power)
        gl.uniform1f(u.grid, state.grid ? 1 : 0)
        const { yaw, pitch } = state,
          co = Math.cos(yaw),
          si = Math.sin(yaw),
          c = Math.cos(pitch),
          s = Math.sin(pitch)
        const sx = Math.hypot(534 * co, 322 * si) + 48,
          sy = Math.hypot(534 * si, 322 * co) * c + 94 * s + 30
        const unit = Math.min(canvas.width / sx, canvas.height / sy) * state.zoom
        gl.uniform2f(u.scale, unit / canvas.width, unit / canvas.height)
        gl.uniform4f(u.rotation, co, si, c, s)
        gl.uniform1i(u.pass, 0)
        ground.draw()
        gl.uniform1i(u.pass, 1)
        fish.draw()
        gl.uniform1i(u.pass, 2)
        fish.draw()
        if (state.water) {
          const terms = scene.water.waves.flatMap(([a, w, h, n, offset]) => {
            const b = (a * Math.PI) / 180
            return [
              (tau * Math.cos(b)) / w,
              (tau * Math.sin(b)) / w,
              h * scene.water.wind,
              offset - (tau * n * index) / scene.frames.length,
            ]
          })
          gl.uniform4fv(u.waves, new Float32Array(terms))
          gl.uniform3fv(u.rings, new Float32Array(ring))
          gl.enable(gl.BLEND)
          gl.uniform1i(u.pass, 3)
          water.draw()
          gl.disable(gl.BLEND)
        }
      },
      destroy() {
        ground.destroy()
        water.destroy()
        fish.destroy()
        gl.deleteProgram(program)
      },
    }
  }
  function planar(canvas, scene) {
    const g = canvas.getContext("2d")
    return {
      draw(index) {
        const scale = Math.min(canvas.width / 1280, canvas.height / 720)
        g.setTransform(1, 0, 0, 1, 0, 0)
        g.fillStyle = "#0b2030"
        g.fillRect(0, 0, canvas.width, canvas.height)
        g.setTransform(
          scale,
          0,
          0,
          scale,
          (canvas.width - scale * 1280) / 2,
          (canvas.height - scale * 720) / 2,
        )
        scene.shape.forEach((shape, j) => {
          const { body, fins } = sections(shape, scene.frames[index][j])
          g.strokeStyle = ["#ffce8c", "#c8f6ff"][j]
          g.fillStyle = ["#ffce8c38", "#c8f6ff38"][j]
          const a = body.map(([x, y, z, w, h, angle]) => [x - w * Math.sin(angle), y + w * Math.cos(angle)])
          const b = body.map(([x, y, z, w, h, angle]) => [x + w * Math.sin(angle), y - w * Math.cos(angle)])
          for (const [k, points] of [a.concat(b.reverse()), body, ...fins].entries()) {
            g.beginPath()
            g.lineWidth = k === 1 ? 3 : 1.5
            points.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y)))
            if (k === 0) {
              g.closePath()
              g.fill()
            }
            g.stroke()
          }
        })
      },
      destroy() {},
    }
  }
  return class Rehearsal {
    constructor(parent, scene, start, onClose, canApply = true) {
      parent.innerHTML =
        '<div class="bar"><div class="title">画皮　/　洄 · 空间预演</div>' +
        '<div class="options"><button data-id="top">俯视</button><button data-id="side">侧视</button>' +
        '<button data-id="reset">复位</button><button data-id="grid">网格</button><button data-id="water">水面</button>' +
        (onClose
          ? (canApply ? '<button data-id="apply">采用光向</button>' : "") +
            '<button data-id="close">回到画稿</button>'
          : "") +
        "</div></div>" +
        '<div class="volumeStage"><canvas aria-label="锦鲤结构白模，拖动改变视角"></canvas>' +
        '<div class="legend"></div></div>' +
        '<div class="controls"><button data-id="play">暂停</button><output></output>' +
        '<input aria-label="预演时间" data-id="time" type="range" min="0" value="0" step="1">' +
        '<span class="sep"></span><span class="hint" data-id="lampLabel">主光</span>' +
        '<input aria-label="预演光向" data-id="light" type="range" min="-180" max="180" step="1">' +
        '<span class="hint help">拖动画面旋转　滚轮缩放</span></div>'
      const el = (k) => parent.querySelector('[data-id="' + k + '"]')
      const canvas = parent.querySelector("canvas"),
        label = parent.querySelector("output")
      const view = renderer(canvas, scene),
        engine = view || planar(canvas, scene)
      const initial = {
        pitch: 0.75,
        yaw: -0.32,
        zoom: 1,
        light: scene.light.azimuth,
        water: false,
        grid: true,
      }
      const state = { ...initial }
      const step = scene.step,
        count = scene.frames.length,
        rate = scene.fps / step
      const caption = parent.querySelector(".legend")
      caption.textContent = view
        ? "折射前的控制点　/　" + rate + " FPS　·　点数值定位"
        : "当前浏览器未开启 WebGL 2，显示平面骨架。"
      if (!view)
        for (const k of ["lampLabel", "light", "top", "side", "reset", "grid", "water", "apply"]) {
          if (el(k)) el(k).hidden = true
        }
      el("time").max = count - 1
      let index = Math.floor(start / step) % count,
        base = index,
        origin = performance.now(),
        playing = true
      let request = 0,
        dirty = true,
        ended = false
      function redraw() {
        dirty = true
        el("light").value = state.light
        el("lampLabel").textContent = "主光 " + state.light + "°"
        if (el("apply")) el("apply").disabled = state.light === initial.light
        for (const k of ["water", "grid"]) el(k).setAttribute("aria-pressed", String(state[k]))
        el("play").textContent = playing ? "暂停" : "播放"
      }
      function size() {
        const ratio = Math.min(2, window.devicePixelRatio || 1, 2100 / Math.max(1, canvas.clientWidth))
        canvas.width = Math.max(1, Math.round(canvas.clientWidth * ratio))
        canvas.height = Math.max(1, Math.round(canvas.clientHeight * ratio))
        dirty = true
      }
      const resize = new ResizeObserver(size)
      resize.observe(canvas)
      size()
      function animate(now) {
        if (ended) return
        if (playing) {
          const next = (base + Math.floor((Math.max(0, now - origin) * rate) / 1000)) % count
          if (next !== index) {
            dirty = true
            index = next
          }
        }
        if (dirty) {
          engine.draw(index, state)
          el("time").value = index
          label.textContent = String(index * step).padStart(4, "0")
          dirty = false
        }
        request = requestAnimationFrame(animate)
      }
      el("play").onclick = () => {
        playing = !playing
        origin = performance.now()
        base = index
        redraw()
      }
      el("time").oninput = (e) => {
        playing = false
        index = Number(e.target.value)
        redraw()
      }
      const buttons = document.createElement("div")
      for (const [key, label, suffix] of [
        ["edge", "距画边", " px"],
        ["moon", "距月心", " px"],
        ["turn", "最大转折", "°"],
      ]) {
        const r = scene.limits[key],
          b = document.createElement("button")
        b.textContent = label + " " + r.value.toFixed(1) + suffix
        b.title =
          "第 " +
          r.frame +
          " 帧　" +
          (r.fish === "gold" ? "丹鲤" : "银鲤") +
          (r.stroke ? " · " + r.stroke : "")
        b.onclick = () => {
          playing = false
          index = r.frame / step
          redraw()
        }
        b.dataset.limit = key
        if ((key === "edge" && r.value < 20) || (key === "turn" && r.value > 65)) b.classList.add("warning")
        buttons.appendChild(b)
      }
      caption.appendChild(buttons)
      el("light").oninput = (e) => {
        state.light = Number(e.target.value)
        redraw()
      }
      for (const key of ["water", "grid"])
        el(key).onclick = () => {
          state[key] = !state[key]
          redraw()
        }
      el("top").onclick = () => {
        Object.assign(state, { pitch: 0, yaw: 0, zoom: 1 })
        redraw()
      }
      el("side").onclick = () => {
        Object.assign(state, { pitch: 1.345, yaw: 0.08, zoom: 1 })
        redraw()
      }
      el("reset").onclick = () => {
        Object.assign(state, initial)
        redraw()
      }
      let drag = null
      canvas.onpointerdown = (e) => {
        canvas.setPointerCapture(e.pointerId)
        drag = { x: e.clientX, y: e.clientY, yaw: state.yaw, pitch: state.pitch }
      }
      canvas.onpointerup = canvas.onpointercancel = () => {
        drag = null
      }
      canvas.onpointermove = (e) => {
        if (!drag) return
        state.yaw = drag.yaw + (e.clientX - drag.x) * 0.007
        state.pitch = clamp(drag.pitch + (e.clientY - drag.y) * 0.006, 0, 1.46)
        dirty = true
      }
      canvas.addEventListener(
        "wheel",
        (e) => {
          e.preventDefault()
          state.zoom = clamp(state.zoom * Math.exp(-0.001 * e.deltaY), 0.55, 3.2)
          dirty = true
        },
        { passive: false },
      )
      const close = (useLight = false) => {
        if (ended) return
        ended = true
        cancelAnimationFrame(request)
        resize.disconnect()
        engine.destroy()
        if (onClose) onClose(index * step, useLight ? state.light : null)
      }
      if (onClose) {
        el("close").onclick = () => close()
        if (el("apply")) el("apply").onclick = () => close(true)
        parent.oncancel = (e) => {
          e.preventDefault()
          close()
        }
      }
      this.stop = close
      if (matchMedia("(prefers-reduced-motion: reduce)").matches) playing = false
      redraw()
      animate(origin)
    }
  }
})()
