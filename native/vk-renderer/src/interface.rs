//! The user-defined interface between a vertex shader's outputs and a pixel shader's inputs.
//!
//! Vulkan requires every location and component a pixel shader reads to be written by the
//! vertex shader, with the same component type (VUID-RuntimeSpirv-OpEntryPoint-08743 and the
//! interface matching rules). D3D shaders translated stage by stage can break that: a pixel
//! shader may read a register the vertex shader never writes, read more components of it, or
//! read it as integers where the vertex shader wrote floats. Most drivers accept such a pair.
//! Some Adreno drivers refuse to link it ("Failed to link shaders", VK_ERROR_UNKNOWN).
//!
//! `mismatch` finds such a pair from both stages' reflection, and `conform` rewrites the vertex
//! shader so its outputs cover exactly what the pixel shader reads: a missing location is written
//! as zero, a narrower one is padded with zeros, and a different component type is bitcast (D3D
//! registers are untyped 32-bit values).

use naga::{Binding, Expression, Interpolation, Module, Sampling, Scalar, ScalarKind, ShaderStage, Span, Statement, StructMember, Type, TypeInner, VectorSize};

/// One `@location` of a vertex output or pixel input.
#[derive(Clone, Copy, Debug, Eq, Hash, PartialEq, serde::Serialize, serde::Deserialize)]
pub struct Varying {
    pub location: u32,
    /// 0 sint, 1 uint, 2 float, 3 bool.
    pub kind: u8,
    /// Bytes per component.
    pub width: u8,
    /// 1 for a scalar, 2 to 4 for a vector.
    pub components: u8,
    /// 0 none, 1 perspective, 2 linear, 3 flat, 4 per-vertex.
    pub interpolation: u8,
    /// 0 none, 1 center, 2 centroid, 3 sample, 4 first, 5 either.
    pub sampling: u8,
}

/// The vertex outputs (stage 0) or pixel inputs (stage 1) of a WGSL shader's `main`, by location.
pub fn varyings(source: &str, stage: u32) -> Result<Vec<Varying>, String> {
    let module = naga::front::wgsl::parse_str(source).map_err(|error| error.emit_to_string(source))?;
    Ok(module_varyings(&module, stage))
}

pub(crate) fn module_varyings(module: &Module, stage: u32) -> Vec<Varying> {
    let wanted = match stage { 0 => ShaderStage::Vertex, 1 => ShaderStage::Fragment, _ => return Vec::new() };
    let Some(entry) = module.entry_points.iter().find(|entry| entry.stage == wanted && entry.name == "main") else { return Vec::new() };
    let mut out = Vec::new();
    let mut visit = |ty: naga::Handle<Type>, binding: Option<&Binding>| match (&module.types[ty].inner, binding) {
        (TypeInner::Struct { members, .. }, None) => {
            for member in members { if let Some(varying) = varying(module, member.ty, member.binding.as_ref()) { out.push(varying); } }
        }
        (_, binding) => { if let Some(varying) = varying(module, ty, binding) { out.push(varying); } }
    };
    if stage == 0 {
        if let Some(result) = &entry.function.result { visit(result.ty, result.binding.as_ref()); }
    } else {
        for argument in &entry.function.arguments { visit(argument.ty, argument.binding.as_ref()); }
    }
    out.sort_by_key(|varying| varying.location);
    out
}

fn varying(module: &Module, ty: naga::Handle<Type>, binding: Option<&Binding>) -> Option<Varying> {
    let Some(Binding::Location { location, interpolation, sampling, .. }) = binding else { return None };
    let (scalar, components) = match module.types[ty].inner {
        TypeInner::Scalar(scalar) => (scalar, 1),
        TypeInner::Vector { size, scalar } => (scalar, size as u8),
        _ => return None,
    };
    Some(Varying {
        location: *location, kind: kind_code(scalar.kind)?, width: scalar.width, components,
        interpolation: match interpolation { None => 0, Some(Interpolation::Perspective) => 1, Some(Interpolation::Linear) => 2, Some(Interpolation::Flat) => 3, Some(Interpolation::PerVertex) => 4 },
        sampling: match sampling { None => 0, Some(Sampling::Center) => 1, Some(Sampling::Centroid) => 2, Some(Sampling::Sample) => 3, Some(Sampling::First) => 4, Some(Sampling::Either) => 5 },
    })
}

