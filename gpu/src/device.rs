use anyhow::{Result, ensure};
use wgpu::{self as w, util::DeviceExt};

pub struct Painter {
    device: w::Device,
    queue: w::Queue,
    pipeline: w::ComputePipeline,
    trace: w::ComputePipeline,
    dabs: w::Buffer,
    layers: w::Buffer,
    pub name: String,
}

fn storage(device: &w::Device, data: &[u8]) -> Result<w::Buffer> {
    ensure!(
        data.len() <= device.limits().max_storage_buffer_binding_size as usize,
        "preview storage exceeds GPU buffer limit; use CPU replay"
    );
    Ok(device.create_buffer_init(&w::util::BufferInitDescriptor {
        label: None,
        contents: data,
        usage: w::BufferUsages::STORAGE,
    }))
}

impl Painter {
    pub async fn new(brushes: &[super::Dab], layers: &[[f32; 2]]) -> Result<Self> {
        let adapter = w::Instance::default()
            .request_adapter(&Default::default())
            .await?;
        let info = adapter.get_info();
        let name = format!("{} / {:?}", info.name, info.backend);
        let (device, queue) = adapter
            .request_device(&w::DeviceDescriptor::default())
            .await?;
        device.push_error_scope(w::ErrorFilter::Validation);
        let shader = device.create_shader_module(w::include_wgsl!("paint.wgsl"));
        let compile = |entry| {
            device.create_compute_pipeline(&w::ComputePipelineDescriptor {
                label: Some("painted skin"),
                layout: None,
                module: &shader,
                entry_point: Some(entry),
                compilation_options: Default::default(),
                cache: None,
            })
        };
        let pipeline = compile("paint");
        let trace = compile("trace");
        if let Some(e) = device.pop_error_scope().await {
            anyhow::bail!("{e}");
        }
        let dabs = storage(&device, bytemuck::cast_slice(brushes))?;
        let layers = storage(&device, bytemuck::cast_slice(layers))?;
        Ok(Self {
            device,
            queue,
            pipeline,
            trace,
            dabs,
            layers,
            name,
        })
    }

    /// Replace the brush inputs. No output tiles survive a frame boundary.
    pub fn reload(&mut self, brushes: &[super::Dab], layers: &[[f32; 2]]) -> Result<()> {
        let dabs = storage(&self.device, bytemuck::cast_slice(brushes))?;
        let layers = storage(&self.device, bytemuck::cast_slice(layers))?;
        self.dabs = dabs;
        self.layers = layers;
        Ok(())
    }

    pub fn paint(&self, indices: &[u32], table: &[u32], tiles: usize) -> Result<Vec<u8>> {
        self.dispatch(
            &self.pipeline,
            indices,
            table,
            tiles,
            tiles * super::SIDE * super::SIDE,
        )
    }

    pub fn trace(&self, indices: &[u32], table: &[u32], samples: usize) -> Result<Vec<u8>> {
        self.dispatch(&self.trace, indices, table, samples.div_ceil(64), samples)
    }

    fn dispatch(
        &self,
        pipeline: &w::ComputePipeline,
        indices: &[u32],
        table: &[u32],
        groups: usize,
        samples: usize,
    ) -> Result<Vec<u8>> {
        let d = &self.device;
        ensure!(
            groups <= d.limits().max_compute_workgroups_per_dimension as usize,
            "GPU batch too large"
        );
        let ids = storage(d, bytemuck::cast_slice(indices))?;
        let offsets = storage(d, bytemuck::cast_slice(table))?;
        let size = (samples * 4) as u64;
        let buffer = |usage| {
            d.create_buffer(&w::BufferDescriptor {
                label: None,
                size,
                usage,
                mapped_at_creation: false,
            })
        };
        let output = buffer(w::BufferUsages::STORAGE | w::BufferUsages::COPY_SRC);
        let read = buffer(w::BufferUsages::COPY_DST | w::BufferUsages::MAP_READ);
        let entries: Vec<_> = [&self.dabs, &ids, &offsets, &self.layers, &output]
            .into_iter()
            .enumerate()
            .map(|(i, b)| w::BindGroupEntry {
                binding: i as u32,
                resource: b.as_entire_binding(),
            })
            .collect();
        let bind = d.create_bind_group(&w::BindGroupDescriptor {
            label: None,
            layout: &pipeline.get_bind_group_layout(0),
            entries: &entries,
        });
        let mut encoder = d.create_command_encoder(&Default::default());
        {
            let mut pass = encoder.begin_compute_pass(&Default::default());
            pass.set_pipeline(pipeline);
            pass.set_bind_group(0, &bind, &[]);
            pass.dispatch_workgroups(groups as u32, 1, 1);
        }
        encoder.copy_buffer_to_buffer(&output, 0, &read, 0, size);
        self.queue.submit([encoder.finish()]);
        let (tx, rx) = std::sync::mpsc::channel();
        read.slice(..).map_async(w::MapMode::Read, move |r| {
            let _ = tx.send(r);
        });
        d.poll(w::PollType::wait_indefinitely())?;
        rx.recv()??;
        Ok(read.slice(..).get_mapped_range().to_vec())
    }
}
