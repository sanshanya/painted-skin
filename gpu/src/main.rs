// Private native worker. Public input goes through painted_skin.project.compile_score.
mod device;
mod inspect;
mod stream;
use anyhow::{Context, Result, ensure};
use bytemuck::{Pod, Zeroable};
use serde::Deserialize;
use serde_json::json;
use std::{fs, io::Read, ops::Range, path::Path, time::Instant};

const SIDE: usize = 16;
const BATCH: usize = 8192;

#[derive(Deserialize)]
struct Score {
    size: [usize; 2],
    layers: Vec<(String, bool, f32, bool)>,
    strokes: Vec<(String, String, usize)>,
}

#[derive(Clone, Copy, Pod, Zeroable)]
#[repr(C)]
struct Dab {
    shape: [f32; 4],
    ink: [u32; 4],
    axis: [f32; 4],
}

impl Dab {
    fn from_tap(v: [f32; 12]) -> Result<Self> {
        let [
            x,
            y,
            r,
            h,
            red,
            green,
            blue,
            opacity,
            alpha,
            ratio,
            degrees,
            lock,
        ] = v;
        ensure!(
            v.iter().all(|x| x.is_finite()) && r > 0. && h > 0.,
            "invalid dab"
        );
        let (s, c) = ((degrees / 360. * 2.) as f64 * std::f64::consts::PI).sin_cos();
        Ok(Self {
            shape: [x, y, r, h.min(1.)],
            ink: [red, green, blue, opacity].map(|t| (32768. * t.clamp(0., 1.)) as u32),
            axis: [
                c as f32,
                s as f32,
                ratio.max(1.),
                if lock == 1. { -1. } else { alpha.clamp(0., 1.) },
            ],
        })
    }
}

struct Scene {
    size: [usize; 2],
    bins: Vec<Vec<u32>>,
    ends: Vec<u32>,
    layers: Vec<[f32; 2]>,
    probe: Range<u32>,
    dirty: Vec<usize>,
}

impl Scene {
    fn build(score: &Score, dabs: &[Dab], probe: Option<&str>) -> Result<Self> {
        let [width, height] = score.size;
        ensure!(
            (1..=65535).contains(&width)
                && (1..=65535).contains(&height)
                && width * height <= 100_000_000,
            "unsupported preview dimensions"
        );
        let cols = width.div_ceil(SIDE);
        let n = cols * height.div_ceil(SIDE);
        let visible: Vec<_> = score.layers.iter().filter(|l| l.1).collect();
        // A hidden-only score still renders a transparent frame.
        let stride = visible.len().max(1);
        ensure!(
            n * stride <= 32_000_000,
            "layer index too large for preview"
        );
        let mut references = 0usize;
        let mut bins = vec![Vec::new(); n];
        let mut ends = vec![0; n * stride];
        let mut dirty = vec![false; n];
        let mut ranges = vec![Vec::new(); stride];
        let mut selected = None;
        let mut offset = 0;
        for (id, layer, count) in &score.strokes {
            ensure!(*count <= dabs.len() - offset, "invalid dab span");
            let span = offset as u32..(offset + count) as u32;
            if Some(id.as_str()) == probe {
                selected = Some(span.clone());
            }
            if let Some(l) = visible.iter().position(|v| v.0 == *layer) {
                ranges[l].push(span);
            }
            offset += count;
        }
        ensure!(offset == dabs.len(), "unexpected trailing dabs");
        ensure!(
            probe.is_none() || selected.is_some(),
            "unknown probe stroke"
        );
        let probe = selected.unwrap_or_default();
        // Group by final layer, preserving the actual event order inside each one.
        // Valid only for brushes with no color pickup or cross-pixel feedback.
        for (l, spans) in ranges.into_iter().enumerate() {
            for i in spans.into_iter().flatten() {
                let [x, y, r, _] = dabs[i as usize].shape;
                let axis = |c: f32, bound: usize| {
                    let first = (c - r - 1.).floor() as usize / SIDE;
                    let end = ((c + r + 1.).floor() as usize + 1)
                        .min(bound)
                        .div_ceil(SIDE);
                    first..end
                };
                references += axis(x, width).len() * axis(y, height).len();
                ensure!(
                    references <= 64_000_000,
                    "too many dab/tile intersections for preview"
                );
                for ty in axis(y, height) {
                    for tx in axis(x, width) {
                        let t = ty * cols + tx;
                        bins[t].push(i);
                        dirty[t] |= probe.contains(&i);
                    }
                }
            }
            for (t, bin) in bins.iter().enumerate() {
                ends[t * stride + l] = bin.len() as u32;
            }
        }
        let mut layers: Vec<_> = visible
            .iter()
            .map(|v| [v.2, if v.3 { 1. } else { 0. }])
            .collect();
        if layers.is_empty() {
            layers.push([0., 0.]);
        }
        let dirty = (0..n).filter(|&i| dirty[i]).collect();
        Ok(Self {
            size: score.size,
            bins,
            ends,
            layers,
            probe,
            dirty,
        })
    }

    fn origin(&self, t: usize) -> [usize; 2] {
        let cols = self.size[0].div_ceil(SIDE);
        [t % cols * SIDE, t / cols * SIDE]
    }

    fn batch(&self, batch: &[usize], omit: bool) -> (Vec<u32>, Vec<u32>) {
        let stride = self.layers.len();

        let mut table = Vec::with_capacity(batch.len() * (stride + 3));
        let mut ids = vec![0u32]; // keep empty storage bindable
        for &t in batch {
            table.extend(self.origin(t).map(|v| v as u32));
            table.push(ids.len() as u32);
            let mut cursor = 0;
            for &end in &self.ends[t * stride..(t + 1) * stride] {
                let span = &self.bins[t][cursor..end as usize];
                if omit {
                    ids.extend(span.iter().copied().filter(|i| !self.probe.contains(i)));
                } else {
                    ids.extend_from_slice(span);
                }
                table.push(ids.len() as u32);
                cursor = end as usize;
            }
        }
        (ids, table)
    }