fn kind_code(kind: ScalarKind) -> Option<u8> {
    match kind { ScalarKind::Sint => Some(0), ScalarKind::Uint => Some(1), ScalarKind::Float => Some(2), ScalarKind::Bool => Some(3), _ => None }
}

fn scalar_of(varying: &Varying) -> Scalar {
    let kind = match varying.kind { 0 => ScalarKind::Sint, 1 => ScalarKind::Uint, 3 => ScalarKind::Bool, _ => ScalarKind::Float };
    Scalar { kind, width: varying.width }
}

/// Whether the vertex outputs fail to cover what the pixel shader reads: a location it does not
/// write, fewer components than are read, or another component type. Returns the pixel inputs
/// the vertex shader must be conformed to, or `None` when the pair already links by the rules.
pub fn mismatch(vertex_outputs: &[Varying], pixel_inputs: &[Varying]) -> Option<Vec<Varying>> {
    let broken = pixel_inputs.iter().any(|input| match vertex_outputs.iter().find(|output| output.location == input.location) {
        None => true,
        Some(output) => output.kind != input.kind || output.width != input.width || output.components < input.components,
    });
    broken.then(|| pixel_inputs.to_vec())
}

fn vector_size(components: u8) -> Option<VectorSize> {
    match components { 2 => Some(VectorSize::Bi), 3 => Some(VectorSize::Tri), 4 => Some(VectorSize::Quad), _ => None }
}

fn type_of(module: &mut Module, scalar: Scalar, components: u8) -> naga::Handle<Type> {
    let inner = match vector_size(components) { Some(size) => TypeInner::Vector { size, scalar }, None => TypeInner::Scalar(scalar) };
    module.types.insert(Type { name: None, inner }, Span::UNDEFINED)
}

/// How one member of the new vertex output struct gets its value from the old result.
enum Source {
    /// The old member at this index, unchanged.
    Keep(u32),
    /// The old result itself: a vertex shader that returns only the position, not a struct.
    Whole,
    /// The old member at this index, bitcast to `kind` if set, then padded with `pad` zeros of
    /// `zero` type into a value of type `ty`.
    Convert { index: u32, kind: Option<ScalarKind>, pad: u8, zero: naga::Handle<Type>, ty: naga::Handle<Type> },
    /// A location the vertex shader never wrote: zero of this type.
    Zero(naga::Handle<Type>),
}

