//! DXVK's SPIR-V for a D3D shader (`native/dxbc-spirv`, DXVK 2.6.2's DXBC compiler) moved onto the descriptor
//! layout the renderer builds for the same shader's WGSL: textures and samplers into the stage's set at their D3D
//! slot, and every constant buffer into the stage's packed block (set 2) at the offset `pack_uniforms` gave it.
//! DXVK numbers bindings by D3D slot plus 160 per stage (pixel 0, vertex 1) and gives each constant buffer its own
//! struct type, so the move only rewrites decorations. A dynamically indexed constant buffer, which DXVK declares
//! with D3D's 4096-register maximum, gets an array of its declared size, as the WGSL block has.
//!
//! Every varying (vertex output, pixel input with a location) becomes four components wide, as naga's are.
//! DXVK declares each at its D3D signature width, and Qualcomm's driver hangs the GPU when a pixel input is
//! narrower than the vertex output at its location (`evidence/dxvk-shaders-2026-11-17`, rows HANG4-HANG5).

use std::collections::HashMap;

use crate::shader::{BindingKind, PackMember, ShaderReflection};

const MAGIC: u32 = 0x0723_0203;
const OP_TYPE_FLOAT: u32 = 22;
const OP_TYPE_VECTOR: u32 = 23;
const OP_TYPE_ARRAY: u32 = 28;
const OP_TYPE_STRUCT: u32 = 30;
const OP_TYPE_POINTER: u32 = 32;
const OP_CONSTANT: u32 = 43;
const OP_CONSTANT_NULL: u32 = 46;
const OP_VARIABLE: u32 = 59;
const OP_LOAD: u32 = 61;
const OP_STORE: u32 = 62;
const OP_VECTOR_SHUFFLE: u32 = 79;
const OP_COMPOSITE_CONSTRUCT: u32 = 80;
const OP_COMPOSITE_EXTRACT: u32 = 81;
const OP_DECORATE: u32 = 71;
const OP_MEMBER_DECORATE: u32 = 72;
const DECORATION_ARRAY_STRIDE: u32 = 6;
const DECORATION_LOCATION: u32 = 30;
const DECORATION_BINDING: u32 = 33;
const DECORATION_SET: u32 = 34;
const DECORATION_OFFSET: u32 = 35;
const STORAGE_INPUT: u32 = 1;
const STORAGE_UNIFORM: u32 = 2;
const STORAGE_OUTPUT: u32 = 3;
const D3D_MAX_REGISTERS: u32 = 4096;

fn instruction(op: u32, operands: &[u32]) -> Vec<u32> {
    let mut words = vec![((operands.len() as u32 + 1) << 16) | op];
    words.extend_from_slice(operands);
    words
}

