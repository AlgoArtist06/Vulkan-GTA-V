//! Command recording on a second thread (`debug.gta5.record_thread`, on by default; 0 records on the worker).
//!
//! The renderer worker decodes the engine's commands and resolves every draw; about a quarter of its time is the
//! driver recording those draws (vkCmdDrawIndexed, vkCmdBindVertexBuffers, ...). In threaded mode the worker queues
//! each command in order and a recorder thread replays them into the command buffers. The recorder owns every host
//! access to the slot's command pool while it has work: the worker waits for it (`sync`) before it allocates, ends,
//! submits or resets command buffers, and before it destroys anything a queued command could name.
use ash::vk;
use std::sync::mpsc::{channel, Receiver, Sender};
use std::sync::{Arc, Mutex};
use std::thread::JoinHandle;

/// Ops queued before the batch goes to the recorder thread; each hand-off wakes it. 1024 halved the hand-off cost
/// (1.9% of the worker) but did not pass the A/B (evidence/cpu-hillclimb-2026-11-14, MTa).
const BATCH_OPS: usize = 256;

type Call = Box<dyn FnOnce(&ash::Device, vk::CommandBuffer)>;

/// A queued Vulkan call carries plain handles and values; ash structs only hold raw pointers through p_next,
/// which no queued call sets.
struct SendCall(Call);
unsafe impl Send for SendCall {}

enum Op {
    Begin,
    BindPipeline(vk::PipelineBindPoint, vk::Pipeline),
    BindSet { point: vk::PipelineBindPoint, layout: vk::PipelineLayout, index: u32, set: vk::DescriptorSet, offsets: [u32; 2], count: u8 },
    /// Buffers and offsets live in the batch's `vertex` list from `start`.
    BindVertex { first: u32, start: u32, count: u32 },
    BindIndex(vk::Buffer, u64, vk::IndexType),
    Viewport(vk::Viewport),
    Scissor(vk::Rect2D),
    Blend([f32; 4]),
    Stencil(u32),
    Draw([u32; 4]),
    DrawIndexed(u32, u32, u32, i32, u32),
    DrawIndirect { buffer: vk::Buffer, offset: u64, indexed: bool },
    BeginQuery(vk::QueryPool, u32),
    EndQuery(vk::QueryPool, u32),
    EndRenderPass,
    Call(SendCall),
}

#[derive(Default)]
struct Batch {
    ops: Vec<(vk::CommandBuffer, Op)>,
    vertex: Vec<(vk::Buffer, u64)>,
}

struct Thread {
    batch: Batch,
    send: Option<Sender<Batch>>,
    back: Receiver<Batch>,
    spare: Vec<Batch>,
    in_flight: usize,
    error: Arc<Mutex<Option<String>>>,
    handle: Option<JoinHandle<()>>,
}

pub(crate) struct Recorder {
    device: ash::Device,
    thread: Option<Thread>,
}

impl Recorder {
    pub(crate) fn new(device: ash::Device, threaded: bool) -> Self {
        let thread = threaded.then(|| {
            let (send, receive) = channel::<Batch>();
            let (give_back, back) = channel::<Batch>();
            let error = Arc::new(Mutex::new(None));
            let (replay_device, replay_error) = (device.clone(), Arc::clone(&error));
            let handle = std::thread::Builder::new().name("gta5-native-rec".into()).spawn(move || {
                for mut batch in receive {
                    replay(&replay_device, &mut batch, &replay_error);
                    if give_back.send(batch).is_err() { break; }
                }
            }).ok();
            Thread { batch: Batch::default(), send: handle.as_ref().map(|_| send), back, spare: Vec::new(), in_flight: 0, error, handle }
        }).filter(|thread| thread.handle.is_some());
        Self { device, thread }
    }

    pub(crate) fn threaded(&self) -> bool { self.thread.is_some() }

    fn push(&mut self, cb: vk::CommandBuffer, op: Op) {
        let Some(thread) = self.thread.as_mut() else { unreachable!("direct recording runs ops at once") };
        thread.batch.ops.push((cb, op));
        if thread.batch.ops.len() >= BATCH_OPS { self.flush(); }
    }

    /// Hands the queued ops to the recorder thread.
    pub(crate) fn flush(&mut self) {
        let Some(thread) = self.thread.as_mut() else { return };
        if thread.batch.ops.is_empty() { return; }
        while let Ok(batch) = thread.back.try_recv() { thread.in_flight -= 1; thread.spare.push(batch); }
        let next = thread.spare.pop().unwrap_or_default();
        let batch = std::mem::replace(&mut thread.batch, next);
        thread.send.as_ref().expect("recorder thread").send(batch).expect("recorder thread stopped");
        thread.in_flight += 1;
    }

    /// Waits until the recorder thread replayed everything queued; the worker then owns the command pool again.
    pub(crate) fn wait_idle(&mut self) {
        self.flush();
        let Some(thread) = self.thread.as_mut() else { return };
        while thread.in_flight > 0 {
            let batch = thread.back.recv().expect("recorder thread stopped");
            thread.in_flight -= 1;
            thread.spare.push(batch);
        }
    }