/// Rewrites the vertex `main` of `module` so its outputs cover every pixel input in `inputs`.
/// Returns whether anything changed.
pub fn conform(module: &mut Module, inputs: &[Varying]) -> Result<bool, String> {
    let entry_index = module.entry_points.iter().position(|entry| entry.stage == ShaderStage::Vertex && entry.name == "main")
        .ok_or("vertex shader has no main entry point")?;
    let result = module.entry_points[entry_index].function.result.clone().ok_or("vertex main returns nothing")?;
    // Stencil and shadow vertex shaders return only `@builtin(position)`: it becomes the struct's first member.
    let bare = !matches!(module.types[result.ty].inner, TypeInner::Struct { .. });
    let old_members = match &module.types[result.ty].inner {
        TypeInner::Struct { members, .. } => members.clone(),
        _ if matches!(result.binding, Some(Binding::BuiltIn(_))) => vec![StructMember { name: Some("position".into()), ty: result.ty, binding: result.binding.clone(), offset: 0 }],
        _ => return Err("vertex main returns neither an output struct nor a builtin".into()),
    };

    let mut members: Vec<(StructMember, Source)> = Vec::new();
    let mut changed = false;
    for (index, member) in old_members.iter().enumerate() {
        let index = index as u32;
        let location = match member.binding { Some(Binding::Location { location, .. }) => Some(location), _ => None };
        let input = location.and_then(|location| inputs.iter().find(|input| input.location == location));
        let (Some(input), Some(output)) = (input, varying(module, member.ty, member.binding.as_ref())) else {
            members.push((member.clone(), if bare { Source::Whole } else { Source::Keep(index) }));
            continue;
        };
        let same_type = output.kind == input.kind && output.width == input.width;
        let components = output.components.max(input.components);
        let mut binding = member.binding.clone();
        if let Some(Binding::Location { interpolation, sampling, .. }) = binding.as_mut() {
            (*interpolation, *sampling) = location_qualifiers(input);
        }
        if same_type && components == output.components {
            members.push((StructMember { binding, ..member.clone() }, Source::Keep(index)));
            continue;
        }
        changed = true;
        let scalar = scalar_of(input);
        let ty = type_of(module, scalar, components);
        let kind = (!same_type).then_some(scalar.kind);
        let zero = type_of(module, scalar, 1);
        members.push((StructMember { name: member.name.clone(), ty, binding, offset: 0 },
            Source::Convert { index, kind, pad: components - output.components, zero, ty }));
    }
    for input in inputs {
        let written = old_members.iter().any(|member| matches!(member.binding, Some(Binding::Location { location, .. }) if location == input.location));
        if written { continue; }
        changed = true;
        let ty = type_of(module, scalar_of(input), input.components);
        let (interpolation, sampling) = location_qualifiers(input);
        members.push((StructMember { name: Some(format!("conform_{}", input.location)), ty,
            binding: Some(Binding::Location { location: input.location, interpolation, sampling, blend_src: None, per_primitive: false }), offset: 0 }, Source::Zero(ty)));
    }
    if !changed { return Ok(false); }

    // Lay the new struct out like any other: each member at its alignment, the span rounded up.
    let mut layouter = naga::proc::Layouter::default();
    layouter.update(module.to_ctx()).map_err(|error| format!("layout: {error}"))?;
    let (mut offset, mut alignment) = (0u32, naga::proc::Alignment::ONE);
    for (member, _) in members.iter_mut() {
        let layout = layouter[member.ty];
        member.offset = layout.alignment.round_up(offset);
        offset = member.offset + layout.size;
        alignment = alignment.max(layout.alignment);
    }
    let span = alignment.round_up(offset);
    let old_name = module.types[result.ty].name.clone().unwrap_or_else(|| "VertexOutput".into());
    let struct_ty = module.types.insert(Type { name: Some(format!("{old_name}_conformed")),
        inner: TypeInner::Struct { members: members.iter().map(|(member, _)| member.clone()).collect(), span } }, Span::UNDEFINED);
    let sources: Vec<Source> = members.into_iter().map(|(_, source)| source).collect();

    let entry = &mut module.entry_points[entry_index];
    entry.function.result = Some(naga::FunctionResult { ty: struct_ty, binding: None });
    let function = &mut entry.function;
    let body = std::mem::take(&mut function.body);
    function.body = rewrite_returns(body, function, struct_ty, &sources);
    Ok(true)
}

fn location_qualifiers(input: &Varying) -> (Option<Interpolation>, Option<Sampling>) {
    let interpolation = match input.interpolation { 1 => Some(Interpolation::Perspective), 2 => Some(Interpolation::Linear), 3 => Some(Interpolation::Flat), 4 => Some(Interpolation::PerVertex), _ => None };
    let sampling = match input.sampling { 1 => Some(Sampling::Center), 2 => Some(Sampling::Centroid), 3 => Some(Sampling::Sample), 4 => Some(Sampling::First), 5 => Some(Sampling::Either), _ => None };
    // Integers can only be passed flat; the front end defaults floats to perspective-center.
    match (input.kind, interpolation) {
        (0 | 1, _) => (Some(Interpolation::Flat), sampling.filter(|_| interpolation == Some(Interpolation::Flat))),
        (_, None) => (Some(Interpolation::Perspective), Some(Sampling::Center)),
        _ => (interpolation, sampling),
    }
}