pub fn remap(code: &[u32], stage: u32, pack: Option<&[PackMember]>, reflection: &ShaderReflection) -> Result<Vec<u32>, String> {
    if code.len() < 5 || code[0] != MAGIC { return Err("not SPIR-V".into()); }
    let base = match stage { 0 => 160, 1 => 0, _ => return Err("only vertex and pixel shaders take the DXVK path".into()) };
    let mut words = code.to_vec();
    let (mut set_at, mut binding_at, mut member0_offset_at) = (HashMap::new(), HashMap::new(), HashMap::new());
    let (mut variables, mut pointers, mut structs, mut arrays, mut constants) = (HashMap::new(), HashMap::new(), HashMap::new(), HashMap::new(), HashMap::new());
    let mut stride_at = HashMap::new();
    let mut at = 5;
    while at < words.len() {
        let (op, count) = (words[at] & 0xffff, (words[at] >> 16) as usize);
        if count == 0 || at + count > words.len() { return Err(format!("malformed instruction at word {at}")); }
        let w = &words[at..at + count];
        match op {
            OP_TYPE_ARRAY if count == 4 => { arrays.insert(w[1], (w[2], w[3])); }
            OP_TYPE_STRUCT if count >= 3 => { structs.insert(w[1], (w[2], at)); }
            OP_TYPE_POINTER if count == 4 => { pointers.insert(w[1], (w[2], w[3])); }
            OP_CONSTANT if count == 4 => { constants.insert(w[2], (w[1], w[3])); }
            OP_VARIABLE if count >= 4 => { variables.insert(w[2], w[1]); }
            OP_DECORATE if count == 4 && w[2] == DECORATION_SET => { set_at.insert(w[1], at + 3); }
            OP_DECORATE if count == 4 && w[2] == DECORATION_BINDING => { binding_at.insert(w[1], at + 3); }
            OP_DECORATE if count == 4 && w[2] == DECORATION_ARRAY_STRIDE => { stride_at.insert(w[1], at + count); }
            OP_MEMBER_DECORATE if count == 5 && w[2] == 0 && w[3] == DECORATION_OFFSET => { member0_offset_at.insert(w[1], at + 4); }
            _ => {}
        }
        at += count;
    }
    let mut bound = words[3];
    let mut inserts: Vec<(usize, Vec<u32>)> = Vec::new();
    let mut blocks_seen = Vec::new();
    for (variable, &binding_word) in &binding_at {
        let set_word = *set_at.get(variable).ok_or("binding without a descriptor set")?;
        let slot = words[binding_word].checked_sub(base).filter(|slot| *slot < 160).ok_or_else(|| format!("binding {} is outside the stage's range", words[binding_word]))?;
        let pointer = variables.get(variable).ok_or("decorated binding is not a variable")?;
        let &(class, pointee) = pointers.get(pointer).ok_or("variable type is not a pointer")?;
        if class == STORAGE_UNIFORM {
            let member = pack.and_then(|pack| pack.iter().find(|member| member.binding == slot))
                .ok_or_else(|| format!("constant buffer {slot} is not in the WGSL packed block"))?;
            let &(array, struct_at) = structs.get(&pointee).ok_or_else(|| format!("constant buffer {slot} is not a struct"))?;
            let &(element, length) = arrays.get(&array).ok_or_else(|| format!("constant buffer {slot} is not a struct of one array"))?;
            let &(uint, registers) = constants.get(&length).ok_or_else(|| format!("constant buffer {slot} has no constant length"))?;
            let declared = u32::try_from(member.size / 16).ok().filter(|n| u64::from(*n) * 16 == member.size && *n > 0)
                .ok_or_else(|| format!("constant buffer {slot}: WGSL packs {} bytes, not whole registers", member.size))?;
            if registers != declared {
                if registers != D3D_MAX_REGISTERS || declared > registers { return Err(format!("constant buffer {slot}: {registers} registers, WGSL packs {declared}")); }
                let stride = *stride_at.get(&array).ok_or("constant buffer array has no stride")?;
                let (count, sized) = (bound, bound + 1);
                bound += 2;
                inserts.push((stride, instruction(OP_DECORATE, &[sized, DECORATION_ARRAY_STRIDE, 16])));
                inserts.push((struct_at, [instruction(OP_CONSTANT, &[uint, count, declared]), instruction(OP_TYPE_ARRAY, &[sized, element, count])].concat()));
                words[struct_at + 2] = sized;
            }
            if blocks_seen.contains(&pointee) { return Err(format!("constant buffer {slot} shares its block type")); }
            blocks_seen.push(pointee);
            let offset_word = *member0_offset_at.get(&pointee).ok_or("constant buffer block has no member offset")?;
            words[offset_word] = u32::try_from(member.offset).map_err(|_| "packed offset overflows")?;
            words[set_word] = 2;
            words[binding_word] = crate::gpu::pack_binding(stage);
        } else {
            let declared = reflection.bindings.iter().any(|b| b.binding == slot && matches!(b.kind, BindingKind::Sampler { .. } | BindingKind::Texture { .. }));
            if !declared { return Err(format!("resource slot {slot} is not in the WGSL layout")); }
            words[set_word] = if stage == 1 { 1 } else { 0 };
            words[binding_word] = slot;
        }
    }
    words[3] = bound;
    if inserts.is_empty() { return widen_varyings(&words, stage); }
    inserts.sort_by_key(|(at, _)| *at);
    let mut out = Vec::with_capacity(words.len() + inserts.iter().map(|(_, w)| w.len()).sum::<usize>());
    let mut copied = 0;
    for (at, insert) in inserts {
        out.extend_from_slice(&words[copied..at]);
        out.extend(insert);
        copied = at;
    }
    out.extend_from_slice(&words[copied..]);
    widen_varyings(&out, stage)
}

fn instructions(words: &[u32]) -> impl Iterator<Item = (usize, &[u32])> {
    let mut at = 5;
    std::iter::from_fn(move || {
        if at >= words.len() { return None; }
        let count = ((words[at] >> 16) as usize).max(1).min(words.len() - at);
        let item = (at, &words[at..at + count]);
        at += count;
        Some(item)
    })
}