    // Transfer only the tiles touched by this stroke. Remap global footprint
    // indices to a compact local palette, keeping layer boundaries intact.
    fn browser_sample(&self, dir: &Path, dabs: &[Dab]) -> Result<()> {
        if self.dirty.is_empty() || self.dirty.len() > 2048 {
            return Ok(());
        }
        let (mut ids, table) = self.batch(&self.dirty, false);
        if ids.len() > 1_000_000 {
            return Ok(());
        }
        let mut palette = std::collections::HashMap::new();
        let mut local = Vec::new();
        let mut brush = Vec::new();
        for i in &mut ids[1..] {
            let orig = *i;
            *i = *palette.entry(orig).or_insert_with(|| {
                let slot = local.len() as u32;
                if self.probe.contains(&orig) {
                    brush.push(slot);
                }
                local.push(dabs[orig as usize]);
                slot
            });
        }
        if local.len() > 150_000 {
            return Ok(());
        }
        for (name, data) in [
            ("local", bytemuck::cast_slice::<_, u8>(&local)),
            ("ids", bytemuck::cast_slice(&ids)),
            ("table", bytemuck::cast_slice(&table)),
            ("layers", bytemuck::cast_slice(&self.layers)),
            ("brush", bytemuck::cast_slice(&brush)),
        ] {
            fs::write(dir.join(name), data)?;
        }
        Ok(())
    }

    fn render(
        &self,
        gpu: &device::Painter,
        tiles: &[usize],
        omit: bool,
        dest: &mut [u8],
    ) -> Result<f64> {
        let start = Instant::now();
        let [w, h] = self.size;
        let mut pending = tiles;
        while !pending.is_empty() {
            let mut count = 0;
            let mut references = 0;
            for &t in pending.iter().take(BATCH) {
                let next = self.bins[t].len();
                if count > 0 && references + next > 16_000_000 {
                    break;
                }
                count += 1;
                references += next;
            }
            let (batch, tail) = pending.split_at(count);
            pending = tail;
            let (ids, table) = self.batch(batch, omit);
            let results = gpu.paint(&ids, &table, batch.len())?;
            for (&t, tile) in batch.iter().zip(results.chunks_exact(SIDE * SIDE * 4)) {
                let [x, y] = self.origin(t);
                let len = (w - x).min(SIDE) * 4;
                for row in 0..(h - y).min(SIDE) {
                    let a = ((y + row) * w + x) * 4;
                    let b = row * SIDE * 4;
                    dest[a..a + len].copy_from_slice(&tile[b..b + len]);
                }
            }
        }
        Ok(start.elapsed().as_secs_f64() * 1e3)
    }
}

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    if args.get(1).is_some_and(|arg| arg == "--stream") {
        return stream::run();
    }
    let dir = Path::new(args.get(1).context("missing IPC directory")?);
    let probe = args.get(2).map(String::as_str);
    let score: Score = serde_json::from_slice(&fs::read(dir.join("score.json"))?)?;
    let mut file = fs::File::open(dir.join("dabs.bin"))?;
    let bytes = file.metadata()?.len() as usize;
    ensure!(
        bytes.is_multiple_of(48) && bytes <= 128 * 1024 * 1024,
        "preview supports up to 128 MiB of dabs"
    );
    let mut raw = vec![[0f32; 12]; bytes / 48];
    file.read_exact(bytemuck::cast_slice_mut(&mut raw))?;
    let start = Instant::now();
    let mut dabs: Vec<_> = raw.into_iter().map(Dab::from_tap).collect::<Result<_>>()?;
    let scene = Scene::build(&score, &dabs, probe)?;
    let bin_ms = start.elapsed().as_secs_f64() * 1e3;
    if dabs.is_empty() {
        dabs.push(Dab::zeroed());
    }
    let gpu = pollster::block_on(device::Painter::new(&dabs, &scene.layers))?;
    let inspection = inspect::run(dir, &scene, &score, &gpu, &dabs)?;
    scene.browser_sample(dir, &dabs)?;
    drop(dabs);
    let mut stats = json!({"adapter":gpu.name,"size":score.size,"strokes":score.strokes.len(),
        "dabs":bytes/48,"tiles":scene.bins.len(),"bin_ms":bin_ms});
    if let Some((packed, report)) = inspection {
        stats["inspection"] = report;
        if !packed {
            println!("{stats}");
            return Ok(());
        }
    }
    let mut pixels = vec![0u8; scene.size[0] * scene.size[1] * 4];
    let all: Vec<_> = (0..scene.bins.len()).collect();
    let full_ms = scene.render(&gpu, &all, false, &mut pixels)?;
    fs::write(dir.join("preview.rgba"), &pixels)?;
    stats["full_ms"] = json!(full_ms);
    if let Some(id) = probe {
        let local_ms = scene.render(&gpu, &scene.dirty, true, &mut pixels)?;
        fs::write(dir.join("omit.rgba"), &pixels)?;
        let mut check = vec![0u8; pixels.len()];
        let replay_ms = scene.render(&gpu, &all, true, &mut check)?;
        ensure!(check == pixels, "incremental replay mismatch");
        stats["probe"] = json!({"id":id,"dirty_tiles":scene.dirty.len(),"local_ms":local_ms,
            "full_omit_ms":replay_ms,"matches_full":true});
    }
    println!("{stats}");
    Ok(())
}