fn rewrite_returns(block: naga::Block, function: &mut naga::Function, struct_ty: naga::Handle<Type>, sources: &[Source]) -> naga::Block {
    let mut out = naga::Block::with_capacity(block.len());
    for (statement, span) in block.span_into_iter() {
        let statement = match statement {
            Statement::Return { value: Some(value) } => {
                let (emit, composed) = compose(function, value, struct_ty, sources);
                if let Some(emit) = emit { out.push(emit, span); }
                Statement::Return { value: Some(composed) }
            }
            Statement::Block(inner) => Statement::Block(rewrite_returns(inner, function, struct_ty, sources)),
            Statement::If { condition, accept, reject } => Statement::If { condition,
                accept: rewrite_returns(accept, function, struct_ty, sources), reject: rewrite_returns(reject, function, struct_ty, sources) },
            Statement::Switch { selector, cases } => Statement::Switch { selector, cases: cases.into_iter()
                .map(|case| naga::SwitchCase { body: rewrite_returns(case.body, function, struct_ty, sources), ..case }).collect() },
            Statement::Loop { body, continuing, break_if } => Statement::Loop {
                body: rewrite_returns(body, function, struct_ty, sources), continuing: rewrite_returns(continuing, function, struct_ty, sources), break_if },
            other => other,
        };
        out.push(statement, span);
    }
    out
}

/// The new output struct built from the old result `value`, and the `Emit` that evaluates it.
fn compose(function: &mut naga::Function, value: naga::Handle<Expression>, struct_ty: naga::Handle<Type>, sources: &[Source]) -> (Option<Statement>, naga::Handle<Expression>) {
    let expressions = &mut function.expressions;
    // Zero values are constant expressions: they are never emitted, so they go before the emitted range.
    let zeros: Vec<Option<naga::Handle<Expression>>> = sources.iter().map(|source| match source {
        Source::Zero(ty) => Some(expressions.append(Expression::ZeroValue(*ty), Span::UNDEFINED)),
        Source::Convert { pad, zero, .. } if *pad > 0 => Some(expressions.append(Expression::ZeroValue(*zero), Span::UNDEFINED)),
        _ => None,
    }).collect();
    let start = expressions.len();
    let mut components = Vec::with_capacity(sources.len());
    for (source, zero) in sources.iter().zip(zeros) {
        components.push(match source {
            Source::Keep(index) => expressions.append(Expression::AccessIndex { base: value, index: *index }, Span::UNDEFINED),
            Source::Whole => value,
            Source::Zero(_) => zero.expect("zero member"),
            Source::Convert { index, kind, pad, ty, .. } => {
                let mut member = expressions.append(Expression::AccessIndex { base: value, index: *index }, Span::UNDEFINED);
                if let Some(kind) = kind { member = expressions.append(Expression::As { expr: member, kind: *kind, convert: None }, Span::UNDEFINED); }
                if *pad > 0 {
                    let mut parts = vec![member];
                    parts.extend(std::iter::repeat_n(zero.expect("padding zero"), usize::from(*pad)));
                    member = expressions.append(Expression::Compose { ty: *ty, components: parts }, Span::UNDEFINED);
                }
                member
            }
        });
    }
    let composed = expressions.append(Expression::Compose { ty: struct_ty, components }, Span::UNDEFINED);
    let emitted = expressions.range_from(start);
    (Some(Statement::Emit(emitted)), composed)
}

#[cfg(test)]
mod tests {
    use super::*;

    const PIXEL: &str = "
struct PsIn { @builtin(position) pos: vec4<f32>, @location(0) uv: vec4<f32>, @location(2) tint: vec4<f32>, @location(3) @interpolate(flat) id: vec2<u32> }
@fragment fn main(input: PsIn) -> @location(0) vec4<f32> { return input.uv + input.tint + vec4<f32>(vec2<f32>(input.id), 0.0, 0.0); }";

    // Writes uv as vec2 (narrower), never writes location 2, writes location 3 as floats.
    const VERTEX: &str = "
struct VsOut { @builtin(position) pos: vec4<f32>, @location(0) uv: vec2<f32>, @location(1) extra: vec4<f32>, @location(3) id: vec2<f32> }
fn main_inner(v: vec4<f32>) -> VsOut {
  if (v.x > 0.0) { return VsOut(v, v.xy, v, v.zw); }
  return VsOut(v.wzyx, v.yx, v, v.xy);
}
@vertex fn main(@location(0) v: vec4<f32>) -> VsOut { let o = main_inner(v); if (v.y > 1.0) { return o; } return VsOut(o.pos, o.uv, o.extra, o.id); }";