    /// `wait_idle`, then the first recording error since the last sync.
    pub(crate) fn sync(&mut self) -> Result<(), String> {
        self.wait_idle();
        match self.thread.as_ref() {
            Some(thread) => thread.error.lock().map_or(Ok(()), |mut error| error.take().map_or(Ok(()), Err)),
            None => Ok(()),
        }
    }

    pub(crate) fn begin(&mut self, cb: vk::CommandBuffer) -> Result<(), vk::Result> {
        if self.threaded() { self.push(cb, Op::Begin); return Ok(()); }
        unsafe { self.device.begin_command_buffer(cb, &begin_info()) }
    }

    /// Any other command, as a closure over owned values.
    pub(crate) fn call(&mut self, cb: vk::CommandBuffer, call: impl FnOnce(&ash::Device, vk::CommandBuffer) + 'static) {
        if self.threaded() { self.push(cb, Op::Call(SendCall(Box::new(call)))); } else { call(&self.device, cb); }
    }

    pub(crate) fn bind_pipeline(&mut self, cb: vk::CommandBuffer, point: vk::PipelineBindPoint, pipeline: vk::Pipeline) {
        if self.threaded() { self.push(cb, Op::BindPipeline(point, pipeline)); } else { unsafe { self.device.cmd_bind_pipeline(cb, point, pipeline) }; }
    }

    pub(crate) fn bind_set(&mut self, cb: vk::CommandBuffer, point: vk::PipelineBindPoint, layout: vk::PipelineLayout, index: u32, set: vk::DescriptorSet, dynamic: &[u32]) {
        if self.threaded() {
            let mut offsets = [0; 2];
            offsets[..dynamic.len()].copy_from_slice(dynamic);
            self.push(cb, Op::BindSet { point, layout, index, set, offsets, count: dynamic.len() as u8 });
        } else { unsafe { self.device.cmd_bind_descriptor_sets(cb, point, layout, index, &[set], dynamic) }; }
    }

    pub(crate) fn bind_vertex_buffers(&mut self, cb: vk::CommandBuffer, first: u32, buffers: &[vk::Buffer], offsets: &[u64]) {
        match self.thread.as_mut() {
            Some(thread) => {
                let start = thread.batch.vertex.len() as u32;
                thread.batch.vertex.extend(buffers.iter().copied().zip(offsets.iter().copied()));
                self.push(cb, Op::BindVertex { first, start, count: buffers.len() as u32 });
            }
            None => unsafe { self.device.cmd_bind_vertex_buffers(cb, first, buffers, offsets) },
        }
    }

    pub(crate) fn bind_index_buffer(&mut self, cb: vk::CommandBuffer, buffer: vk::Buffer, offset: u64, index_type: vk::IndexType) {
        if self.threaded() { self.push(cb, Op::BindIndex(buffer, offset, index_type)); } else { unsafe { self.device.cmd_bind_index_buffer(cb, buffer, offset, index_type) }; }
    }

    pub(crate) fn set_viewport(&mut self, cb: vk::CommandBuffer, viewport: vk::Viewport) {
        if self.threaded() { self.push(cb, Op::Viewport(viewport)); } else { unsafe { self.device.cmd_set_viewport(cb, 0, &[viewport]) }; }
    }

    pub(crate) fn set_scissor(&mut self, cb: vk::CommandBuffer, scissor: vk::Rect2D) {
        if self.threaded() { self.push(cb, Op::Scissor(scissor)); } else { unsafe { self.device.cmd_set_scissor(cb, 0, &[scissor]) }; }
    }

    pub(crate) fn set_blend_constants(&mut self, cb: vk::CommandBuffer, blend: [f32; 4]) {
        if self.threaded() { self.push(cb, Op::Blend(blend)); } else { unsafe { self.device.cmd_set_blend_constants(cb, &blend) }; }
    }

    pub(crate) fn set_stencil_reference(&mut self, cb: vk::CommandBuffer, reference: u32) {
        if self.threaded() { self.push(cb, Op::Stencil(reference)); } else { unsafe { self.device.cmd_set_stencil_reference(cb, vk::StencilFaceFlags::FRONT_AND_BACK, reference) }; }
    }

    pub(crate) fn draw(&mut self, cb: vk::CommandBuffer, vertices: u32, instances: u32, first_vertex: u32, first_instance: u32) {
        if self.threaded() { self.push(cb, Op::Draw([vertices, instances, first_vertex, first_instance])); } else { unsafe { self.device.cmd_draw(cb, vertices, instances, first_vertex, first_instance) }; }
    }

    pub(crate) fn draw_indexed(&mut self, cb: vk::CommandBuffer, indices: u32, instances: u32, first_index: u32, vertex_offset: i32, first_instance: u32) {
        if self.threaded() { self.push(cb, Op::DrawIndexed(indices, instances, first_index, vertex_offset, first_instance)); }
        else { unsafe { self.device.cmd_draw_indexed(cb, indices, instances, first_index, vertex_offset, first_instance) }; }
    }

