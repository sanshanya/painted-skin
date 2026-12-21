// One workgroup reconstructs one independent 16x16 tile. Coverage and 15-bit
// compositing follow libmypaint 1.6.1. See ../NOTICE for attribution.
struct Dab {
    shape: vec4f, // center, radius, hardness
    ink: vec4u,   // straight RGB and opacity, in [0,32768]
    axis: vec4f,  // unit direction, aspect ratio, eraser alpha (-1 locks alpha)
}

@group(0) @binding(0) var<storage, read> dabs: array<Dab>;
@group(0) @binding(1) var<storage, read> ids: array<u32>;
@group(0) @binding(2) var<storage, read> index: array<u32>;
@group(0) @binding(3) var<storage, read> layers: array<vec2f>;
@group(0) @binding(4) var<storage, read_write> pixels: array<u32>;

fn ellipse(p: vec2f, axis: vec3f) -> f32 {
    let along = dot(p, axis.xy);
    let across = dot(p, vec2f(-axis.y, axis.x)) * axis.z;
    return along * along + across * across;
}

// For thin marks integrate a short span across the minor axis. Even the
// direction of sampling matters on a subpixel eyelash or reflected highlight.
fn distance2(p: vec2f, axis: vec3f, radius: f32) -> f32 {
    let inv = 1.0 / (radius * radius);
    if radius >= 3.0 { return ellipse(p, axis) * inv; }
    var near = vec2f(0);
    if any(abs(p) >= vec2f(0.5)) {
        let foot = axis.xy * (dot(p, axis.xy) / dot(axis.xy, axis.xy));
        near = clamp(foot, p - 0.5, p + 0.5);
    }
    let a = ellipse(near, axis) * inv;
    if a > 1.0 { return a; }
    let normal = vec2f(-axis.y, axis.x);
    let dir = select(-1.0, 1.0, dot(p, normal) > 0.0);
    let edge = ellipse(near + normal * (dir * 0.564189584), axis);
    let b = edge * inv;
    let inner = max(radius - 1.0, 0.0);
    if edge < inner * inner / axis.z { return (a + b) * 0.5; }
    return 1.0 - (1.0 - a) / (1.0 + (b - a));
}

fn deposit(base: vec4u, pos: vec2f, d: Dab) -> vec4u {
    let p = d.shape.xy - pos;
    let r = d.shape.z;
    if any(abs(p) > vec2f(r + 1.0)) { return base; }
    let t = distance2(p, d.axis.xyz, r);
    if t > 1.0 { return base; }
    let h = d.shape.w;
    var coverage = 1.0 - t * (1.0 / h - 1.0);
    if t > h {
        let slope = h / (1.0 - h);
        coverage = slope - slope * t;
    }
    let mask = u32(clamp(coverage, 0.0, 1.0) * 32768.0);
    let amount = (mask * d.ink.a) >> 15u;
    let retain = 32768u - amount;
    if d.axis.w < 0.0 {
        let add = (amount * base.a) >> 15u;
        return vec4u((d.ink.rgb * add + base.rgb * retain) >> vec3u(15), base.a);
    }
    let add = (amount * u32(d.axis.w * 32768.0)) >> 15u;
    return (vec4u(d.ink.rgb, 32768u) * add + base * retain) >> vec4u(15);
}

// Pixel-local by construction. Skip a half-open dab range for a single
// intervention without shifting any other mark or changing the layer stack.
fn shade(pos: vec2f, start: u32, omit: vec2u) -> u32 {
    let count = arrayLength(&layers);
    var accum = vec4f(0);
    var below = 0.0;
    for (var l = 0u; l < count; l++) {
        let off = start + l + 2u;
        var paint15 = vec4u(0);
        for (var k = index[off]; k < index[off+1u]; k++) {
            let id = ids[k];
            if id < omit.x || id >= omit.y {
                paint15 = deposit(paint15, pos, dabs[id]);
            }
        }
        // Match the CPU layer export before normal-over compositing in sRGB.
        let rgb = min(vec3f(255), floor(vec3f(paint15.rgb) * (255.0 / max(1.0, f32(paint15.a))) + 0.5));
        let a = floor(f32(paint15.a) * (255.0 / 32768.0) + 0.5) / 255.0;
        let alpha = a * select(1.0, below, layers[l].y != 0.0) * layers[l].x;
        accum = vec4f(rgb / 255.0, 1) * alpha + accum * (1.0 - alpha);
        below = a;
    }
    let out = vec4f(accum.rgb / max(accum.a, 1e-8), accum.a);
    return pack4x8unorm(out);
}

@compute @workgroup_size(16,16)
fn paint(@builtin(workgroup_id) group: vec3u, @builtin(local_invocation_id) cell: vec3u) {
    let start = group.x * (arrayLength(&layers) + 3u);
    let pos = vec2f(vec2u(index[start], index[start+1u]) + cell.xy) + 0.5;
    pixels[group.x * 256u + cell.y * 16u + cell.x] = shade(pos, start, vec2u(0));
}

// Appended query records: x, y, tile-table offset, first dab, exclusive end.
// A full sample and all its single-stroke counterfactuals share the tile lists.
@compute @workgroup_size(64)
fn trace(@builtin(global_invocation_id) thread: vec3u) {
    let n = arrayLength(&pixels);
    if thread.x >= n { return; }
    let k = arrayLength(&index) - (n - thread.x) * 5u;
    let pos = vec2f(vec2u(index[k], index[k+1u])) + 0.5;
    pixels[thread.x] = shade(pos, index[k+2u], vec2u(index[k+3u],index[k+4u]));
}