    #[test]
    fn finds_the_mismatch() {
        let outputs = varyings(VERTEX, 0).unwrap();
        let inputs = varyings(PIXEL, 1).unwrap();
        assert_eq!(outputs.iter().map(|v| v.location).collect::<Vec<_>>(), [0, 1, 3]);
        assert_eq!(inputs.iter().map(|v| v.location).collect::<Vec<_>>(), [0, 2, 3]);
        assert!(mismatch(&outputs, &inputs).is_some());
        assert!(mismatch(&inputs, &inputs).is_none());
        // Extra vertex outputs and wider vertex outputs are allowed.
        let wide: Vec<Varying> = inputs.iter().map(|v| Varying { components: 4, ..*v }).chain([Varying { location: 9, ..inputs[0] }]).collect();
        assert!(mismatch(&wide, &inputs).is_none());
    }

    #[test]
    fn conformed_vertex_covers_the_pixel_inputs() {
        let inputs = varyings(PIXEL, 1).unwrap();
        let mut module = naga::front::wgsl::parse_str(VERTEX).unwrap();
        assert!(conform(&mut module, &inputs).unwrap());
        let info = naga::valid::Validator::new(naga::valid::ValidationFlags::all(), naga::valid::Capabilities::all()).validate(&module)
            .unwrap_or_else(|error| panic!("{error:?}"));
        let outputs = module_varyings(&module, 0);
        assert!(mismatch(&outputs, &inputs).is_none(), "{outputs:?}");
        // Location 1 (unread) stays; 3 is now flat u32.
        assert!(outputs.iter().any(|v| v.location == 1));
        let id = outputs.iter().find(|v| v.location == 3).unwrap();
        assert_eq!((id.kind, id.interpolation), (1, 3));
        let pipeline = naga::back::spv::PipelineOptions { shader_stage: ShaderStage::Vertex, entry_point: "main".into() };
        let words = naga::back::spv::write_vec(&module, &info, &naga::back::spv::Options::default(), Some(&pipeline)).unwrap();
        assert_eq!(words[0], 0x07230203);
        // Conforming again changes nothing.
        assert!(!conform(&mut module, &inputs).unwrap());
    }

    #[test]
    fn position_only_vertex_is_conformed() {
        // Stencil and shadow vertex shaders return only the position, not an output struct.
        let inputs = varyings(PIXEL, 1).unwrap();
        let vertex = "@vertex fn main(@location(0) v: vec4<f32>) -> @builtin(position) vec4<f32> { if (v.x > 0.0) { return v; } return v.wzyx; }";
        assert!(mismatch(&varyings(vertex, 0).unwrap(), &inputs).is_some());
        let mut module = naga::front::wgsl::parse_str(vertex).unwrap();
        assert!(conform(&mut module, &inputs).unwrap());
        let info = naga::valid::Validator::new(naga::valid::ValidationFlags::all(), naga::valid::Capabilities::all()).validate(&module)
            .unwrap_or_else(|error| panic!("{error:?}"));
        assert!(mismatch(&module_varyings(&module, 0), &inputs).is_none());
        let pipeline = naga::back::spv::PipelineOptions { shader_stage: ShaderStage::Vertex, entry_point: "main".into() };
        naga::back::spv::write_vec(&module, &info, &naga::back::spv::Options::default(), Some(&pipeline)).unwrap();
    }

    #[test]
    fn matching_pair_is_left_alone() {
        let inputs = varyings(PIXEL, 1).unwrap();
        let vertex = "
struct VsOut { @builtin(position) pos: vec4<f32>, @location(0) uv: vec4<f32>, @location(2) tint: vec4<f32>, @location(3) @interpolate(flat) id: vec2<u32> }
@vertex fn main(@location(0) v: vec4<f32>) -> VsOut { return VsOut(v, v, v, vec2<u32>(1u, 2u)); }";
        assert!(mismatch(&varyings(vertex, 0).unwrap(), &inputs).is_none());
        let mut module = naga::front::wgsl::parse_str(vertex).unwrap();
        assert!(!conform(&mut module, &inputs).unwrap());
    }
}