    pub(crate) fn draw_indirect(&mut self, cb: vk::CommandBuffer, buffer: vk::Buffer, offset: u64, indexed: bool) {
        if self.threaded() { self.push(cb, Op::DrawIndirect { buffer, offset, indexed }); } else { unsafe { indirect(&self.device, cb, buffer, offset, indexed) }; }
    }

    pub(crate) fn begin_query(&mut self, cb: vk::CommandBuffer, pool: vk::QueryPool, index: u32) {
        if self.threaded() { self.push(cb, Op::BeginQuery(pool, index)); } else { unsafe { self.device.cmd_begin_query(cb, pool, index, vk::QueryControlFlags::empty()) }; }
    }

    pub(crate) fn end_query(&mut self, cb: vk::CommandBuffer, pool: vk::QueryPool, index: u32) {
        if self.threaded() { self.push(cb, Op::EndQuery(pool, index)); } else { unsafe { self.device.cmd_end_query(cb, pool, index) }; }
    }

    pub(crate) fn end_render_pass(&mut self, cb: vk::CommandBuffer) {
        if self.threaded() { self.push(cb, Op::EndRenderPass); } else { unsafe { self.device.cmd_end_render_pass(cb) }; }
    }
}

impl Drop for Recorder {
    fn drop(&mut self) {
        self.wait_idle();
        if let Some(thread) = self.thread.as_mut() {
            thread.send = None;
            if let Some(handle) = thread.handle.take() { let _ = handle.join(); }
        }
    }
}

fn begin_info() -> vk::CommandBufferBeginInfo<'static> {
    vk::CommandBufferBeginInfo::default().flags(vk::CommandBufferUsageFlags::ONE_TIME_SUBMIT)
}

unsafe fn indirect(device: &ash::Device, cb: vk::CommandBuffer, buffer: vk::Buffer, offset: u64, indexed: bool) {
    unsafe { if indexed { device.cmd_draw_indexed_indirect(cb, buffer, offset, 1, 20) } else { device.cmd_draw_indirect(cb, buffer, offset, 1, 16) } }
}

fn replay(device: &ash::Device, batch: &mut Batch, error: &Mutex<Option<String>>) {
    let vertex = std::mem::take(&mut batch.vertex);
    for (cb, op) in batch.ops.drain(..) {
        unsafe {
            match op {
                Op::Begin => if let Err(result) = device.begin_command_buffer(cb, &begin_info()) {
                    if let Ok(mut slot) = error.lock() { slot.get_or_insert_with(|| format!("vkBeginCommandBuffer: {result}")); }
                },
                Op::BindPipeline(point, pipeline) => device.cmd_bind_pipeline(cb, point, pipeline),
                Op::BindSet { point, layout, index, set, offsets, count } => device.cmd_bind_descriptor_sets(cb, point, layout, index, &[set], &offsets[..count as usize]),
                Op::BindVertex { first, start, count } => {
                    let mut buffers = [vk::Buffer::null(); 16];
                    let mut offsets = [0u64; 16];
                    for (index, (buffer, offset)) in vertex[start as usize..(start + count) as usize].iter().enumerate() { (buffers[index], offsets[index]) = (*buffer, *offset); }
                    device.cmd_bind_vertex_buffers(cb, first, &buffers[..count as usize], &offsets[..count as usize]);
                }
                Op::BindIndex(buffer, offset, index_type) => device.cmd_bind_index_buffer(cb, buffer, offset, index_type),
                Op::Viewport(viewport) => device.cmd_set_viewport(cb, 0, &[viewport]),
                Op::Scissor(scissor) => device.cmd_set_scissor(cb, 0, &[scissor]),
                Op::Blend(blend) => device.cmd_set_blend_constants(cb, &blend),
                Op::Stencil(reference) => device.cmd_set_stencil_reference(cb, vk::StencilFaceFlags::FRONT_AND_BACK, reference),
                Op::Draw([vertices, instances, first_vertex, first_instance]) => device.cmd_draw(cb, vertices, instances, first_vertex, first_instance),
                Op::DrawIndexed(indices, instances, first_index, vertex_offset, first_instance) => device.cmd_draw_indexed(cb, indices, instances, first_index, vertex_offset, first_instance),
                Op::DrawIndirect { buffer, offset, indexed } => indirect(device, cb, buffer, offset, indexed),
                Op::BeginQuery(pool, index) => device.cmd_begin_query(cb, pool, index, vk::QueryControlFlags::empty()),
                Op::EndQuery(pool, index) => device.cmd_end_query(cb, pool, index),
                Op::EndRenderPass => device.cmd_end_render_pass(cb),
                Op::Call(SendCall(call)) => call(device, cb),
            }
        }
    }
    batch.vertex = vertex;
    batch.vertex.clear();
}