/// Vertex outputs (stage 0) or pixel inputs (stage 1) with a location become float vec4: a load takes the declared
/// components back out, a store pads with zeros. DXVK only loads and stores these variables whole, as floats.
fn widen_varyings(words: &[u32], stage: u32) -> Result<Vec<u32>, String> {
    let class = if stage == 0 { STORAGE_OUTPUT } else { STORAGE_INPUT };
    let (mut located, mut floats, mut vectors, mut pointers, mut variables) = (Vec::new(), Vec::new(), HashMap::new(), HashMap::new(), HashMap::new());
    // Where each type ends, so new declarations can follow the type they use.
    let mut ends = HashMap::new();
    for (at, w) in instructions(words) {
        match w[0] & 0xffff {
            OP_DECORATE if w.len() == 4 && w[2] == DECORATION_LOCATION => located.push(w[1]),
            OP_TYPE_FLOAT if w.len() == 3 && w[2] == 32 => { floats.push(w[1]); ends.insert(w[1], at + w.len()); }
            OP_TYPE_VECTOR if w.len() == 4 => { vectors.insert(w[1], (w[2], w[3])); ends.insert(w[1], at + w.len()); }
            OP_TYPE_POINTER if w.len() == 4 => { pointers.insert(w[1], (w[2], w[3])); }
            OP_VARIABLE if w.len() >= 4 && w[3] == class => { variables.insert(w[2], w[1]); }
            _ => {}
        }
    }
    let &float = match floats.as_slice() { [float] => float, _ => return Ok(words.to_vec()) };
    // Declared width of each varying to widen: 1 (scalar), 2 or 3.
    let mut narrow = HashMap::new();
    for variable in located {
        let Some(pointee) = variables.get(&variable).and_then(|pointer| pointers.get(pointer)).map(|p| p.1) else { continue };
        let width = if pointee == float { 1 } else { match vectors.get(&pointee) { Some(&(component, n)) if component == float && n < 4 => n, _ => continue } };
        narrow.insert(variable, width);
    }
    if narrow.is_empty() { return Ok(words.to_vec()); }
    let mut bound = words[3];
    let mut fresh = || { bound += 1; bound - 1 };
    let mut declarations = Vec::new();
    let existing = vectors.iter().find(|(_, v)| **v == (float, 4)).map(|(id, _)| *id);
    let insert_at = ends[&existing.unwrap_or(float)];
    let vec4 = match existing { Some(id) => id, None => { let id = fresh(); declarations.extend(instruction(OP_TYPE_VECTOR, &[id, float, 4])); id } };
    let pointer = match pointers.iter().find(|(_, p)| **p == (class, vec4)) { Some((id, _)) => *id, None => { let id = fresh(); declarations.extend(instruction(OP_TYPE_POINTER, &[id, class, vec4])); id } };
    let zero = fresh();
    declarations.extend(instruction(OP_CONSTANT_NULL, &[float, zero]));
    let mut out = Vec::with_capacity(words.len() + words.len() / 8);
    out.extend_from_slice(&words[..5]);
    for (at, w) in instructions(words) {
        if at == insert_at { out.extend_from_slice(&declarations); }
        let op = w[0] & 0xffff;
        match op {
            OP_VARIABLE if narrow.contains_key(&w[2]) => { let mut w = w.to_vec(); w[1] = pointer; out.extend(w); }
            OP_LOAD if w.len() >= 4 && narrow.contains_key(&w[3]) => {
                let (wide, width) = (fresh(), narrow[&w[3]]);
                out.extend(instruction(OP_LOAD, &[&[vec4, wide, w[3]][..], &w[4..]].concat()));
                if width == 1 { out.extend(instruction(OP_COMPOSITE_EXTRACT, &[w[1], w[2], wide, 0])); }
                else { out.extend(instruction(OP_VECTOR_SHUFFLE, &[&[w[1], w[2], wide, wide][..], &[0, 1, 2][..width as usize]].concat())); }
            }
            OP_STORE if w.len() >= 3 && narrow.contains_key(&w[1]) => {
                let (wide, width) = (fresh(), narrow[&w[1]]);
                let padding = vec![zero; 4 - width as usize];
                out.extend(instruction(OP_COMPOSITE_CONSTRUCT, &[&[vec4, wide, w[2]][..], &padding].concat()));
                out.extend(instruction(OP_STORE, &[&[w[1], wide][..], &w[3..]].concat()));
            }
            _ => out.extend_from_slice(w),
        }
    }
    out[3] = bound;
    Ok(out)
}
