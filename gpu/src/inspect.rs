// Exact point interventions within the current GPU raster model.
// No reference colors or expected effects enter the worker.
use super::{Dab, SIDE, Scene, Score, device::Painter};
use anyhow::{Result, ensure};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{
    collections::HashMap,
    fs,
    io::{BufWriter, Write},
    path::Path,
    time::Instant,
};

#[derive(Deserialize)]
struct Request {
    points: Vec<[usize; 2]>,
    pack: bool,
}

pub fn run(
    dir: &Path,
    scene: &Scene,
    score: &Score,
    gpu: &Painter,
    dabs: &[Dab],
) -> Result<Option<(bool, Value)>> {
    let job = dir.join("inspect.json");
    if !job.exists() {
        return Ok(None);
    }
    let Request { points, pack } = serde_json::from_slice(&fs::read(job)?)?;
    ensure!(points.len() <= 100_000, "too many query points");
    if pack {
        fs::write(dir.join("brushes.bin"), bytemuck::cast_slice(dabs))?;
    }
    let start = Instant::now();
    let mut out = BufWriter::new(fs::File::create(dir.join("evidence.jsonl"))?);
    let [w, h] = scene.size;
    let mut endpoints = Vec::with_capacity(score.strokes.len() + 1);
    endpoints.push(0);
    for (_, _, count) in &score.strokes {
        endpoints.push(endpoints.last().unwrap() + *count as u32);
    }
    let (mut samples, mut changed) = (0, 0);
    // Adjacent Gaussian samples share both the tile list and candidate
    // ranges. Limit total expanded probes before allocating device buffers.
    let mut pending = points.as_slice();
    while !pending.is_empty() {
        let mut tiles = Vec::new();
        let mut slots = HashMap::new();
        let mut indices = Vec::new();
        let mut cost = 0;
        for &[x, y] in pending.iter().take(512) {
            ensure!(x < w && y < h, "query point outside canvas");
            let tile = y / SIDE * w.div_ceil(SIDE) + x / SIDE;
            let next = scene.bins[tile].len() + scene.layers.len() + 4;
            if cost > 0 && cost + next > 3_000_000 {
                break;
            }
            cost += next;
            let slot = *slots.entry(tile).or_insert_with(|| {
                tiles.push(tile);
                tiles.len() - 1
            });
            indices.push(slot);
        }
        let (chunk, tail) = pending.split_at(indices.len());
        pending = tail;
        let (ids, mut table) = scene.batch(&tiles, false);
        let mut candidates = Vec::with_capacity(tiles.len());
        for &t in &tiles {
            let mut strokes = Vec::new();
            let mut last = 0..0;
            for &id in &scene.bins[t] {
                // Binning preserved layer and stroke order; dabs from each
                // gesture are contiguous even when a lower layer is revisited.
                if last.contains(&id) {
                    continue;
                }
                let k = endpoints.partition_point(|&end| end <= id);
                last = endpoints[k - 1]..endpoints[k];
                strokes.push(k);
            }
            candidates.push(strokes);
        }
        let mut count = 0;
        for (&[x, y], &slot) in chunk.iter().zip(&indices) {
            let offset = (slot * (scene.layers.len() + 3)) as u32;
            table.extend([x as u32, y as u32, offset, 0, 0]);
            for &k in &candidates[slot] {
                table.extend([x as u32, y as u32, offset, endpoints[k - 1], endpoints[k]]);
            }
            count += 1 + candidates[slot].len();
        }
        let result = gpu.trace(&ids, &table, count)?;
        samples += count;
        let mut colors = result.chunks_exact(4);
        for (&point, &slot) in chunk.iter().zip(&indices) {
            let probes = &candidates[slot];
            let rgba = colors.next().unwrap();
            let mut visible = Vec::new();
            for &number in probes {
                let other = colors.next().unwrap();
                if rgba == other {
                    continue;
                }
                let delta: [i16; 4] =
                    std::array::from_fn(|i| i16::from(rgba[i]) - i16::from(other[i]));
                let peak = delta.iter().map(|x| x.abs()).max().unwrap();
                visible.push((peak, number, delta));
            }
            changed += visible.len();
            visible.sort_unstable_by_key(|&(peak, n, _)| std::cmp::Reverse((peak, n)));
            serde_json::to_writer(
                &mut out,
                &json!({"point":point,"rgba":rgba,"tested":probes.len(),"effects":visible}),
            )?;
            writeln!(out)?;
        }
    }
    out.flush()?;
    Ok(Some((
        pack,
        json!({"points":points.len(),"omissions":samples-points.len(),
        "nonzero":changed,"trace_ms":start.elapsed().as_secs_f64()*1000.}),
    )))
}
