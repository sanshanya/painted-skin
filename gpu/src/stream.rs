//! Private local pipe. A clean EOF between frames ends the session.
//! Lengths of JSON and binary payloads are little-endian uint32s in both directions.
use super::{Dab, Scene, Score, device::Painter};
use anyhow::{Result, ensure};
use bytemuck::Zeroable;
use serde_json::json;
use std::io::{self, BufRead, Read, Write};
use std::time::Instant;

fn size(input: &mut impl Read) -> Result<usize> {
    let mut bytes = [0u8; 4];
    input.read_exact(&mut bytes)?;
    Ok(u32::from_le_bytes(bytes) as usize)
}

fn read(input: &mut impl Read) -> Result<(Score, Vec<Dab>)> {
    let head = size(input)?;
    let len = size(input)?;
    ensure!((1..=8 * 1024 * 1024).contains(&head), "invalid score size");
    ensure!(
        len.is_multiple_of(48) && len <= 128 * 1024 * 1024,
        "invalid dab size"
    );
    let mut json = vec![0u8; head];
    input.read_exact(&mut json)?;
    let score: Score = serde_json::from_slice(&json)?;
    let mut raw = vec![[0f32; 12]; len / 48];
    input.read_exact(bytemuck::cast_slice_mut(&mut raw))?;
    let dabs = raw.into_iter().map(Dab::from_tap).collect::<Result<_>>()?;
    Ok((score, dabs))
}

pub fn run() -> Result<()> {
    let mut stdin = io::stdin().lock();
    let mut stdout = io::stdout().lock();
    let mut worker: Option<Painter> = None;
    while !stdin.fill_buf()?.is_empty() {
        let (score, mut dabs) = read(&mut stdin)?;
        let start = Instant::now();
        let count = dabs.len();
        let scene = Scene::build(&score, &dabs, None)?;
        let bin_ms = start.elapsed().as_secs_f64() * 1e3;
        if dabs.is_empty() {
            dabs.push(Dab::zeroed());
        }
        let gpu = if let Some(gpu) = &mut worker {
            gpu.reload(&dabs, &scene.layers)?;
            gpu
        } else {
            worker.insert(pollster::block_on(Painter::new(&dabs, &scene.layers))?)
        };
        drop(dabs);
        let mut pixels = vec![0u8; scene.size[0] * scene.size[1] * 4];
        let all: Vec<_> = (0..scene.bins.len()).collect();
        let ms = scene.render(gpu, &all, false, &mut pixels)?;
        let info = serde_json::to_vec(&json!({"adapter":gpu.name,"size":score.size,
            "strokes":score.strokes.len(),"dabs":count,"tiles":scene.bins.len(),
            "bin_ms":bin_ms, "full_ms":ms}))?;
        stdout.write_all(&(info.len() as u32).to_le_bytes())?;
        stdout.write_all(&(pixels.len() as u32).to_le_bytes())?;
        stdout.write_all(&info)?;
        stdout.write_all(&pixels)?;
        stdout.flush()?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::read;
    #[test]
    fn malformed_frame_lengths_fail_before_allocation() {
        for packet in [
            [0, 0, 0, 0, 0, 0, 0, 0],
            [1, 0, 0, 0, 1, 0, 0, 0],
            [1, 0, 0, 0, 0, 0, 0, 240],
            [255; 8],
        ] {
            assert!(read(&mut &packet[..]).is_err());
        }
        assert!(read(&mut &[1, 0, 0][..]).is_err());
    }
}
